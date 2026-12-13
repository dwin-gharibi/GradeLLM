from __future__ import annotations

import os
import sys
import time


def check_worker(timeout: float = 10.0) -> tuple[bool, str]:
    if path := os.environ.get("GRADELLM_WORKER_HEARTBEAT_FILE"):
        try:
            age = time.time() - os.stat(path).st_mtime
        except OSError:
            return False, "waiting for the worker consumer to become ready"
        return 0 <= age <= 30, f"local consumer heartbeat age {age:.1f}s"

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

    from config.celery import app

    hostname = os.environ.get("HOSTNAME", "")
    try:
        replies = app.control.ping(timeout=timeout) or []
    except Exception as exc:
        return False, f"control channel unreachable: {type(exc).__name__}: {exc}"

    if not replies:
        return False, f"no worker answered within {timeout}s"

    if hostname:
        answered = {name.split("@")[-1] for reply in replies for name in reply}
        if hostname not in answered:
            return False, f"{hostname} did not answer (heard from {sorted(answered)})"

    return True, f"{len(replies)} worker(s) answered"


def check_beat(timeout: float = 10.0) -> tuple[bool, str]:
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.prod")

    from django.db import connection

    from config.celery import app

    try:
        connection.ensure_connection()
    except Exception as exc:
        return False, f"database unreachable: {type(exc).__name__}: {exc}"

    try:
        broker = app.connection()
        try:
            broker.ensure_connection(max_retries=1, timeout=timeout)
        finally:
            broker.release()
    except Exception as exc:
        return False, f"broker unreachable: {type(exc).__name__}: {exc}"

    return True, "the schedule and the broker are both reachable"


CHECKS = {"worker": check_worker, "beat": check_beat}


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    name = argv[0] if argv else "worker"

    check = CHECKS.get(name)
    if check is None:
        print(f"unknown check {name!r}; available: {sorted(CHECKS)}", file=sys.stderr)
        return 2

    ok, detail = check()
    print(detail, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
