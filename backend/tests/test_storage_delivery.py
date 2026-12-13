from __future__ import annotations

from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
from uuid import uuid4

import pytest
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage

from gradellm.agents.backend import SandboxSessionBackend
from gradellm.agents.workspaces import AgentWorkspaces
from gradellm.core.exceptions import SandboxError, WorkerError
from gradellm.core.hashing import hash_bytes
from gradellm.evaluation.orchestrator import asset_view
from gradellm.sandbox.providers import _sandbox_env, session_for_assets
from gradellm.submissions.models import Asset, Assignment, Submission
from gradellm.submissions.services import IncomingFile, ingest_submission
from gradellm.submissions.storage import read_asset_bytes, storage_key_for
from gradellm.tenancy.models import Tenant
from gradellm.tools.actions import ToolContext
from gradellm.workers.base import asset_bytes

pytestmark = pytest.mark.django_db

ORIGINALS = {
    "src/answer.py": b"print(42)\n",
    "fixtures/input.bin": b"\x00\xff\x01\x02",
    "empty.txt": b"",
}


@pytest.fixture
def delivery():
    tenant = Tenant.objects.create(slug=f"delivery-{uuid4().hex}", name="Storage delivery")
    assignment = Assignment.objects.create(tenant=tenant, title="Lab", slug="lab")
    submission = ingest_submission(
        tenant=tenant,
        assignment=assignment,
        files=[IncomingFile(path=path, data=data) for path, data in ORIGINALS.items()],
    )
    keys = list(submission.assets.values_list("storage_key", flat=True))
    try:
        yield submission
    finally:
        for key in keys:
            if key.startswith(f"assets/{tenant.slug}/"):
                default_storage.delete(key)


def _views(submission):
    return tuple(
        asset_view(asset, tenant=submission.tenant) for asset in submission.assets.all()
    )


def _files(session):
    root = Path(session.workdir)
    return {
        p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()
    }


def test_isolated_reviewers_each_receive_verified_originals(delivery, monkeypatch):
    workspace = delivery.tenant.slug
    imported = "  first line\nمتن\n".encode()
    Asset.objects.create(
        tenant=delivery.tenant,
        submission=delivery,
        path="notes.txt",
        text_content=imported.decode(),
        size_bytes=len(imported),
        content_hash=hash_bytes(imported),
    )
    expected = {**ORIGINALS, "notes.txt": imported}
    views = _views(delivery)
    assert {view.path: asset_bytes(view) for view in views} == expected

    with ExitStack() as stack:
        shared = stack.enter_context(
            session_for_assets(views, tenant_slug=workspace, provider="local")
        )
        assert _files(shared) == expected
        shared.write_file("src/answer.py", "Shared edit")
        context = ToolContext(tenant_slug=workspace, assets=views)
        workspaces = AgentWorkspaces(SandboxSessionBackend(shared), context, stack)
        first = workspaces.for_reviewer("first", "isolated").session
        assert _files(first) == expected
        first.write_file("src/answer.py", "Private edit")
        second = workspaces.for_reviewer("second", "isolated").session
        assert _files(second) == expected
        assert shared.read_file("src/answer.py") == "Shared edit"
        assert first.read_file("src/answer.py") == "Private edit"
        assert len({s.workdir for s in (shared, first, second)}) == 3
        with monkeypatch.context() as patch:
            for name in (
                "AWS_ACCESS_KEY_ID",
                "AWS_SECRET_ACCESS_KEY",
                "AWS_SESSION_TOKEN",
                "AWS_S3_ENDPOINT_URL",
            ):
                patch.setenv(name, "worker-only-placeholder")
            env = _sandbox_env(second.workdir, second.limits)
            assert "worker-only-placeholder" not in env.values()
    assert all(not Path(s.workdir).exists() for s in (shared, first, second))


@pytest.mark.parametrize("failure", ["missing", "truncated", "wrong_digest"])
def test_damaged_storage_never_grades_cached_text_or_a_partial_tree(
    delivery, failure, monkeypatch
):
    source = delivery.assets.get(path="src/answer.py")
    assert source.text_content
    source.metadata = {"content_b64": "ZmFrZQ=="}
    source.save(update_fields=["metadata"])
    default_storage.delete(source.storage_key)
    if failure != "missing":
        data = b"short" if failure == "truncated" else b"print(43)\n"
        assert default_storage.save(source.storage_key, ContentFile(data)) == source.storage_key
    with pytest.raises(WorkerError, match="could not be read"):
        asset_bytes(asset_view(source))
    provider = Mock(name="driver")
    monkeypatch.setattr("gradellm.sandbox.base.get_sandbox", lambda _: provider)
    with pytest.raises(SandboxError, match="could not be read or verified"):
        session_for_assets(_views(delivery), tenant_slug=delivery.tenant.slug)
    provider.create.assert_not_called()


def test_foreign_ids_and_forged_storage_keys_are_denied_before_open(
    delivery, tenant, monkeypatch
):
    asset = delivery.assets.get(path="src/answer.py")
    opened = Mock(side_effect=AssertionError("Unexpected object lookup"))
    monkeypatch.setattr(default_storage, "open", opened)
    with pytest.raises(WorkerError, match="workspace"):
        asset_view(asset, tenant=tenant)
    with pytest.raises(SandboxError, match="unavailable"):
        session_for_assets(
            [replace(asset_view(asset), tenant_slug=tenant.slug)],
            tenant_slug=tenant.slug,
            provider="local",
        )
    asset.storage_key = storage_key_for(
        asset.content_hash, tenant_slug=tenant.slug, filename="answer.py"
    )
    asset.save(update_fields=["storage_key"])
    with pytest.raises(OSError, match="workspace"):
        read_asset_bytes(asset)
    with pytest.raises(WorkerError):
        asset_bytes(asset_view(asset))
    with pytest.raises(SandboxError, match="verified"):
        session_for_assets(
            [asset_view(asset)], tenant_slug=delivery.tenant.slug, provider="local"
        )
    opened.assert_not_called()


@pytest.mark.parametrize(
    "path", ["/absolute", "../outside", "src//file", "src/./file", r"src\file"]
)
def test_invalid_paths_are_rejected_before_provisioning(delivery, path):
    asset = delivery.assets.first()
    asset.path = path
    asset.save(update_fields=["path"])
    with pytest.raises(SandboxError, match="unavailable"):
        session_for_assets(_views(delivery), tenant_slug=delivery.tenant.slug, provider="local")


def test_deleted_asset_or_mixed_attempts_cannot_be_staged(delivery):
    views = _views(delivery)
    asset = delivery.assets.first()
    other = Submission.objects.create(tenant=delivery.tenant, assignment=delivery.assignment)
    asset.submission = other
    asset.save(update_fields=["submission"])
    with pytest.raises(SandboxError, match="unavailable"):
        session_for_assets(views, tenant_slug=delivery.tenant.slug, provider="local")
    asset.delete()
    with pytest.raises(SandboxError, match="unavailable"):
        session_for_assets(views, tenant_slug=delivery.tenant.slug, provider="local")


def test_storage_diagnostics_never_reach_workers_or_reviewers(delivery, monkeypatch):
    views = _views(delivery)
    monkeypatch.setattr(
        default_storage, "open", Mock(side_effect=OSError("private-signed-url"))
    )
    with pytest.raises(WorkerError) as worker:
        asset_bytes(views[0])
    with pytest.raises(SandboxError) as sandbox:
        session_for_assets(views, tenant_slug=delivery.tenant.slug, provider="local")
    for failure in (worker, sandbox):
        assert "private-signed-url" not in str(failure.value)
        assert failure.value.__cause__ is None
