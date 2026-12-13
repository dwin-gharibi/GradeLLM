from __future__ import annotations

import base64
from io import BytesIO, StringIO
from types import SimpleNamespace

import pytest
from botocore.exceptions import ClientError
from django.core.management import call_command
from django.core.management.base import CommandError
from storages.backends.s3 import S3Storage

from gradellm.core.hashing import hash_bytes
from gradellm.exports.models import ExportJob
from gradellm.submissions.management.commands import migrate_object_storage as migration
from gradellm.submissions.models import Asset, Submission
from gradellm.submissions.storage import storage_key_for
from gradellm.tenancy.models import Tenant

pytestmark = pytest.mark.django_db


class _Body(BytesIO):
    def read(self, size=-1):
        assert 0 < size <= 1024 * 1024
        return super().read(size)


class _Bucket:
    def __init__(self):
        self.objects = {}
        self.uploads = 0

    def get_object(self, **params):
        assert params["Bucket"] == "test-bucket"
        key = params["Key"]
        if key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        data, metadata = self.objects[key]
        return {"Body": _Body(data), "ContentLength": len(data), "Metadata": metadata}

    def put_object(self, **params):
        assert params["Bucket"] == "test-bucket"
        assert params["IfNoneMatch"] == "*"
        key = params["Key"]
        assert key not in self.objects
        data = params["Body"].read(params["ContentLength"])
        assert len(data) == params["ContentLength"]
        assert base64.b64decode(params["ChecksumSHA256"]).hex() == hash_bytes(data)
        self.objects[key] = data, params["Metadata"]
        self.uploads += 1


@pytest.fixture
def bucket(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = tmp_path
    fake = _Bucket()
    storage = S3Storage(bucket_name="test-bucket", location="prefix")
    connection = SimpleNamespace(meta=SimpleNamespace(client=fake))
    monkeypatch.setattr(S3Storage, "connection", connection)
    monkeypatch.setattr(migration, "storages", {"default": storage})
    return fake


def _file(root, assignment, data=b"answer"):
    tenant = assignment.tenant
    submission = Submission.objects.create(tenant=tenant, assignment=assignment)
    digest = hash_bytes(data)
    key = storage_key_for(digest, tenant_slug=tenant.slug, filename="answer.py")
    asset = Asset.objects.create(
        tenant=tenant,
        submission=submission,
        storage_key=key,
        content_hash=digest,
        path="src/answer.py",
        size_bytes=len(data),
    )
    path = root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return asset, path


def _export(tenant, data=b"bundle"):
    job = ExportJob(tenant=tenant, status=ExportJob.Status.READY, size_bytes=len(data))
    job.storage_key = f"exports/{tenant.slug}/{job.pk}/{job.filename}"
    job.save()
    return job


def _run(*args):
    out = StringIO()
    err = StringIO()
    call_command("migrate_object_storage", *args, stdout=out, stderr=err)
    return out.getvalue() + err.getvalue()


def test_dry_run_copy_repeat_and_verify_without_sources(assignment, tmp_path, bucket):
    tenant = assignment.tenant
    data = b"x" * (1024 * 1024 + 5)
    asset, path = _file(tmp_path, assignment, data)
    Asset.objects.create(tenant=tenant, submission=asset.submission, path="inline.txt")
    ExportJob.objects.create(tenant=tenant, status=ExportJob.Status.EXPIRED, storage_key="old")
    job = _export(tenant)
    archive = tmp_path / job.storage_key
    archive.parent.mkdir(parents=True)
    archive.write_bytes(b"bundle")

    assert "would_copy=2" in _run()
    with pytest.raises(CommandError, match="verification failed"):
        _run("--verify-only")
    assert not bucket.objects
    assert "copied=2" in _run("--apply")
    assert "verified=2" in _run("--apply")
    assert bucket.uploads == 2
    for obj, source in ((asset, path), (job, archive)):
        key = obj.storage_key
        obj.refresh_from_db()
        assert obj.storage_key == key
        assert bucket.objects[f"prefix/{key}"] == (
            source.read_bytes(),
            {"gradellm-sha256": hash_bytes(source.read_bytes())},
        )
        source.unlink()
    assert "verified=2" in _run("--verify-only")
    assert "verified=2" in _run("--apply")
    key = f"prefix/{job.storage_key}"
    bucket.objects[key] = b"broken", bucket.objects[key][1]
    with pytest.raises(CommandError, match="verification failed"):
        _run("--verify-only")


def test_direct_export_without_local_checksum_reports_limited_check(tenant, bucket):
    job = _export(tenant)
    key = f"prefix/{job.storage_key}"
    bucket.objects[key] = b"bundle", {}
    assert "size_only=1" in _run("--verify-only")
    bucket.objects[key] = b"short", {}
    with pytest.raises(CommandError):
        _run("--verify-only")
    assert not bucket.uploads


def test_missing_or_changed_source_and_conflicting_destination(assignment, tmp_path, bucket):
    asset, source = _file(tmp_path, assignment)
    source.write_bytes(b"forged")
    with pytest.raises(CommandError):
        _run("--apply")
    source.unlink()
    with pytest.raises(CommandError):
        _run()
    assert not bucket.objects
    source.write_bytes(b"answer")
    key = f"prefix/{asset.storage_key}"
    bucket.objects[key] = b"forged", {}
    with pytest.raises(CommandError):
        _run("--apply")
    assert bucket.objects[key] == (b"forged", {})
    assert not bucket.uploads


def test_rejects_symlinks_and_cross_tenant_references(assignment, tmp_path, bucket):
    asset, path = _file(tmp_path, assignment)
    target = tmp_path / "elsewhere"
    path.rename(target)
    path.symlink_to(target)
    with pytest.raises(CommandError):
        _run("--apply")
    other = Tenant.objects.create(slug="other", name="Other")
    asset.tenant = other
    asset.save(update_fields=["tenant"])
    path.unlink()
    target.rename(path)
    assert "copied=0" in _run("--tenant", assignment.tenant.slug, "--apply")
    with pytest.raises(CommandError):
        _run("--tenant", other.slug, "--apply")
    with pytest.raises(CommandError, match="Unknown workspace"):
        _run("--tenant", "missing")
    assert not bucket.objects


def test_concurrent_creation_never_retries_without_precondition(
    assignment, tmp_path, bucket, monkeypatch
):
    asset, _ = _file(tmp_path, assignment)
    key = f"prefix/{asset.storage_key}"

    def concurrent_write(**kwargs):
        assert kwargs["IfNoneMatch"] == "*"
        bucket.objects[key] = b"winner", {}
        raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")

    monkeypatch.setattr(bucket, "put_object", concurrent_write)
    with pytest.raises(CommandError):
        _run("--apply")
    assert bucket.objects[key] == (b"winner", {})


def test_refuses_a_local_default_storage():
    with pytest.raises(CommandError, match="default S3"):
        _run("--apply")
