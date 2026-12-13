from __future__ import annotations

import base64
import os
import re
import stat
from collections import Counter
from contextlib import ExitStack, closing

from botocore.exceptions import BotoCoreError, ClientError
from django.conf import settings
from django.core.files.storage import storages
from django.core.management.base import BaseCommand, CommandError
from storages.backends.s3 import S3Storage
from storages.utils import safe_join

from gradellm.core.hashing import hash_stream
from gradellm.exports.models import ExportJob
from gradellm.submissions.models import Asset
from gradellm.submissions.storage import storage_key_for
from gradellm.tenancy.models import Tenant

DIGEST_KEY = "gradellm-sha256"


class VerificationError(Exception):
    pass


def _references(tenant):
    assets = Asset.objects.exclude(storage_key="")
    exports = ExportJob.objects.filter(status=ExportJob.Status.READY)
    if tenant is not None:
        assets = assets.filter(tenant=tenant)
        exports = exports.filter(tenant=tenant)
    for queryset, fields in (
        (assets, ("content_hash", "path")),
        (exports, ()),
    ):
        yield from (
            queryset.order_by("pk")
            .select_related("tenant")
            .only("id", "tenant__slug", "storage_key", "size_bytes", *fields)
            .iterator(chunk_size=256)
        )


def _validate_key(row):
    key = row.storage_key
    if (
        "\\" in key
        or "\x00" in key
        or any(part in {"", ".", ".."} for part in key.split("/"))
        or row.size_bytes < 0
    ):
        raise VerificationError("Invalid storage reference.")
    if isinstance(row, Asset):
        if not re.fullmatch("[0-9a-f]{64}", row.content_hash):
            raise VerificationError("Missing or invalid asset SHA-256.")
        expected = storage_key_for(
            row.content_hash,
            tenant_slug=row.tenant.slug,
            filename=row.path.rsplit("/", 1)[-1] or "asset",
        )
    else:
        expected = f"exports/{row.tenant.slug}/{row.pk}/{key.rsplit('/', 1)[-1]}"
    if key != expected:
        raise VerificationError("Storage key does not match its workspace or record.")


def _open_source(key):
    with ExitStack() as stack:
        parent = None
        *folders, name = key.split("/")
        for folder in (settings.MEDIA_ROOT, *folders):
            parent = os.open(
                folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent
            )
            stack.callback(os.close, parent)
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        return os.fdopen(fd, "rb")


def _remote_digest(client, target, size):
    try:
        response = client.get_object(**target)
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            return None
        raise
    with closing(response["Body"]) as body:
        if response["ContentLength"] != size:
            raise VerificationError("Destination size mismatch.")
        digest = hash_stream(body)
    recorded = response.get("Metadata", {}).get(DIGEST_KEY)
    if recorded is not None and digest != recorded:
        raise VerificationError("Destination SHA-256 differs from its recorded checksum.")
    return digest, recorded


def _transfer(row, storage, client, *, apply, verify_only):
    _validate_key(row)
    key = row.storage_key
    target = {"Bucket": storage.bucket_name, "Key": safe_join(storage.location, key)}
    remote = _remote_digest(client, target, row.size_bytes)
    expected = row.content_hash if isinstance(row, Asset) else None
    digest, recorded = remote or (None, None)
    if remote:
        if expected and digest != expected:
            raise VerificationError("Destination SHA-256 differs from the asset record.")
        if verify_only and (expected or recorded):
            return "verified"
    elif verify_only:
        raise VerificationError("Missing destination object.")

    try:
        source = _open_source(key)
    except FileNotFoundError:
        if not remote:
            raise VerificationError("Missing source file and destination object.") from None
        return "verified" if expected or recorded else "size_only"

    with source:
        info = os.fstat(source.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != row.size_bytes:
            raise VerificationError("Source is not a regular file of the recorded size.")
        local = hash_stream(source)
        if expected and local != expected:
            raise VerificationError("Source SHA-256 differs from the asset record.")
        if remote:
            if local != digest:
                raise VerificationError("Destination SHA-256 differs from the source.")
            return "verified"
        if not apply:
            return "would_copy"

        source.seek(0)
        client.put_object(
            **target,
            Body=source,
            ContentLength=info.st_size,
            ChecksumSHA256=base64.b64encode(bytes.fromhex(local)).decode("ascii"),
            Metadata={DIGEST_KEY: local},
            IfNoneMatch="*",
        )
    if _remote_digest(client, target, row.size_bytes) != (local, local):
        raise VerificationError("Upload failed SHA-256 or metadata verification.")
    return "copied"


class Command(BaseCommand):
    help = (
        "Check referenced assets and ready exports against the default S3 bucket. "
        "Pause writers and mount the legacy MEDIA_ROOT read-only before copying."
    )

    def add_arguments(self, parser):
        parser.add_argument("--tenant", metavar="SLUG", help="Limit to one workspace.")
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument("--apply", action="store_true", help="Copy missing objects.")
        modes.add_argument("--verify-only", action="store_true", help="Require all objects.")

    def handle(self, *args, tenant, apply, verify_only, **options):
        if apply and verify_only:
            raise CommandError("Choose either --apply or --verify-only.")
        if tenant is not None:
            tenant = Tenant.objects.filter(slug=tenant).first()
            if tenant is None:
                raise CommandError("Unknown workspace slug.")
        storage = storages["default"]
        if not isinstance(storage, S3Storage) or not storage.bucket_name or storage.gzip:
            raise CommandError("Configure the default S3 bucket without gzip before migration.")
        client = storage.connection.meta.client
        counts = Counter()
        for row in _references(tenant):
            try:
                result = _transfer(row, storage, client, apply=apply, verify_only=verify_only)
            except (VerificationError, OSError, ClientError, BotoCoreError) as exc:
                reason = str(exc) if isinstance(exc, VerificationError) else type(exc).__name__
                if isinstance(exc, ClientError):
                    code = exc.response.get("Error", {}).get("Code", "")
                    if re.fullmatch("[a-zA-Z0-9]{1,48}", code):
                        reason = f"S3 {code}"
                self.stderr.write(f"{type(row).__name__} {row.pk}: {reason}")
                result = "failed"
            counts[result] += 1

        mode = "apply" if apply else "verify-only" if verify_only else "dry-run"
        self.stdout.write(
            f"{mode}: would_copy={counts['would_copy']} copied={counts['copied']} "
            f"verified={counts['verified']} size_only={counts['size_only']} "
            f"failed={counts['failed']}"
        )
        if counts["size_only"]:
            self.stderr.write("Size-only exports have no source file or recorded SHA-256.")
        if counts["failed"]:
            raise CommandError(
                "Storage verification failed. Resolve the errors before cutover."
            )
