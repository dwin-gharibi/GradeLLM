from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from gradellm.tenancy.models import Membership, Role

pytestmark = pytest.mark.django_db


@pytest.fixture
def admin(db):
    return get_user_model().objects.create_user(
        username="admin", password="test-password", is_staff=True
    )


@pytest.fixture
def client(admin, tenant):
    Membership.objects.create(tenant=tenant, user=admin, role=Role.ADMIN)
    api = APIClient()
    api.force_authenticate(user=admin)
    return api


class TestAQueryParameterIsNotTrusted:
    def test_a_filter_that_is_not_a_uuid_is_refused_not_a_crash(self, client):
        response = client.get("/api/v1/analytics/?assignment=notauuid")

        assert response.status_code == 400, (
            "an unparseable id reaches the ORM, which raises a Django "
            "ValidationError that DRF does not map - so a typo in a query "
            "string is answered with a 500"
        )

    def test_a_limit_that_is_not_a_number_is_refused_not_a_crash(self, client):
        response = client.get("/api/v1/configuration/config/history/?limit=abc")

        assert response.status_code == 400

    @pytest.mark.parametrize("limit", ["-5", "0", "99999"])
    def test_a_limit_out_of_range_is_clamped_rather_than_obeyed(self, client, limit):
        response = client.get(f"/api/v1/configuration/config/history/?limit={limit}")

        assert response.status_code == 200
        assert len(response.json()["versions"]) <= 200


class TestAFeatureFlagThatDoesNotExist:
    @pytest.mark.parametrize(
        "payload", [{}, {"enabled": True}, {"enabled": False}], ids=["clear", "on", "off"]
    )
    def test_it_is_a_404_whatever_you_ask_of_it(self, client, payload):
        response = client.post(
            "/api/v1/configuration/flags/no-such-flag/", payload, format="json"
        )

        assert response.status_code == 404, (
            "clearing an override for an unknown flag does not raise, so the "
            "response is built outside the handler that catches the registry "
            "error and the read of the flag crashes instead"
        )


class TestImportingConfiguration:
    def test_a_body_with_no_document_is_refused_not_a_crash(self, client):
        response = client.post("/api/v1/configuration/config/import/", {}, format="json")

        assert response.status_code == 400, (
            "the view falls back to request.body after DRF has already read the "
            "stream, which raises RawPostDataException"
        )

    def test_a_document_posted_as_yaml_is_read(self, client):
        response = client.post(
            "/api/v1/configuration/config/import/",
            "quotas:\n  runs_per_minute: 42\n",
            content_type="text/yaml",
        )

        assert response.status_code == 201, response.content[:300]

    def test_a_document_sent_under_a_key_is_read(self, client):
        response = client.post(
            "/api/v1/configuration/config/import/",
            {"yaml": "quotas:\n  runs_per_minute: 43\n", "reason": "a test"},
            format="json",
        )

        assert response.status_code == 201, response.content[:300]
