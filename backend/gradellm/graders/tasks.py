from __future__ import annotations

import secrets
import time

from celery import shared_task
from django.conf import settings
from django.core.cache import cache

from gradellm.graders.models import SandboxProfile
from gradellm.graders.sandbox_targets import bounded_limits
from gradellm.sandbox.base import get_sandbox
from gradellm.sandbox.providers import _limits_from_settings


def check_key(tenant_id, profile_id, check_id):
    return f"sandbox-check:v1:{tenant_id}:{profile_id}:{check_id}"


def probe(profile, workspace):
    from gradellm.sandbox.remote_targets import allows_workspace

    driver = profile.driver(workspace)
    if not driver or (
        driver == "docker" and settings.GRADELLM.get("SANDBOX_PROVIDER") != "docker"
    ):
        return "This runner does not have the requested target. Check its deployment settings."
    backend = get_sandbox(driver)
    if backend is None or not backend.is_isolated or not allows_workspace(driver, workspace):
        return (
            "The isolated driver is unavailable. Check its installation, credentials and image."
        )
    limits = bounded_limits(profile, _limits_from_settings())
    limits.max_commands = 1
    limits.timeout_s = min(10, limits.timeout_s)
    token = secrets.token_hex(16)
    with backend.create(files={"probe.txt": token.encode()}, limits=limits) as session:
        result = session.exec(
            'test "$(id -u)" != 0 && cat probe.txt', timeout_s=limits.timeout_s
        )
        if not result.ok or result.stdout.strip() != token:
            return "The runner started, but the non-root file check failed. Check the working directory and image."
    return ""


@shared_task(ignore_result=True, soft_time_limit=125, time_limit=145)
def check_sandbox(tenant_id: str, profile_id: str, check_id: str, revision: str):
    key = check_key(tenant_id, profile_id, check_id)
    pending = cache.get(key)
    if (
        not pending
        or pending.get("status") != "pending"
        or not cache.add(key + ":started", 1, timeout=600)
    ):
        return
    started = time.monotonic()
    try:
        profile = SandboxProfile.objects.select_related("tenant").get(
            tenant_id=tenant_id, pk=profile_id, is_active=True
        )
        if revision != profile.updated_at.isoformat():
            error = "This sandbox changed. Run a new check."
        else:
            error = probe(profile, profile.tenant.slug)
    except SandboxProfile.DoesNotExist:
        error = "The sandbox was paused or removed."
    except Exception:
        error = "The runner could not complete the check. Verify its service access, image and limits."
    cache.set(
        key,
        {
            "provider": pending["provider"],
            "status": "failed" if error else "passed",
            "detail": error or "A non-root command read the test file in a disposable session.",
            "elapsed_ms": int((time.monotonic() - started) * 1000),
        },
        timeout=600,
    )
