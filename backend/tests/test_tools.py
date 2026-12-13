from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.graders.models import SKILLS
from gradellm.tenancy.models import Membership, Role
from gradellm.tools.base import highest_risk, tool_registry, tools_for_skills

pytestmark = pytest.mark.django_db


def _member(tenant, role=Role.INSTRUCTOR, username="tool-reader"):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username=username, password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=role)
    return user


@pytest.fixture
def api(tenant):
    client = APIClient()
    client.force_authenticate(user=_member(tenant))
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


def test_every_tool_a_skill_grants_actually_exists():
    registered = {spec.name for spec in tool_registry.all()}
    declared = {name for skill in SKILLS.values() for name in skill["tools"]}
    assert declared - registered == set()


def test_every_registered_tool_is_reachable_through_some_skill():
    registered = {spec.name for spec in tool_registry.all()}
    declared = {name for skill in SKILLS.values() for name in skill["tools"]}
    assert registered - declared == set()


def test_the_registry_agrees_with_the_harness_about_what_exists():
    from gradellm.agents.subagents import Specialist
    from gradellm.agents.tools import TOOL_SURFACE

    registered = {spec.name for spec in tool_registry.all()}
    assert set(TOOL_SURFACE) <= registered

    default = Specialist(name="x", description="", brief="")
    assert set(default.fs_tools) <= registered


def test_reading_the_submission_carries_no_risk_and_needs_no_sandbox():
    for spec in tools_for_skills(["read"]):
        assert spec.risk == "none"
        assert spec.requires_sandbox is False


def test_anything_that_writes_is_confined_to_the_probe_directory():
    for spec in tools_for_skills(["probe", "edit"]):
        assert spec.scope == "probe"
        assert spec.requires_sandbox is True


def test_a_profile_that_can_edit_carries_the_highest_risk():
    assert highest_risk(tools_for_skills(["read"])) == "none"
    assert highest_risk(tools_for_skills(["read", "execute"])) == "elevated"
    assert highest_risk(tools_for_skills(["read", "execute", "edit"])) == "high"


def test_the_catalogue_lists_every_tool_with_its_schema(api):
    response = api.get("/api/v1/tools/")
    assert response.status_code == 200

    tools = {row["name"]: row for row in response.data["tools"]}
    assert set(tools) == {spec.name for spec in tool_registry.all()}

    run = tools["run_command"]
    assert run["requires_sandbox"] is True
    assert run["risk"] == "elevated"
    assert run["granted_by"] == ["execute"]
    assert run["parameters"]["required"] == ["command"]


def test_the_catalogue_is_not_public():
    anonymous = APIClient()
    assert anonymous.get("/api/v1/tools/").status_code in {401, 403}


def test_the_skill_catalogue_carries_the_same_tools_as_the_registry(api):
    response = api.get("/api/v1/skills/")
    assert response.status_code == 200

    for skill in response.data["skills"]:
        names = {spec["name"] for spec in skill["tool_specs"]}
        assert names == set(skill["tools"])
        assert names == {spec.name for spec in tools_for_skills([skill["name"]])}


def test_the_edit_skill_says_what_it_can_really_do():
    detail = SKILLS["edit"]["detail"]
    assert "gradellm_probe/" in detail
    assert "refused" in detail
    assert "execute" in SKILLS["edit"]["requires"]


class TestToolActions:
    def _context(self, tenant, submission, **extra):
        from gradellm.evaluation.orchestrator import asset_view
        from gradellm.tools.actions import ToolContext

        return ToolContext(
            tenant_slug=tenant.slug,
            assets=tuple(asset_view(a) for a in submission.assets.all()),
            **extra,
        )

    def test_listing_assets_says_what_each_file_is(self, tenant, submission):
        from gradellm.tools.actions import list_assets

        output = list_assets(self._context(tenant, submission))

        assert "src/inventory.py" in output
        assert "source_code" in output
        assert "README.md" in output
        assert "markdown" in output

    def test_listing_assets_without_an_inventory_says_so_rather_than_lying(self):
        from gradellm.tools.actions import ToolContext, list_assets

        assert "not available" in list_assets(ToolContext())

    def test_inspecting_a_file_returns_what_a_worker_measured(self, tenant, submission):
        from gradellm.tools.actions import inspect_asset

        output = inspect_asset(self._context(tenant, submission), "README.md")

        assert "README.md is a markdown" in output
        assert "doc.statistics" in output
        assert "doc.word_count" in output

    def test_inspecting_a_file_that_is_not_there_names_the_ones_that_are(
        self, tenant, submission
    ):
        from gradellm.tools.actions import inspect_asset

        output = inspect_asset(self._context(tenant, submission), "nope.py")

        assert "no file at 'nope.py'" in output
        assert "README.md" in output

    def test_a_file_can_be_inspected_by_its_bare_name(self, tenant, submission):
        from gradellm.tools.actions import inspect_asset

        output = inspect_asset(self._context(tenant, submission), "inventory.py")

        assert "src/inventory.py is a source_code" in output

    def test_a_worker_that_raises_is_reported_rather_than_propagated(
        self, tenant, submission, monkeypatch
    ):
        from gradellm.tools.actions import inspect_asset
        from gradellm.workers.base import worker_registry

        worker = worker_registry.get("doc.statistics")

        def explode(ctx, evidence):
            raise RuntimeError("the parser gave up")

        monkeypatch.setattr(worker, "run", explode)

        output = inspect_asset(self._context(tenant, submission), "README.md")

        assert "could not read it: RuntimeError" in output

    def test_reading_evidence_without_a_run_says_so(self):
        from gradellm.tools.actions import ToolContext, read_evidence

        assert "not available" in read_evidence(ToolContext())

    def test_reading_evidence_returns_what_was_recorded(self, tenant, submission, rubric):
        from gradellm.core.enums import EvidenceKind, Modality
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.evidence.models import Evidence
        from gradellm.tools.actions import ToolContext, read_evidence

        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        Evidence.objects.create(
            tenant=tenant,
            run=run,
            key="tests.pass_ratio",
            kind=EvidenceKind.METRIC,
            modality=Modality.EXECUTION,
            summary="18 of 20 tests passed (90%)",
            producer="sandbox.tests",
        )
        Evidence.objects.create(
            tenant=tenant,
            run=run,
            key="security.hardcoded_secret",
            kind=EvidenceKind.VIOLATION,
            modality=Modality.STATIC,
            severity="high",
            summary="An API key is committed in settings.py",
            producer="code.risk",
        )

        output = read_evidence(ToolContext(run_id=str(run.id), tenant_slug=tenant.slug))

        assert "18 of 20 tests passed" in output
        assert "! [static] security.hardcoded_secret (high)" in output

        narrowed = read_evidence(
            ToolContext(run_id=str(run.id), tenant_slug=tenant.slug), "tests."
        )
        assert "tests.pass_ratio" in narrowed
        assert "security." not in narrowed

    def test_reading_a_criterion_gives_its_anchors_and_weight(self, tenant, rubric):
        from gradellm.evaluation.orchestrator import criterion_view
        from gradellm.tools.actions import ToolContext, read_criterion

        criterion = rubric.criteria.first()
        output = read_criterion(ToolContext(criterion=criterion_view(criterion)))

        assert criterion.title in output
        assert str(criterion.weight) in output

    def test_reading_a_criterion_outside_a_criterion_step_says_so(self):
        from gradellm.tools.actions import ToolContext, read_criterion

        assert "not available" in read_criterion(ToolContext())

    def test_running_tests_without_a_sandbox_says_so(self):
        from gradellm.tools.actions import ToolContext, run_tests

        assert "no sandbox is open" in run_tests(ToolContext())

    def test_running_tests_reports_a_pass_and_a_failure_per_case(
        self, tenant, assignment, rubric, submission
    ):
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.tools.actions import ToolContext, run_tests
        from tests.test_defined_tests import add_case, build_suite, fake_session

        suite = build_suite(tenant, assignment)
        add_case(suite, "builds", "make build", points=2)
        add_case(suite, "greets", "./greet", points=1)

        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        session = fake_session({"make build": {"exit_code": 0}, "./greet": {"exit_code": 3}})

        output = run_tests(
            ToolContext(run_id=str(run.id), tenant_slug=tenant.slug, session=session)
        )

        assert "2 of 3 point(s), 1 passed, 1 failed" in output
        assert "PASS builds" in output
        assert "FAIL greets" in output

    def test_running_a_suite_that_does_not_apply_says_what_does(
        self, tenant, assignment, rubric, submission
    ):
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.tools.actions import ToolContext, run_tests
        from tests.test_defined_tests import build_suite

        build_suite(tenant, assignment, slug="acceptance")
        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)

        output = run_tests(
            ToolContext(run_id=str(run.id), tenant_slug=tenant.slug, session=object()),
            suite="nonexistent",
        )

        assert "no active suite named 'nonexistent'" in output
        assert "acceptance" in output


class TestBothHarnessesSpeakTheSameVocabulary:
    def test_the_deepagents_harness_names_only_registered_tools(self):
        from gradellm.agents.tools import TOOL_SURFACE

        registered = {spec.name for spec in tool_registry.all()}
        assert set(TOOL_SURFACE) <= registered

    def test_the_anthropic_judge_names_only_registered_tools(self):
        from gradellm.judges.providers.agentic import AgenticJudge

        registered = {spec.name for spec in tool_registry.all()}
        judge = AgenticJudge.__new__(AgenticJudge)
        names = {
            getattr(tool, "name", getattr(tool, "__name__", ""))
            for tool in judge._build_tools(object(), [])
        }
        assert names <= registered, f"undeclared tool(s): {sorted(names - registered)}"

    def test_both_harnesses_agree_on_what_a_tool_is_called(self):
        from gradellm.agents.tools import TOOL_SURFACE
        from gradellm.judges.providers.agentic import AgenticJudge

        judge = AgenticJudge.__new__(AgenticJudge)
        anthropic = {
            getattr(tool, "name", getattr(tool, "__name__", ""))
            for tool in judge._build_tools(object(), [])
        }

        shared = anthropic & set(TOOL_SURFACE)
        assert "run_command" in shared
        assert "read_file" in shared
        assert "ls" in shared
        assert "write_probe_test" in shared
        assert "inspect_asset" in shared
