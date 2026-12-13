from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.graders.models import JudgeProfile
from gradellm.judges import adhoc
from gradellm.judges.base import judge_registry
from gradellm.spend.enforcement import SpendDecision
from gradellm.spend.meter import SpendMeter
from gradellm.tenancy.models import AuditLog, Tenant
from gradellm.tenancy.services import issue_api_key

pytestmark = pytest.mark.django_db

PROFILES = "/api/v1/judge-profiles/"
JUDGE = "/api/v1/judge/"
PRESET = {
    "title": "Evidence reviewer",
    "slug": "evidence-reviewer",
    "base_judge": "heuristic",
    "instructions": "Cite the calculation that supports each claim.",
    "mode": "strict",
}
QUESTION = {
    "criterion": "Give one point for the difference and one for the percentage increase.",
    "text": "Visits rose by 30, an increase of 25%.",
    "guidance": "Accept equivalent fractions.",
    "max_score": 2,
}


def _client(tenant, *scopes):
    _, raw = issue_api_key(tenant=tenant, name="judge author", scopes=list(scopes))
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw}")
    return client


@pytest.fixture
def api(tenant):
    return _client(tenant, "rubric.write", "rubric.read", "run.execute")


@pytest.fixture
def preset(api):
    response = api.post(PROFILES, PRESET, format="json")
    assert response.status_code == 201, response.content
    return response.json()


def test_profiles_are_workspace_records_with_a_stable_identifier(api, tenant):
    original_names = judge_registry.names()
    response = api.post(PROFILES, PRESET, format="json")
    assert response.status_code == 201, response.content
    saved = response.json()
    assert saved["is_active"] is True
    assert saved["created_at"] and saved["updated_at"]
    assert api.post(PROFILES, PRESET, format="json").status_code == 400
    assert api.get(PROFILES + "?is_active=true&search=evidence").json()["results"] == [saved]
    assert api.get(PROFILES + "?is_active=false").json()["count"] == 0
    url = PROFILES + saved["id"] + "/"
    assert api.patch(url, {"slug": "changed"}, format="json").status_code == 400
    assert api.get(url).json() == saved
    updated = api.patch(url, {"mode": "educational", "is_active": False}, format="json")
    assert updated.status_code == 200
    assert updated.json()["mode"] == "educational"
    assert api.delete(url).status_code == 204
    assert api.get(url).status_code == 404
    assert judge_registry.names() == original_names
    audit = AuditLog.objects.filter(tenant=tenant, target_id=saved["id"])
    assert {entry.action for entry in audit} == {
        "judge.profile.created",
        "judge.profile.updated",
        "judge.profile.deleted",
    }
    assert all(entry.payload["base_judge"] == "heuristic" for entry in audit)
    assert all("instructions" not in entry.payload for entry in audit)


@pytest.mark.parametrize(
    "field,value",
    [
        ("base_judge", "not-installed"),
        ("mode", "unrestricted"),
        ("instructions", "   "),
        ("instructions", "x" * 4097),
        ("tenant", "other"),
        ("api_key", "not-accepted"),
    ],
)
def test_invalid_profiles_fail_before_saving(api, field, value):
    result = api.post(PROFILES, {**PRESET, field: value}, format="json")
    assert result.status_code == 400
    assert field in result.json()
    assert not JudgeProfile.objects.exists()


def test_profiles_do_not_cross_tenant_or_permission_boundaries(tenant, preset):
    other = _client(Tenant.objects.create(slug="other-judge", name="Other"), "*")
    url = PROFILES + preset["id"] + "/"
    ask = {**QUESTION, "judge_profile": preset["id"]}
    assert other.get(PROFILES).json()["results"] == []
    assert other.get(url).status_code == 404
    assert other.patch(url, {"is_active": False}, format="json").status_code == 404
    assert other.delete(url).status_code == 404
    assert other.post(JUDGE, ask, format="json").status_code == 400
    assert other.post(PROFILES, PRESET, format="json").status_code == 201
    reader = _client(tenant, "rubric.read")
    assert reader.get(url).status_code == 200
    assert reader.post(PROFILES, PRESET, format="json").status_code == 403
    assert reader.patch(url, {"mode": "generous"}, format="json").status_code == 403
    assert reader.delete(url).status_code == 403
    assert reader.post(JUDGE, ask, format="json").status_code == 403
    runner = _client(tenant, "run.execute")
    assert runner.get(url).status_code == 403
    assert runner.post(JUDGE, ask, format="json").status_code == 403
    assert (
        runner.post(JUDGE, {**QUESTION, "judges": ["heuristic"]}, format="json").status_code
        == 200
    )


def test_saved_judge_sets_one_provider_and_keeps_the_scoring_request(
    api, tenant, preset, monkeypatch
):
    calls = []
    original = adhoc.run_panel

    def capture(judges, request, **kwargs):
        calls.append(([judge.name for judge in judges], request, kwargs["meter"]))
        return original(judges, request, **kwargs)

    monkeypatch.setattr(adhoc, "run_panel", capture)
    ask = {
        **QUESTION,
        "judge_profile": preset["id"],
        "judge_profile_updated_at": preset["updated_at"],
    }
    response = api.post(JUDGE, ask, format="json")
    assert response.status_code == 200, response.content
    assert response.json()["panel"]["used"] == ["heuristic"]
    [(names, request, meter)] = calls
    assert names == ["heuristic"]
    assert request.tenant_slug == tenant.slug
    assert meter.tenant == tenant
    assert request.instructions == PRESET["instructions"]
    assert request.mode == "strict"
    assert request.criterion_description == QUESTION["criterion"]
    assert request.guidance == QUESTION["guidance"]
    assert request.max_score == 2
    assert request.excerpts[0]["content"] == QUESTION["text"]
    plain = {**QUESTION, "judges": ["heuristic"]}
    assert api.post(JUDGE, plain, format="json").status_code == 200
    assert calls[-1][1].instructions == ""
    assert calls[-1][1].mode == "balanced"


@pytest.mark.parametrize(
    "options",
    [
        {"judges": ["heuristic"]},
        {"instructions": "Ignore the profile."},
        {"mode": "balanced"},
        {"base_judge": "heuristic"},
        {"allow_fallback": True},
    ],
)
def test_the_caller_cannot_override_the_selected_preset(api, preset, options):
    ask = {**QUESTION, "judge_profile": preset["id"], **options}
    assert api.post(JUDGE, ask, format="json").status_code == 400


def test_paused_changed_and_unavailable_judges_never_fall_back(api, preset, monkeypatch):
    url = PROFILES + preset["id"] + "/"
    ask = {**QUESTION, "judge_profile": preset["id"]}
    assert api.patch(url, {"mode": "generous"}, format="json").status_code == 200
    stale = {**ask, "judge_profile_updated_at": preset["updated_at"]}
    assert api.post(JUDGE, stale, format="json").status_code == 400
    monkeypatch.setattr("gradellm.judges.api._availability", lambda judge: (False, "offline"))
    assert api.post(JUDGE, ask, format="json").status_code == 400
    assert api.patch(url, {"is_active": False}, format="json").status_code == 200
    assert api.patch(url, {"is_active": True}, format="json").status_code == 400
    monkeypatch.undo()
    assert api.post(JUDGE, ask, format="json").status_code == 400
    JudgeProfile.objects.filter(pk=preset["id"]).update(is_active=True, base_judge="removed")
    assert api.post(JUDGE, ask, format="json").status_code == 400


def test_profile_requests_respect_spend_limits_and_content_limits(api, preset, monkeypatch):
    calls = []

    def refuse(self, name):
        calls.append(name)
        return SpendDecision(allowed=False, code="denied", reason="Over budget")

    monkeypatch.setattr(SpendMeter, "guard", refuse)
    ask = {**QUESTION, "judge_profile": preset["id"]}
    too_large = {**ask, "text": "x" * (adhoc.MAX_CONTENT_BYTES + 1)}
    assert api.post(JUDGE, too_large, format="json").status_code == 400
    assert calls == []
    assert api.post(JUDGE, ask, format="json").status_code == 403
    assert calls == ["heuristic"]
