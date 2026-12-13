from __future__ import annotations

import pytest
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

URL = "/api/v1/metrics"


@pytest.fixture
def loopback_only(settings):
    settings.GRADELLM = {
        **settings.GRADELLM,
        "METRICS_NETWORKS": ["127.0.0.0/8", "::1"],
        "METRICS_TOKEN": "",
        "TRUSTED_PROXIES": [],
    }
    return settings


class TestWhoCanReadTheMetrics:
    def test_dedicated_scrape_port_under_production_redirects(self, loopback_only):
        loopback_only.GRADELLM = {**loopback_only.GRADELLM, "METRICS_PORT": "9100"}
        loopback_only.SECURE_SSL_REDIRECT = True
        loopback_only.SECURE_REDIRECT_EXEMPT = [r"^api/v1/metrics$"]
        client = APIClient()
        assert client.get(URL, SERVER_PORT="9100").status_code == 200
        assert client.get(URL, SERVER_PORT="9100", REMOTE_ADDR="203.0.113.9").status_code == 403
        assert client.get(URL, SERVER_PORT="8000", secure=True).status_code == 404
        assert client.get("/api/v1/runs/", SERVER_PORT="9100").status_code == 404
        assert client.get("/api/v1/runs/", SERVER_PORT="8000").status_code == 301

    def test_a_stranger_is_refused(self, loopback_only):
        response = APIClient().get(URL, REMOTE_ADDR="203.0.113.9")

        assert response.status_code == 403, (
            "queue depths, request rates and judge disagreement are a map of "
            "how this install is doing, and anyone who could reach the API "
            "could read it"
        )

    def test_a_scrape_from_an_allowed_network_is_served(self, loopback_only):
        response = APIClient().get(URL, REMOTE_ADDR="127.0.0.1")

        assert response.status_code == 200
        assert b"gradellm_" in response.content

    def test_a_token_holder_is_served_from_anywhere(self, settings):
        settings.GRADELLM = {
            **settings.GRADELLM,
            "METRICS_NETWORKS": ["127.0.0.0/8"],
            "METRICS_TOKEN": "a-long-scrape-token",
        }

        response = APIClient().get(
            URL, REMOTE_ADDR="203.0.113.9", HTTP_AUTHORIZATION="Bearer a-long-scrape-token"
        )

        assert response.status_code == 200

    def test_a_wrong_token_is_still_refused(self, settings):
        settings.GRADELLM = {
            **settings.GRADELLM,
            "METRICS_NETWORKS": ["127.0.0.0/8"],
            "METRICS_TOKEN": "a-long-scrape-token",
        }

        response = APIClient().get(
            URL, REMOTE_ADDR="203.0.113.9", HTTP_AUTHORIZATION="Bearer not-the-token"
        )

        assert response.status_code == 403

    def test_a_forged_forwarded_address_does_not_get_in(self, loopback_only):
        response = APIClient().get(
            URL, REMOTE_ADDR="203.0.113.9", HTTP_X_FORWARDED_FOR="127.0.0.1"
        )

        assert response.status_code == 403, (
            "the peer is not a trusted proxy, so its claim about who it is "
            "forwarding for carries no weight"
        )

    def test_behind_a_trusted_proxy_the_real_caller_is_judged(self, settings):
        settings.GRADELLM = {
            **settings.GRADELLM,
            "METRICS_NETWORKS": ["10.0.0.0/8"],
            "METRICS_TOKEN": "",
            "TRUSTED_PROXIES": ["10.0.0.0/8"],
        }

        refused = APIClient().get(
            URL, REMOTE_ADDR="10.0.0.7", HTTP_X_FORWARDED_FOR="203.0.113.9"
        )
        served = APIClient().get(URL, REMOTE_ADDR="10.0.0.7", HTTP_X_FORWARDED_FOR="10.0.0.42")

        assert refused.status_code == 403
        assert served.status_code == 200


class TestWhatAStrangerLearnsFromCapabilities:
    def test_it_does_not_say_which_credentials_are_configured(self):
        body = APIClient().get("/api/v1/capabilities/").json()

        for section in ("ocr", "stt", "tts"):
            for entry in body.get(section, []):
                assert "reason" not in entry, (
                    "the reason a provider is unavailable names the environment "
                    "variable it wanted or the package it is missing, which "
                    "tells a stranger what to go after"
                )

    def test_it_still_says_what_the_install_can_do(self):
        body = APIClient().get("/api/v1/capabilities/").json()

        assert body["judges"], "the page exists to answer this"
        assert all("available" in entry for entry in body["ocr"])
