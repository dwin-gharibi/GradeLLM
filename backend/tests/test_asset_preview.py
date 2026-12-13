from __future__ import annotations

from io import BytesIO
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient
from storages.backends.s3 import S3Storage

from gradellm.api.asset_preview import PREVIEW_BYTES
from gradellm.configuration.models import AssignmentConfigOverride
from gradellm.core.enums import AssetKind
from gradellm.submissions.models import Asset, Assignment, Submission
from gradellm.submissions.services import IncomingFile, create_asset
from gradellm.tenancy.models import Membership, Role, Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


def preview_url(submission, asset):
    return f"/api/v1/submissions/{submission.pk}/assets/{asset.pk}/preview/"


def member_client(tenant, role):
    user = get_user_model().objects.create_user(username=f"preview-{role}")
    Membership.objects.create(tenant=tenant, user=user, role=role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


@pytest.fixture
def client(tenant):
    return member_client(tenant, Role.INSTRUCTOR)


@pytest.fixture
def source(submission):
    return submission.assets.get(path="src/inventory.py")


def test_submission_source_is_opt_in_read_only_private_json(client, submission, source):
    url = preview_url(submission, source)
    result = client.get(url)
    assert result.status_code == 200, result.content
    assert result.json() == {"text": source.text_content, "truncated": False}
    assert result["Content-Type"].startswith("application/json")
    assert "no-store" in result["Cache-Control"]
    assert "private" in result["Cache-Control"]
    assert result["X-Content-Type-Options"] == "nosniff"
    assert client.post(url, {"text": "changed"}, format="json").status_code == 405
    detail = client.get(f"/api/v1/submissions/{submission.pk}/")
    assert b"text_content" not in detail.content
    assert b"storage_key" not in detail.content


def test_html_is_returned_only_as_inert_source(tenant, submission):
    client = member_client(tenant, Role.GRADER)
    text = "<html>\n  <script>example()</script>\n</html>\n"
    asset = create_asset(
        tenant=tenant, submission=submission, incoming=IncomingFile("index.html", text.encode())
    )
    url = preview_url(submission, asset)
    assert client.get(url).json() == {"text": text, "truncated": False}
    assert client.get(url, HTTP_ACCEPT="text/html").status_code == 406


@pytest.mark.parametrize("role", [Role.STUDENT, Role.VIEWER, Role.SERVICE])
def test_own_submission_or_metadata_access_cannot_preview(tenant, submission, source, role):
    client = member_client(tenant, role)
    submission.learner.user = get_user_model().objects.get(username=f"preview-{role}")
    submission.learner.save(update_fields=["user"])
    url = preview_url(submission, source)
    assert client.get(url).status_code == 403
    assert APIClient().get(url).status_code in (401, 403)


def test_keys_need_both_grading_and_submission_access(tenant, submission, source):
    client = APIClient()
    for scopes, expected in (
        (["submission.read"], 403),
        (["run.override"], 403),
        (["submission.read", "run.override"], 200),
    ):
        _, token = issue_api_key(tenant=tenant, name="preview", scopes=scopes)
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        assert client.get(preview_url(submission, source)).status_code == expected


def test_wrong_submission_tenant_or_storage_key_never_reads_files(
    client, tenant, submission, source, monkeypatch
):
    other = Tenant.objects.create(slug="other", name="Other")
    assignment = Assignment.objects.create(tenant=other, title="Other", slug="other")
    foreign = Submission.objects.create(tenant=other, assignment=assignment)
    private = Asset.objects.create(
        tenant=other,
        submission=foreign,
        path="secret.py",
        kind=AssetKind.SOURCE_CODE,
        text_content="secret",
    )
    sibling = Submission.objects.create(tenant=tenant, assignment=submission.assignment)
    storage = Mock()
    monkeypatch.setattr("gradellm.api.asset_preview.default_storage", storage)
    for parent, asset in ((foreign, private), (submission, private), (sibling, source)):
        assert client.get(preview_url(parent, asset)).status_code == 404
    source.storage_key = source.storage_key.replace(f"/{tenant.slug}/", "/other/")
    source.save(update_fields=["storage_key"])
    assert client.get(preview_url(submission, source)).status_code == 404
    storage.open.assert_not_called()


def test_anonymous_grading_keeps_raw_source_private(
    client, tenant, submission, source, monkeypatch
):
    AssignmentConfigOverride.objects.create(
        tenant=tenant,
        assignment=submission.assignment,
        payload={"privacy": {"anonymise_learner_names": True}},
    )
    storage = Mock()
    monkeypatch.setattr("gradellm.api.asset_preview.default_storage", storage)
    assert client.get(preview_url(submission, source)).status_code == 403
    storage.open.assert_not_called()


@pytest.mark.parametrize(
    ("filename", "content", "expected"),
    [
        ("picture.png", b"not source", 415),
        ("binary.py", b"\x00hello", 415),
        ("invalid.py", b"\xfftest", 415),
        (".env.local", b"TOKEN=sensitive", 403),
    ],
)
def test_unsupported_files_return_no_bytes(
    client, tenant, submission, filename, content, expected
):
    asset = create_asset(
        tenant=tenant, submission=submission, incoming=IncomingFile(filename, content)
    )
    result = client.get(preview_url(submission, asset))
    assert result.status_code == expected
    assert set(result.json()) == {"detail"}
    assert content not in result.content


def test_storage_reads_are_bounded_even_for_an_inaccurate_size(
    client, submission, source, monkeypatch
):
    prefix = b"a" * (PREVIEW_BYTES - 1)

    class BoundedStream(BytesIO):
        def read(self, size=-1):
            assert size == PREVIEW_BYTES + 1
            return super().read(size)

    storage = Mock()
    storage.open.return_value = BoundedStream(prefix + "📎".encode())
    monkeypatch.setattr("gradellm.api.asset_preview.default_storage", storage)
    result = client.get(preview_url(submission, source))
    assert result.json() == {"text": prefix.decode(), "truncated": True}
    storage.open.assert_called_once_with(source.storage_key, "rb")


def test_inline_only_asset_is_limited_by_bytes(client, submission, source):
    source.storage_key = ""
    source.text_content = "ض" * PREVIEW_BYTES
    source.save(update_fields=["storage_key", "text_content"])
    result = client.get(preview_url(submission, source))
    assert result.json() == {"text": "ض" * (PREVIEW_BYTES // 2), "truncated": True}


@pytest.fixture
def s3_storage(monkeypatch):
    storage = Mock(spec=S3Storage, bucket_name="test-bucket", location="private")
    monkeypatch.setattr("gradellm.api.asset_preview.default_storage", storage)
    return storage


def test_s3_preview_uses_one_bounded_range_and_closes_the_body(
    client, submission, source, s3_storage
):
    body = Mock(wraps=BytesIO(b"a" * (PREVIEW_BYTES + 50)))
    get_object = s3_storage.connection.meta.client.get_object
    get_object.return_value = {"Body": body}
    response = client.get(preview_url(submission, source))
    assert response.json() == {"text": "a" * PREVIEW_BYTES, "truncated": True}
    get_object.assert_called_once_with(
        Bucket="test-bucket",
        Key="private/" + source.storage_key,
        Range=f"bytes=0-{PREVIEW_BYTES}",
    )
    body.read.assert_called_once_with(PREVIEW_BYTES + 1)
    body.close.assert_called_once_with()
    s3_storage.open.assert_not_called()


def test_s3_preview_hides_storage_errors_without_falling_back_to_inline_text(
    client, submission, source, s3_storage
):
    get_object = s3_storage.connection.meta.client.get_object
    get_object.side_effect = ClientError(
        {"Error": {"Code": "NoSuchKey", "Message": "private storage details"}}, "GetObject"
    )
    response = client.get(preview_url(submission, source))
    assert response.status_code == 404
    assert response.json() == {"detail": "File unavailable."}
    s3_storage.open.assert_not_called()
