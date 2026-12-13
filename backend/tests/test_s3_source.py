from __future__ import annotations

from types import SimpleNamespace

import httpx
import pytest
from botocore.httpsession import URLLib3Session

from gradellm.integrations import egress, s3_source
from gradellm.integrations.api import ConnectionWriteSerializer
from gradellm.integrations.base import connector_registry
from gradellm.integrations.models import Connection
from gradellm.integrations.tasks import fetch_pending

SOURCE = {"access_key_id": "practice-reader", "secret_access_key": "practice-source-only"}
CONFIG = {"bucket": "practice-inbox", "prefix": "week1/"}
CUSTOM = "https://inbox.example.edu:9000"


@pytest.fixture(autouse=True)
def deployment(settings, monkeypatch):
    settings.AWS_STORAGE_BUCKET_NAME = "application-files"
    settings.GRADELLM = {**settings.GRADELLM, "EGRESS": {}}
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "application-writer")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "fake-application-only")
    monkeypatch.setenv("AWS_ENDPOINT_URL_S3", "http://localhost:9000")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setattr(egress, "_addresses", lambda host, port: ["93.184.216.34"])

    def unexpected(*args, **kwargs):
        pytest.fail("S3 import bypassed the pinned HTTP transport")

    monkeypatch.setattr(URLLib3Session, "send", unexpected)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", unexpected)


def _preview(config, credentials):
    connection = Connection(connector="s3", config=config, credentials=credentials)
    return fetch_pending(connection, connector_registry.get("s3"), preview=True)


def _serializer(tenant, config, credentials, **kwargs):
    return ConnectionWriteSerializer(
        data={
            "connector": "s3",
            "label": "Class materials",
            "config": config,
            "credentials": credentials,
        },
        context={"request": SimpleNamespace(tenant=tenant)},
        **kwargs,
    )


@pytest.mark.parametrize(
    "config,credentials",
    [
        (CONFIG, {}),
        (CONFIG, {"access_key_id": "reader"}),
        (CONFIG, {"secret_access_key": "only-this"}),
        (CONFIG, {**SOURCE, "secret_access_key": "   "}),
        (CONFIG, {**SOURCE, "access_key_id": 42}),
        (CONFIG, {**SOURCE, "access_key_id": "application-writer"}),
        ({**CONFIG, **SOURCE}, {}),
        ({"bucket": "application-files"}, SOURCE),
        ({"bucket": "practice-inbox/../application-files"}, SOURCE),
        ({**CONFIG, "region": "wrong.example.org"}, SOURCE),
        ({**CONFIG, "endpoint_url": CUSTOM + "/private"}, SOURCE),
        ({**CONFIG, "endpoint_url": "https://user@inbox.example.edu"}, SOURCE),
    ],
)
def test_save_and_fetch_reject_invalid_or_ambient_access(
    tenant, config, credentials, monkeypatch
):
    def no_client(*args, **kwargs):
        pytest.fail("Invalid source reached the AWS SDK")

    monkeypatch.setattr("boto3.client", no_client)
    serializer = _serializer(tenant, config, credentials)
    assert not serializer.is_valid()
    assert "config" in serializer.errors
    with pytest.raises(ValueError, match="S3 source needs"):
        _preview(config, credentials)


def test_partial_edit_may_keep_saved_credentials_but_cannot_remove_one(tenant):
    saved = Connection.objects.create(
        tenant=tenant,
        connector="s3",
        label="Class materials",
        config=CONFIG,
        credentials=SOURCE,
    )
    assert _serializer(tenant, CONFIG, {}, instance=saved, partial=True).is_valid()
    assert not _serializer(
        tenant, CONFIG, {"secret_access_key": None}, instance=saved, partial=True
    ).is_valid()


def test_custom_endpoint_requires_explicit_host_even_with_private_egress(tenant, settings):
    settings.GRADELLM["EGRESS"] = {"ALLOW_PRIVATE": True}
    config = {**CONFIG, "endpoint_url": "https://unapproved.example.edu"}
    assert not _serializer(tenant, config, SOURCE).is_valid()
    with pytest.raises(egress.EgressRefused, match="approve"):
        _preview(config, SOURCE)


def test_minio_port_exception_is_scoped_to_s3_and_still_requires_tls(tenant, settings):
    settings.GRADELLM["EGRESS"] = {"ALLOW_HOSTS": ["inbox.example.edu"]}
    config = {**CONFIG, "endpoint_url": CUSTOM}
    assert _serializer(tenant, config, SOURCE).is_valid()
    with pytest.raises(egress.EgressRefused, match="port 9000"):
        egress.guard_config(config, connector="other")
    with pytest.raises(egress.EgressRefused, match="http"):
        _preview({**CONFIG, "endpoint_url": "http://inbox.example.edu:9000"}, SOURCE)


def _transport(monkeypatch, handler):
    client = httpx.Client
    monkeypatch.setattr(
        httpx,
        "Client",
        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs),
    )


@pytest.mark.parametrize("custom", [True, False])
def test_signed_import_pins_dns_and_uses_only_source_keys(monkeypatch, settings, custom):
    settings.GRADELLM["EGRESS"] = {"ALLOW_HOSTS": ["inbox.example.edu"]}
    host = "inbox.example.edu:9000" if custom else "s3.us-east-1.amazonaws.com"
    config = {**CONFIG, "endpoint_url": CUSTOM} if custom else CONFIG
    calls = []

    def serve(request):
        calls.append(request)
        assert request.url.host == "93.184.216.34"
        assert request.headers["Host"] == host
        assert request.extensions["sni_hostname"] == host.split(":")[0]
        assert "Credential=practice-reader/" in request.headers["Authorization"]
        if len(calls) == 1:
            assert request.url.path == "/practice-inbox"
            assert request.url.params["prefix"] == "week1/"
            data = (
                b'<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
                b"<IsTruncated>false</IsTruncated>"
                b"<Contents><Key>week1/student/answer.py</Key></Contents></ListBucketResult>"
            )
        else:
            assert request.url.path == "/practice-inbox/week1/student/answer.py"
            data = b"print(42)"
        return httpx.Response(200, stream=httpx.ByteStream(data))

    _transport(monkeypatch, serve)
    fetched, state = _preview(config, SOURCE)
    assert len(calls) == 2
    assert fetched[0].external_learner_id == "student"
    assert fetched[0].files[0].path == "answer.py"
    assert fetched[0].files[0].data == b"print(42)"
    assert state["seen_prefixes"] == ["student"]


@pytest.mark.parametrize("status", [301, 307, 400])
def test_http_and_s3_region_redirects_do_not_trigger_another_request(monkeypatch, status):
    calls = []

    def redirect(request):
        calls.append(request)
        return httpx.Response(
            status,
            headers={
                "Location": "https://other.example.edu/",
                "x-amz-bucket-region": "us-west-2",
            },
        )

    _transport(monkeypatch, redirect)
    with pytest.raises(ValueError, match="S3"):
        _preview(CONFIG, SOURCE)
    assert len(calls) == 1


def _listing(*keys, more=False):
    entries = "".join(f"<Contents><Key>{key}</Key></Contents>" for key in keys)
    cursor = "<NextContinuationToken>next</NextContinuationToken>" if more else ""
    return (
        '<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
        f"<IsTruncated>{str(more).lower()}</IsTruncated>{entries}{cursor}</ListBucketResult>"
    ).encode()


def _wire_objects(monkeypatch, listing):
    requests = []

    def serve(request):
        requests.append(request.url.path)
        data = listing if "list-type" in request.url.params else b"data"
        return httpx.Response(200, stream=httpx.ByteStream(data))

    _transport(monkeypatch, serve)
    return requests


def test_aggregate_bytes_include_listings_and_all_learners_without_advancing(monkeypatch):
    listing = _listing("week1/alex/main.py", "week1/sam/main.py")
    requests = _wire_objects(monkeypatch, listing)
    monkeypatch.setattr(s3_source, "MAX_FETCH_BYTES", len(listing) + 7)
    connection = Connection(
        connector="s3",
        config=CONFIG,
        credentials=SOURCE,
        sync_state={"seen_prefixes": ["previous"]},
    )
    with pytest.raises(ValueError, match="total download size.*narrower prefix"):
        connector_registry.get("s3").fetch(connection)
    assert len(requests) == 3
    assert connection.sync_state == {"seen_prefixes": ["previous"]}


@pytest.mark.parametrize(
    "limit,listing",
    [
        ("MAX_LIST_OBJECTS", _listing("week1/first/", "week1/second/")),
        ("MAX_LIST_PAGES", _listing(more=True)),
        ("MAX_LIST_BYTES", _listing("week1/student/file.txt")),
    ],
)
def test_listing_limits_stop_before_another_request(monkeypatch, limit, listing):
    monkeypatch.setattr(s3_source, limit, 1)
    requests = _wire_objects(monkeypatch, listing)
    with pytest.raises(ValueError, match="narrower prefix"):
        _preview(CONFIG, SOURCE)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "key",
    [
        "week1/alex//absolute.txt",
        "week1/alex/C:/drive.txt",
        "week1/alex/../outside.txt",
        "week1/alex/./answer.txt",
        "week1/   /answer.txt",
        "week1/" + "x" * 256 + "/answer.txt",
        "week1/partial../answer.txt",
    ],
)
def test_invalid_paths_are_rejected_before_downloading(monkeypatch, key):
    config = {**CONFIG, "prefix": "week1/partial"} if "partial" in key else CONFIG
    requests = _wire_objects(monkeypatch, _listing(key))
    with pytest.raises(ValueError, match="invalid"):
        _preview(config, SOURCE)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "second,error",
    [("main.py", "duplicate"), ("other.py", "files per learner.*narrower prefix")],
)
def test_duplicate_or_excess_file_skipped_before_get(monkeypatch, settings, second, error):
    settings.GRADELLM["MAX_ASSETS_PER_SUBMISSION"] = 1
    requests = _wire_objects(
        monkeypatch, _listing("week1/alex/main.py", f"week1/alex/{second}")
    )
    with pytest.raises(ValueError, match=error):
        _preview(CONFIG, SOURCE)
    assert len(requests) == 2


def test_nested_unicode_names_preserved(monkeypatch):
    _wire_objects(monkeypatch, _listing("week1/لیلا/تمرین اول/پاسخ.py"))
    fetched, state = _preview(CONFIG, SOURCE)
    assert fetched[0].external_learner_id == "لیلا"
    assert fetched[0].files[0].path == "تمرین اول/پاسخ.py"
    assert state["seen_prefixes"] == ["لیلا"]
