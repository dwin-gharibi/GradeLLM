from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import gettempdir
from uuid import UUID

from django.core.files import locks
from django.db import connection


@contextmanager
def run_lock(run_id: UUID):
    if connection.vendor == "postgresql":
        key = int.from_bytes(run_id.bytes[:8], "big", signed=True)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", [key])
        try:
            yield
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [key])
        return

    database = str(connection.settings_dict["NAME"])
    namespace = sha256(database.encode()).hexdigest()[:16]
    directory = Path(gettempdir()) / f"gradellm-run-locks-{namespace}"
    directory.mkdir(mode=0o700, exist_ok=True)
    with (directory / f"{run_id.bytes[0]:02x}").open("ab") as handle:
        locks.lock(handle, locks.LOCK_EX)
        try:
            yield
        finally:
            locks.unlock(handle)
