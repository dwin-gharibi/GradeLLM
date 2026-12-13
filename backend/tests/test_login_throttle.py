from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from rest_framework.test import APIClient

pytestmark = pytest.mark.django_db

LOGIN = "/api/auth/token/"


@pytest.fixture(autouse=True)
def _empty_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def instructor(db):
    return get_user_model().objects.create_user(
        username="instructor", password="a-long-enough-password"
    )


def attempt(client, password: str, address: str = "203.0.113.9"):
    return client.post(
        LOGIN,
        {"username": "instructor", "password": password},
        format="json",
        REMOTE_ADDR=address,
    )


class TestGuessingAPassword:
    def test_it_is_cut_off_rather_than_allowed_to_run(self, instructor, settings):
        settings.REST_FRAMEWORK = {
            **settings.REST_FRAMEWORK,
            "DEFAULT_THROTTLE_RATES": {
                **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
                "login": "5/minute",
            },
        }
        client = APIClient()

        codes = [attempt(client, f"wrong-{n}").status_code for n in range(9)]

        assert 429 in codes, (
            "the login endpoint was simplejwt's own view with the project's "
            "default throttle, which does nothing without a tenant - so a "
            "password could be guessed at as fast as the network allowed"
        )
        assert codes.count(429) >= 3

    def test_the_right_password_still_works_within_the_limit(self, instructor):
        client = APIClient()

        response = attempt(client, "a-long-enough-password")

        assert response.status_code == 200
        assert "access" in response.json()

    def test_one_address_being_cut_off_does_not_lock_out_another(self, instructor, settings):
        settings.REST_FRAMEWORK = {
            **settings.REST_FRAMEWORK,
            "DEFAULT_THROTTLE_RATES": {
                **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
                "login": "3/minute",
            },
        }
        client = APIClient()
        for n in range(6):
            attempt(client, f"wrong-{n}", address="203.0.113.9")

        elsewhere = attempt(client, "a-long-enough-password", address="198.51.100.4")

        assert elsewhere.status_code == 200, (
            "keying the limit on the whole endpoint would let one attacker "
            "lock every instructor out"
        )


class TestRefreshing:
    def test_the_refresh_endpoint_is_held_to_the_same_limit(self, settings):
        settings.REST_FRAMEWORK = {
            **settings.REST_FRAMEWORK,
            "DEFAULT_THROTTLE_RATES": {
                **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
                "login": "3/minute",
            },
        }
        client = APIClient()

        codes = [
            client.post(
                "/api/auth/token/refresh/",
                {"refresh": "not-a-token"},
                format="json",
                REMOTE_ADDR="203.0.113.9",
            ).status_code
            for _ in range(6)
        ]

        assert 429 in codes

    def test_spoofed_x_forwarded_for_cannot_bypass_login_throttle(self, instructor, settings):
        settings.REST_FRAMEWORK = {
            **settings.REST_FRAMEWORK,
            "DEFAULT_THROTTLE_RATES": {
                **settings.REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"],
                "login": "3/minute",
            },
        }
        client = APIClient()
        codes = [
            client.post(
                LOGIN,
                {"username": "instructor", "password": f"wrong-{n}"},
                format="json",
                REMOTE_ADDR="203.0.113.55",
                HTTP_X_FORWARDED_FOR=f"10.0.0.{n + 1}",
            ).status_code
            for n in range(6)
        ]
        assert 429 in codes
