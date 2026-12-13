from __future__ import annotations

import time
from types import SimpleNamespace
from uuid import uuid4

import structlog
from django.conf import settings
from django.core.cache import cache
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from gradellm.sandbox.visual import DesktopCommand, frame, valid_path
from gradellm.tenancy.services import record_audit

logger = structlog.get_logger(__name__)
LIFETIME = 240
START_TIMEOUT = 75
IDLE_TIMEOUT = 60
TTL = 450
MAX_ACTIONS = 60


def desktop_request(request, run):
    from gradellm.evaluation.tasks import desktop_session

    def reply(body, status=200):
        return Response(body, status=status, headers={"Cache-Control": "no-store"})

    enabled = bool(
        settings.GRADELLM.get("VISUAL_SANDBOX") and not settings.CELERY_TASK_ALWAYS_EAGER
    )
    if not enabled:
        return reply({"state": "disabled"}, 200 if request.method == "GET" else 403)
    api_key = getattr(request, "api_key", None)
    owner = f"key:{api_key.pk}" if api_key else f"user:{request.user.pk}"
    lease = f"desktop:{run.tenant_id}:{run.pk}"
    current = cache.get(lease)
    if (
        current
        and current.get("expires", 0) < time.time()
        and not cache.get(f"{current['id']}:claimed")
    ):
        if cache.get(current["slot"]) == current["id"]:
            cache.delete(current["slot"])
        cache.delete_many([lease, current["id"]])
        current = None
    if current and current["owner"] != owner:
        return reply({"state": "busy"}, 200 if request.method == "GET" else 409)
    if request.method == "GET":
        if current:
            key = current["id"]
            state = cache.get(key)
            if state:
                cache.set(f"{key}:view", True, IDLE_TIMEOUT)
                return reply({**state, "session": key})
            return reply({"state": "starting", "session": key})
        paths = [
            p
            for p in run.submission.assets.filter(tenant=run.tenant).values_list(
                "path", flat=True
            )
            if valid_path(p, "desktop") or valid_path(p, "browser")
        ]
        return reply({"state": "idle", "paths": paths})

    command = DesktopCommand(data=request.data)
    command.is_valid(raise_exception=True)
    action = command.validated_data
    kind = action["action"]
    if kind == "start":
        if not run.submission.assets.filter(tenant=run.tenant, path=action["path"]).exists():
            raise ValidationError({"path": "Choose a file in this submission."})
        key = f"screen:{uuid4().hex}"
        slot = f"desktop-owner:{run.tenant_id}:{owner}"
        if current or not cache.add(slot, key, TTL):
            return reply({"detail": "A desktop session is already open."}, 409)
        if not cache.add(
            lease,
            {"owner": owner, "id": key, "slot": slot, "expires": time.time() + START_TIMEOUT},
            TTL,
        ):
            cache.delete(slot)
            return reply({"detail": "The desktop is in use."}, 409)
        cache.set(key, {"state": "starting"}, TTL)
        cache.set(f"{key}:view", True, START_TIMEOUT + IDLE_TIMEOUT)
        try:
            desktop_session.apply_async(
                args=[str(run.pk), key, slot, action], queue="desktop", expires=START_TIMEOUT
            )
        except Exception:
            cache.delete_many([key, lease, slot, f"{key}:view"])
            return reply({"detail": "The desktop queue is unavailable."}, 503)
    else:
        if not current or request.headers.get("X-Desktop-Session") != current["id"]:
            return reply({"detail": "Reload this session before sending input."}, 409)
        key = current["id"]
        if kind == "stop":
            cache.set(f"{key}:stop", True, TTL)
            if not cache.get(f"{key}:claimed"):
                cache.delete_many([key, lease, current["slot"]])
        elif (cache.get(key) or {}).get("state") != "ready" or not cache.add(
            f"{key}:input", action, 10
        ):
            return reply({"detail": "Wait for the previous action to finish."}, 409)
    record_audit(
        tenant=run.tenant,
        actor=request.user,
        action=f"desktop.{kind}",
        target=run,
        payload={"principal": owner},
    )
    return reply({"state": "accepted", "session": key}, 202)


def run_desktop(run_id, key, slot, command):
    from gradellm.evaluation.models import EvaluationRun
    from gradellm.evaluation.orchestrator import asset_view
    from gradellm.sandbox.providers import session_for_worker

    run = EvaluationRun.objects.select_related("submission", "tenant").get(
        pk=run_id, tenant__is_active=True
    )
    lease = f"desktop:{run.tenant_id}:{run.pk}"
    if (cache.get(lease) or {}).get("id") != key or not cache.add(f"{key}:claimed", True, TTL):
        return
    try:
        if cache.get(f"{key}:stop"):
            return
        if settings.GRADELLM.get("SANDBOX_PROVIDER") != "docker" or not settings.GRADELLM.get(
            "VISUAL_SANDBOX"
        ):
            raise ValueError("Visual worker disabled")
        ctx = SimpleNamespace(
            tenant_slug=run.tenant.slug,
            assets=[asset_view(a) for a in run.submission.assets.filter(tenant=run.tenant)],
            sandbox=run.options.get("sandbox", {}),
        )
        session = session_for_worker(ctx)
        if session is None:
            raise ValueError("No sandbox")
        with session:
            stop = time.monotonic() + LIFETIME
            last = 0.0
            count = 0
            while (
                count < min(MAX_ACTIONS, session.limits.max_commands)
                and time.monotonic() < stop
                and cache.get(f"{key}:view")
                and not cache.get(f"{key}:stop")
            ):
                if not command:
                    command = cache.get(f"{key}:input")
                    if command:
                        cache.delete(f"{key}:input")
                    elif time.monotonic() - last < 5:
                        time.sleep(0.2)
                        continue
                    else:
                        command = {"action": "inspect"}
                image = frame(session, command)
                count += 1
                last = time.monotonic()
                cache.set(
                    key,
                    {
                        "state": "ready",
                        "jpeg": image,
                        "frame": count,
                        "remaining": max(0, int(stop - last)),
                    },
                    TTL,
                )
                command = None
    except Exception:
        logger.warning("desktop.unavailable", run=run_id, exc_info=True)
        cache.set(key, {"state": "failed"}, 10)
        return
    finally:
        if (cache.get(lease) or {}).get("id") == key:
            if (cache.get(key) or {}).get("state") == "failed":
                cache.touch(lease, 10)
            else:
                cache.delete_many([lease, key])
        if cache.get(slot) == key:
            cache.delete(slot)
        cache.delete_many([f"{key}:{part}" for part in ["view", "stop", "input", "claimed"]])
