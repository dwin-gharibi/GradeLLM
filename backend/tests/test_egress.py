from __future__ import annotations

import ipaddress
import socket

import pytest

from gradellm.integrations import egress
from gradellm.integrations.egress import EgressRefused

pytestmark = pytest.mark.django_db


@pytest.fixture
def resolves(monkeypatch):
    def _resolve(mapping: dict[str, list[str]]):
        def fake(host, port, *args, **kwargs):
            addresses = mapping.get(host)
            if addresses is None:
                raise socket.gaierror(f"no fixture for {host}")
            return [
                (
                    socket.AF_INET6 if ":" in a else socket.AF_INET,
                    socket.SOCK_STREAM,
                    socket.IPPROTO_TCP,
                    "",
                    (a, port),
                )
                for a in addresses
            ]

        monkeypatch.setattr(socket, "getaddrinfo", fake)

    return _resolve


def test_an_ordinary_https_endpoint_is_allowed(resolves):
    resolves({"lms.university.edu": ["93.184.216.34"]})

    approved = egress.check("https://lms.university.edu/api/v1/courses")

    assert approved.host == "lms.university.edu"
    assert approved.address == "93.184.216.34"
    assert approved.port == 443


def test_an_explicit_port_that_is_normal_for_https_is_allowed(resolves):
    resolves({"lms.university.edu": ["93.184.216.34"]})

    assert egress.check("https://lms.university.edu:8443/hook").port == 8443


def test_the_cloud_metadata_address_is_refused(resolves):
    resolves({"metadata.example": ["169.254.169.254"]})

    with pytest.raises(EgressRefused) as refused:
        egress.check("https://metadata.example/latest/meta-data/")

    assert "169.254.169.254" in str(refused.value)


def test_it_is_refused_by_bare_address_too(resolves):
    resolves({"169.254.169.254": ["169.254.169.254"]})

    with pytest.raises(EgressRefused):
        egress.check("https://169.254.169.254/latest/meta-data/")


def test_an_ipv6_mapped_v4_address_does_not_slip_past(resolves):
    assert not egress._is_public("::ffff:169.254.169.254")
    assert ipaddress.ip_address("::ffff:169.254.169.254").ipv4_mapped is not None


def test_a_hostname_that_resolves_to_loopback_is_refused(resolves):
    resolves({"localtest.me": ["127.0.0.1"]})

    with pytest.raises(EgressRefused):
        egress.check("https://localtest.me/admin")


def test_one_private_address_among_public_ones_refuses_the_lot(resolves):
    resolves({"split.example": ["93.184.216.34", "10.0.3.7"]})

    with pytest.raises(EgressRefused) as refused:
        egress.check("https://split.example/")

    assert "10.0.3.7" in str(refused.value)


@pytest.mark.parametrize(
    "address",
    [
        "10.0.0.5",
        "172.16.4.9",
        "192.168.1.1",
        "127.0.0.1",
        "0.0.0.0",
        "100.64.1.1",
        "::1",
        "fd00::1",
    ],
)
def test_every_non_public_range_is_refused(resolves, address):
    resolves({"host.example": [address]})

    with pytest.raises(EgressRefused):
        egress.check("https://host.example/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "gopher://x/_hi", "ftp://x/y"])
def test_a_scheme_that_is_not_http_is_refused(url):
    with pytest.raises(EgressRefused):
        egress.check(url)


def test_plain_http_is_refused_by_default(resolves):
    resolves({"lms.university.edu": ["93.184.216.34"]})

    with pytest.raises(EgressRefused) as refused:
        egress.check("http://lms.university.edu/hook")

    assert "https" in str(refused.value)


def test_an_unusual_port_is_refused(resolves):
    resolves({"lms.university.edu": ["93.184.216.34"]})

    with pytest.raises(EgressRefused) as refused:
        egress.check("https://lms.university.edu:6379/")

    assert "6379" in str(refused.value)


def test_credentials_in_the_url_are_refused(resolves):
    resolves({"lms.university.edu": ["93.184.216.34"]})

    with pytest.raises(EgressRefused) as refused:
        egress.check("https://user:hunter2@lms.university.edu/")

    assert "credentials" in str(refused.value).lower()


def test_an_operator_can_allow_a_named_internal_host(resolves, settings):
    resolves({"moodle.internal": ["10.0.3.7"]})
    settings.GRADELLM = {
        **settings.GRADELLM,
        "EGRESS": {"ALLOW_HOSTS": ["moodle.internal"], "ALLOW_HTTP": False},
    }

    assert egress.check("https://moodle.internal/webservice").address == "10.0.3.7"


def test_the_allowance_is_for_that_host_only(resolves, settings):
    resolves({"moodle.internal": ["10.0.3.7"], "other.internal": ["10.0.3.8"]})
    settings.GRADELLM = {
        **settings.GRADELLM,
        "EGRESS": {"ALLOW_HOSTS": ["moodle.internal"]},
    }

    with pytest.raises(EgressRefused):
        egress.check("https://other.internal/")


def test_the_client_connects_to_the_address_that_was_checked(resolves):
    resolves({"hooks.example.com": ["93.184.216.34"]})

    transport, pinned = egress.client("https://hooks.example.com/inbound")
    with transport as client:
        assert pinned == "https://93.184.216.34:443/inbound"
        assert client.headers["Host"] == "hooks.example.com"


def test_the_pinned_client_does_not_follow_redirects(resolves):
    resolves({"hooks.example.com": ["93.184.216.34"]})

    transport, _ = egress.client("https://hooks.example.com/inbound")
    with transport as client:
        assert client.follow_redirects is False


def test_an_ipv6_address_is_bracketed_in_the_pinned_url(resolves):
    resolves({"hooks.example.com": ["2606:2800:220:1:248:1893:25c8:1946"]})

    _, pinned = egress.client("https://hooks.example.com/inbound")

    assert pinned.startswith("https://[2606:2800:220:1:248:1893:25c8:1946]:443/")


def test_a_connection_pointing_into_the_cluster_cannot_be_saved(resolves, tenant):
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    from gradellm.tenancy.models import Membership, Role

    resolves({"metadata.example": ["169.254.169.254"]})
    user = get_user_model().objects.create_user(username="admin-egress", password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=Role.ADMIN)
    api = APIClient()
    api.force_authenticate(user=user)

    response = api.post(
        "/api/v1/connections/",
        {
            "connector": "webhook",
            "label": "Exfiltrate",
            "config": {"url": "https://metadata.example/latest/meta-data/"},
        },
        format="json",
        HTTP_X_TENANT=tenant.slug,
    )

    assert response.status_code == 400, response.content
    assert "169.254.169.254" in response.content.decode()


def test_a_delivery_is_refused_even_if_the_row_predates_the_check(resolves, tenant):
    from gradellm.integrations.models import Connection, SyncLog
    from gradellm.integrations.registry import notify_connectors

    connection = Connection.objects.create(
        tenant=tenant,
        connector="webhook",
        label="Legacy",
        config={"url": "https://was-public.example/hook"},
        subscribed_events=["grade.released"],
        is_active=True,
    )
    resolves({"was-public.example": ["10.0.3.7"]})

    delivered = notify_connectors(tenant, event="grade.released", payload={"points": 90})

    assert delivered == 0
    log = SyncLog.objects.get(connection=connection)
    assert log.succeeded is False
    assert "10.0.3.7" in log.detail


def test_pinned_https_checks_the_original_hostname(settings, tmp_path, monkeypatch):
    import shutil
    import ssl
    import subprocess
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    import httpx

    openssl = shutil.which("openssl")
    if not openssl:
        pytest.skip("OpenSSL is required for the local TLS fixture")
    cert, key = tmp_path / "cert.pem", tmp_path / "key.pem"
    subprocess.run(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=notify.test",
            "-addext",
            "subjectAltName=DNS:notify.test",
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    received = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            received.append(self.headers["Host"])
            self.send_response(204)
            self.end_headers()

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    trust = ssl.create_default_context(cafile=str(cert))
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        port = server.server_port
        server.socket = context.wrap_socket(server.socket, server_side=True)
        settings.GRADELLM = {
            **settings.GRADELLM,
            "EGRESS": {"ALLOW_HOSTS": ["notify.test", "other.test"], "PORTS": [port]},
        }
        monkeypatch.setattr(egress, "_addresses", lambda host, port: ["127.0.0.1"])
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            for host in ("notify.test", "other.test"):
                client, pinned = egress.client(
                    f"https://{host}:{port}/", verify=trust, timeout=4, trust_env=False
                )
                with client:
                    if host == "notify.test":
                        assert client.get(pinned).status_code == 204
                    else:
                        with pytest.raises(
                            httpx.ConnectError, match="CERTIFICATE_VERIFY_FAILED"
                        ):
                            client.get(pinned)
            assert received == [f"notify.test:{port}"]
        finally:
            server.shutdown()
            thread.join(timeout=5)
