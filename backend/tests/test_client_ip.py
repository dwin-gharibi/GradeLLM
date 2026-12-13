from __future__ import annotations

import pytest
from django.test import RequestFactory

from gradellm.core.requests import client_ip

PROXY = "10.0.0.7"
REAL = "203.0.113.9"


def request_from(remote: str, forwarded: str | None = None):
    extra = {"REMOTE_ADDR": remote}
    if forwarded is not None:
        extra["HTTP_X_FORWARDED_FOR"] = forwarded
    return RequestFactory().get("/", **extra)


class TestWhoTheRequestCameFrom:
    def test_with_no_trusted_proxy_the_header_is_ignored(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "TRUSTED_PROXIES": []}

        found = client_ip(request_from(PROXY, f"{REAL}, 198.51.100.1"))

        assert found == PROXY, (
            "believing x-forwarded-for from an untrusted peer lets any client "
            "write whatever address it likes into the audit log"
        )

    def test_behind_a_trusted_proxy_the_client_is_recovered(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "TRUSTED_PROXIES": ["10.0.0.0/8"]}

        assert client_ip(request_from(PROXY, REAL)) == REAL

    def test_a_spoofed_prefix_does_not_win(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "TRUSTED_PROXIES": ["10.0.0.0/8"]}

        found = client_ip(request_from(PROXY, f"1.2.3.4, {REAL}"))

        assert found == REAL, (
            "the chain is read from the right, so a client prepending its own "
            "entry cannot displace the address the trusted proxy recorded"
        )

    def test_a_chain_of_trusted_hops_is_walked_through(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "TRUSTED_PROXIES": ["10.0.0.0/8"]}

        found = client_ip(request_from(PROXY, f"{REAL}, 10.0.0.3, 10.0.0.4"))

        assert found == REAL

    def test_no_header_falls_back_to_the_peer(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "TRUSTED_PROXIES": ["10.0.0.0/8"]}

        assert client_ip(request_from(PROXY)) == PROXY

    @pytest.mark.parametrize("junk", ["not-an-ip", "", "999.999.999.999"])
    def test_junk_in_the_header_is_not_trusted_as_a_hop(self, settings, junk):
        settings.GRADELLM = {**settings.GRADELLM, "TRUSTED_PROXIES": ["10.0.0.0/8"]}

        assert client_ip(request_from(PROXY, junk)) in {junk.strip(), PROXY}

    def test_a_nonsense_network_in_the_setting_is_skipped(self, settings):
        settings.GRADELLM = {**settings.GRADELLM, "TRUSTED_PROXIES": ["nonsense"]}

        assert client_ip(request_from(PROXY, REAL)) == PROXY
