from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db


@pytest.fixture
def api(tenant):
    _, raw = issue_api_key(tenant=tenant, name="paging", scopes=["*"])
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return client


@pytest.fixture
def many_learners(tenant):
    from gradellm.submissions.models import Learner

    Learner.objects.bulk_create(
        [
            Learner(
                tenant=tenant,
                display_name=f"Learner {index:03d}",
                email=f"learner{index:03d}@example.edu",
            )
            for index in range(250)
        ]
    )


def test_page_size_is_honoured(api, many_learners):
    body = api.get("/api/v1/learners/?page_size=7").json()

    assert len(body["results"]) == 7
    assert body["count"] == 250


def test_limit_is_accepted_as_a_synonym(api, many_learners):
    assert len(api.get("/api/v1/learners/?limit=3").json()["results"]) == 3


def test_page_size_wins_when_both_are_sent(api, many_learners):
    assert len(api.get("/api/v1/learners/?limit=3&page_size=9").json()["results"]) == 9


def test_an_enormous_page_is_capped_rather_than_served(api, many_learners):
    body = api.get("/api/v1/learners/?page_size=500000").json()

    assert len(body["results"]) == 200
    assert body["next"], "capping must still leave a way to reach the rest"


def test_nonsense_falls_back_to_the_default_rather_than_erroring(api, many_learners):
    assert len(api.get("/api/v1/learners/?page_size=all").json()["results"]) == 50


def test_zero_and_negative_are_ignored(api, many_learners):
    for value in ("0", "-5"):
        assert len(api.get(f"/api/v1/learners/?page_size={value}").json()["results"]) == 50


def test_paging_actually_walks_the_whole_set(api, many_learners):
    seen: list[str] = []
    url = "/api/v1/learners/?page_size=25"
    while url:
        body = api.get(url).json()
        seen.extend(row["id"] for row in body["results"])
        url = body["next"]
        if url:
            url = url[url.index("/api/") :]

    assert len(seen) == 250
    assert len(set(seen)) == 250, "a row appeared on two pages"
