import threading
from decimal import Decimal

import pytest
from rest_framework.test import APIClient

from gradellm.actions.base import ActionRefused
from gradellm.actions.rejudge import rejudge
from gradellm.core.exceptions import JudgeError
from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.judges.base import JudgeVerdict, judge_registry
from gradellm.rubrics.models import Rubric
from gradellm.tenancy.models import Tenant
from gradellm.tenancy.services import issue_api_key

BASE = "/api/v1/pipelines/"


def client(tenant, *scopes):
    _, token = issue_api_key(tenant=tenant, name="pipeline tests", scopes=list(scopes or ["*"]))
    api = APIClient()
    api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return api


@pytest.fixture
def spec():
    def branch(name, points):
        return {
            "title": name,
            "points": points,
            "judge": "heuristic",
            "criterion": f"Review {name}.",
        }

    return {
        "title": "Software design",
        "stages": [
            {
                "title": "Checks",
                "branches": [branch("Correctness", 50), branch("Readability", 30)],
            },
            {"title": "Review", "branches": [branch("Documentation", 20)]},
        ],
    }


@pytest.fixture
def pipeline(tenant, spec):
    result = client(tenant).post(BASE, spec, format="json")
    assert result.status_code == 201, result.data
    assert result.data["total_points"] == 100
    return Rubric.objects.get(pk=result.data["id"])


def test_version_isolation_and_access(tenant, pipeline, spec):
    api = client(tenant)
    path = f"{BASE}{pipeline.pk}/"
    other = client(Tenant.objects.create(slug="other", name="Elsewhere"))
    assert other.get(BASE).data["count"] == 0
    assert other.get(path).status_code == 404
    assert other.post(path + "versions/", spec, format="json").status_code == 404
    reader = client(tenant, "rubric.read")
    assert reader.get(path).data["stages"] == spec["stages"]
    assert reader.post(BASE, spec, format="json").status_code == 403
    assert reader.post(path + "versions/", spec, format="json").status_code == 403
    assert client(tenant, "run.read").get(BASE).status_code == 403
    spec["stages"].reverse()
    new = api.post(path + "versions/", spec, format="json")
    assert new.status_code == 201
    assert new.data["is_latest"]
    assert not api.get(path).data["is_latest"]
    assert api.get(f"/api/v1/rubrics/{pipeline.pk}/").data["is_pipeline"]
    assert (
        api.post(
            "/api/v1/rubrics/", {"slug": pipeline.slug, "title": "Duplicate"}, format="json"
        ).status_code
        == 400
    )
    assert new.data["slug"] == pipeline.slug and new.data["version"] == 2
    assert api.post(path + "versions/", spec, format="json").status_code == 409
    assert api.get(path).data["stages"][0]["title"] == "Checks"
    assert (
        api.post(f"/api/v1/rubrics/{pipeline.pk}/versions/", {}, format="json").status_code
        == 400
    )
    assert api.delete(f"/api/v1/rubrics/{pipeline.pk}/").status_code == 400


@pytest.mark.parametrize(
    "field", ["stages", "branches", "judge", "points", "criterion", "too_many", "too_wide"]
)
def test_rejects_invalid_pipelines(tenant, spec, field):
    stage = spec["stages"][0]
    if field == "stages":
        spec["stages"] = []
    elif field == "branches":
        stage["branches"] = []
    elif field == "too_many":
        spec["stages"] *= 5
    elif field == "too_wide":
        stage["branches"] *= 3
    else:
        stage["branches"][0][field] = {"judge": "missing", "points": 0, "criterion": " "}[field]
    assert client(tenant).post(BASE, spec, format="json").status_code == 400
    assert not Rubric.objects.exists()


def test_parallel_ordered_pipeline(submission, pipeline, monkeypatch):
    barrier = threading.Barrier(2, timeout=3)
    seen = {}

    def judge(request):
        name = request.criterion_title
        seen[name] = request.guidance
        if name != "Documentation":
            barrier.wait()
        return JudgeVerdict(
            score={"Correctness": 40, "Readability": 15, "Documentation": 20}[name],
            max_score=request.max_score,
            reasoning=name,
            model="test",
            confidence=0.95,
            cost_usd=Decimal("0.02"),
            tokens_used=25,
        )

    monkeypatch.setattr(judge_registry.get("heuristic"), "judge", judge)
    run = run_evaluation(
        create_run(
            submission=submission, rubric=pipeline, options={"workers": ["code.metrics"]}
        )
    )
    assert run.status in {"completed", "needs_review"}, run.error
    assert "Correctness (stage-1-branch-1): 40 / 50" in seen["Documentation"]
    assert "Readability (stage-1-branch-2): 15 / 30" in seen["Documentation"]
    assert run.spend_records.count() == 3
    assert run.grade.total_points == 75
    assert run.grade.max_points == 100
    assert run.total_tokens == 75 and run.total_cost_usd == Decimal("0.06")
    assert run.steps.filter(worker="judge.stage").count() == 2
    with pytest.raises(ActionRefused, match="pipeline"):
        rejudge(run=run, actor=None, judges=["heuristic"])


def test_failed_branch_stops_pipeline(submission, pipeline, monkeypatch):
    calls = []

    def judge(request):
        calls.append(request.criterion_title)
        if request.criterion_title == "Readability":
            raise JudgeError("Invalid output")
        return JudgeVerdict(
            score=10, max_score=request.max_score, reasoning="ok", tokens_used=11
        )

    monkeypatch.setattr(judge_registry.get("heuristic"), "judge", judge)
    run = run_evaluation(create_run(submission=submission, rubric=pipeline))
    assert run.status == "failed"
    assert "Readability" in run.error
    assert not hasattr(run, "grade")
    assert run.total_tokens == 11
    assert sorted(calls) == ["Correctness", "Readability"]
    assert run.steps.filter(worker="judge.stage", status="skipped").exists()


@pytest.mark.parametrize("reason", ["unavailable", "budget", "refused"])
def test_unavailable_or_refused_judges_never_fall_back(
    submission, pipeline, monkeypatch, reason
):
    from gradellm.spend import enforcement
    from gradellm.spend.enforcement import SpendDecision

    judge = judge_registry.get("heuristic")
    monkeypatch.setattr(judge, "judge", lambda request: pytest.fail("Judge should not run"))
    options = {"workers": ["code.metrics"]}
    if reason == "budget":
        options["budget_usd"] = 0
    elif reason == "unavailable":
        monkeypatch.setattr(judge, "is_available", lambda: False)
    else:
        monkeypatch.setattr(
            enforcement,
            "check_call",
            lambda **kwargs: SpendDecision(
                allowed=False, code="key_budget", reason="Budget exceeded"
            ),
        )
    run = run_evaluation(create_run(submission=submission, rubric=pipeline, options=options))
    assert run.status == "failed"
    assert not hasattr(run, "grade")
    if reason == "refused":
        assert run.spend_records.filter(refusal_code="key_budget").count() == 2
        assert "Budget exceeded" in run.error


def test_recovery_uses_completed_stage_scores_once(submission, pipeline, monkeypatch):
    from django.db import OperationalError

    from gradellm.evaluation.orchestrator import Orchestrator

    calls = []
    judge = judge_registry.get("heuristic")
    original = judge.judge

    def record(request):
        calls.append((request.criterion_title, request.guidance))
        return original(request)

    monkeypatch.setattr(judge, "judge", record)
    run = create_run(
        submission=submission, rubric=pipeline, options={"workers": ["code.metrics"]}
    )
    commit = Orchestrator._commit_step

    def disconnect(self, step, *args, **kwargs):
        commit(self, step, *args, **kwargs)
        if step.worker == "judge.stage":
            raise OperationalError("lost connection")

    with monkeypatch.context() as patch:
        patch.setattr(Orchestrator, "_commit_step", disconnect)
        with pytest.raises(OperationalError):
            run_evaluation(run)
    run.refresh_from_db()
    run_evaluation(run)
    assert run.grade.max_points == 100
    assert len(calls) == 3
    assert "Readability" in calls[-1][1] and "Correctness" in calls[-1][1]


def test_bounded_plan_queries_and_dynamic_cache(
    tenant, submission, pipeline, django_assert_max_num_queries
):
    from gradellm.evaluation.models import StepCacheEntry
    from gradellm.evaluation.orchestrator import Orchestrator

    run = create_run(submission=submission, rubric=pipeline)
    orchestrator = Orchestrator(run)
    plan = orchestrator.plan()
    with django_assert_max_num_queries(6):
        steps = orchestrator._persist_plan(plan)
    assert len(steps) > 10
    run_evaluation(run)
    replay = run_evaluation(create_run(submission=submission, rubric=pipeline))
    dynamic = ["judge.stage", "rules.evaluate", "integrity.similarity"]
    assert not StepCacheEntry.objects.filter(tenant=tenant, worker__in=dynamic).exists()
    assert replay.steps.filter(cache_hit=True).exists()
    assert replay.steps.filter(worker="judge.stage", status="succeeded").count() == 2
    assert replay.grade.total_points == run.grade.total_points


def test_compare_versions_matches_latest_results_and_includes_failures(
    tenant, submission, pipeline, spec, django_assert_num_queries
):
    from datetime import timedelta

    from django.utils import timezone

    from gradellm.evaluation.models import EvaluationRun
    from gradellm.graders.comparison import compare_versions
    from gradellm.scoring.models import Grade
    from gradellm.submissions.models import Submission

    api = client(tenant)
    version = api.post(f"{BASE}{pipeline.pk}/versions/", spec, format="json").data
    candidate = Rubric.objects.get(pk=version["id"])
    path = f"{BASE}{candidate.pk}/comparison/"
    assert api.get(path).data["matched"] == 0
    assert api.get(path + "?baseline=2").status_code == 400
    assert api.get(path + "?baseline=no").status_code == 400
    assert api.get(f"{BASE}{pipeline.pk}/comparison/").status_code == 400
    assert client(tenant, "rubric.read", "run.read").get(path).status_code == 403
    assert client(tenant, "rubric.read", "analytics.read").get(path).status_code == 403
    assert (
        client(Tenant.objects.create(slug="elsewhere", name="Elsewhere")).get(path).status_code
        == 404
    )

    def add(sub, rubric, score, status="completed"):
        now = timezone.now()
        run = EvaluationRun.objects.create(
            tenant=tenant,
            submission=sub,
            rubric=rubric,
            status=status,
            started_at=now - timedelta(seconds=2),
            finished_at=now,
            total_cost_usd=Decimal("0.05"),
            total_tokens=4,
        )
        if score is not None:
            Grade.objects.create(run=run, tenant=tenant, percentage=score, passed=score >= 60)
        return str(run.id)

    add(submission, pipeline, 60)
    latest = add(submission, pipeline, 55)
    add(submission, candidate, 70, "needs_review")
    add(submission, candidate, None, "running")
    other = Submission.objects.create(tenant=tenant, assignment=submission.assignment)
    add(other, pipeline, 80)
    add(other, candidate, 85)
    add(other, candidate, None, "failed")
    unrelated = Submission.objects.create(tenant=tenant, assignment=submission.assignment)
    add(unrelated, candidate, 100)
    with django_assert_num_queries(2):
        compare_versions(candidate=candidate, baseline=pipeline)
    report = api.get(path + "?baseline=1").json()
    assert report["matched"] == 2 and report["graded"] == 1
    assert report["mean_delta_pp"] == 15 and report["pass_changes"] == 1
    assert report["candidate"]["failures"] == 1 and report["candidate"]["reviews"] == 1
    assert report["candidate"]["tokens"] == 8
    assert report["candidate"]["p95_ms"] == 2000
    assert report["candidate"]["cost_usd"] == 0.1
    assert report["pairs"][0]["delta_pp"] is None
    assert report["pairs"][1]["baseline"]["run_id"] == latest


def test_versioned_grading_policy(tenant, spec):
    api = client(tenant)
    spec.update(pass_threshold=0.8, review_confidence_threshold=0.75, judge_mode="strict")
    saved = api.post(BASE, spec, format="json")
    assert saved.status_code == 201
    parent = Rubric.objects.get(pk=saved.data["id"])
    assert parent.pass_threshold == 0.8 and parent.review_confidence_threshold == 0.75
    assert parent.judge_mode == "strict"
    revision = api.post(
        f"{BASE}{parent.pk}/versions/",
        {"title": "New pass mark", "pass_threshold": 0.7, "stages": spec["stages"]},
        format="json",
    )
    assert revision.data["judge_mode"] == "strict"
    assert revision.data["pass_threshold"] == 0.7
    spec["pass_threshold"] = 1.1
    assert api.post(BASE, spec, format="json").status_code == 400


def test_real_run_applies_assignment_options_and_pins_them(
    tenant, submission, pipeline, monkeypatch
):
    from gradellm.configuration import services
    from gradellm.evaluation.orchestrator import Orchestrator

    services.save_configuration(
        tenant,
        {
            "judges": {"parallelism": 1, "share_previous_scores": False},
            "grading": {
                "seed": 3,
                "run_budget_usd": 1.5,
                "enable_step_cache": False,
                "excluded_workers": ["integrity.similarity"],
            },
        },
        reason="exam settings",
    )
    services.set_assignment_override(
        submission.assignment,
        {"grading": {"seed": 9}, "sandbox": {"memory_mb": 128}},
        reason="smaller workloads",
    )
    run = create_run(
        submission=submission,
        rubric=pipeline,
        options={
            "budget_usd": 100,
            "no_cache": False,
            "exclude_workers": [],
            "sandbox": {"provider": "local"},
            "worker_config": {
                "judge.stage": {"parallelism": 40, "share_previous_scores": True}
            },
        },
    )
    assert run.options["budget_usd"] == 1.5 and run.options["no_cache"]
    assert run.options["sandbox"] == {"memory_mb": 128}
    assert "integrity.similarity" not in {
        step.worker_name for step in Orchestrator(run).plan().steps
    }
    services.clear_assignment_override(submission.assignment)
    assert create_run(submission=submission, rubric=pipeline).options["seed"] == 3
    requests = []
    judge = judge_registry.get("heuristic")
    original = judge.judge

    def record(request):
        requests.append((request.seed, request.guidance))
        return original(request)

    monkeypatch.setattr(judge, "judge", record)
    run_evaluation(run)
    assert requests == [(9, "")] * 3
    assert run.steps.filter(worker="judge.stage").first().config["parallelism"] == 1


def test_field_catalogue_and_organization_presentation(tenant, assignment):
    from gradellm.configuration import services

    api = client(tenant)
    services.save_configuration(
        tenant,
        {"console": {"workspace_title": "Design lab", "accent": "teal", "runs_per_page": 10}},
        reason="team preferences",
    )
    me = api.get("/api/v1/me/").data
    assert me["console"]["workspace_title"] == "Design lab"
    assert "sandbox" not in me["console"]
    endpoint = "/api/v1/configuration/config/"
    fields = api.get(endpoint).data["fields"]
    assert fields["quotas.daily_budget_usd"]["type"] == "number"
    assert "teal" in fields["console.accent"]["enum"]
    assert fields["judges.parallelism"]["maximum"] == 4
    assert api.get(endpoint + "?assignment=other-org").status_code == 404
    data = api.put(
        endpoint + f"assignments/{assignment.slug}/",
        {"config": {"grading": {"seed": 7}}, "reason": "assignment variation"},
        format="json",
    )
    assert data.status_code == 200
    scoped = api.get(endpoint + f"?assignment={assignment.slug}").data
    assert scoped["assignment_overrides"] == {"grading": {"seed": 7}}
    assert scoped["inherited"]["grading"]["seed"] == 0


def test_inspector_returns_current_results_to_run_readers_only(tenant, submission, pipeline):
    from gradellm.evidence.models import Evidence

    run = create_run(submission=submission, rubric=pipeline)
    base = f"/api/v1/runs/{run.id}/"
    api = client(tenant, "run.read")
    endpoint = base + "evidence/?group=tests"
    assert client(tenant, "run.read_own").get(endpoint).status_code == 403
    assert (
        client(Tenant.objects.create(slug="outside", name="Other")).get(endpoint).status_code
        == 404
    )
    assert api.get(base + "evidence/?group=invalid").status_code == 400

    def record(key, **kwargs):
        return Evidence.objects.create(
            tenant=tenant,
            run=run,
            producer="tests.defined",
            key=key,
            modality="execution",
            kind=kwargs.pop("kind", "violation"),
            **kwargs,
        )

    record(
        "tests.defined.case.suite.private",
        summary="expected secret answer",
        value={"passed": False},
    )
    result = record(
        "tests.defined.case.suite.visible", value={"passed": True, "stdout": "done"}
    )
    record("tests.defined.case.suite.obsolete", superseded_by=result)
    record("judge.readability", kind="judgment", value={"judge": "reviewer", "score": 14})
    response = api.get(endpoint)
    assert response.status_code == 200
    assert response.data["count"] == 2
    hidden, visible = sorted(response.data["results"], key=lambda row: row["key"])
    assert hidden["value"]["hidden"] and hidden["summary"] == "Hidden test failed."
    assert visible["value"]["stdout"] == "done"
    assert "secret answer" not in str(api.get(base + "timeline/").data)
    assert (
        api.get(base + "evidence/?group=judgments").data["results"][0]["value"]["score"] == 14
    )


def test_desktop_rbac_isolation_and_input(tenant, pipeline, submission, settings, monkeypatch):
    from django.core.cache import cache

    from gradellm.evaluation.tasks import desktop_session

    run = create_run(submission=submission, rubric=pipeline)
    path = f"/api/v1/runs/{run.pk}/desktop/"
    owner = client(tenant)
    assert owner.get(path).data["state"] == "disabled"
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.GRADELLM = {**settings.GRADELLM, "VISUAL_SANDBOX": True}
    for permission in ("run.execute", "run.read", "run.read_own"):
        assert client(tenant, permission).get(path).status_code == 403
    assert (
        client(Tenant.objects.create(slug="separate", name="Separate")).get(path).status_code
        == 404
    )
    calls = []
    monkeypatch.setattr(desktop_session, "apply_async", lambda **kwargs: calls.append(kwargs))
    submission.assets.create(tenant=tenant, path="screen.html")
    cmd = {"action": "start", "path": "screen.html", "mode": "browser"}
    for invalid in ("../screen.html", "https://example.org", "/etc/hosts", "missing.html"):
        assert owner.post(path, {**cmd, "path": invalid}, format="json").status_code == 400
    assert not calls
    resp = owner.post(path, cmd, format="json")
    assert resp.status_code == 202
    assert calls[0]["queue"] == "desktop"
    key = resp.data["session"]
    cache.set(key, {"state": "ready", "jpeg": "sensitive"})
    other = client(tenant)
    assert other.get(path).data == {"state": "busy"}
    assert (
        other.post(
            path, {"action": "stop"}, format="json", HTTP_X_DESKTOP_SESSION=key
        ).status_code
        == 409
    )
    assert owner.get(path).data["jpeg"] == "sensitive"
    assert owner.get(path)["Cache-Control"] == "no-store"
    click = {"action": "click", "x": 64, "y": 12}
    assert owner.post(path, click, format="json").status_code == 409
    for command in (
        {"action": "key", "key": "arbitrary"},
        {**click, "y": 768},
        {**click, "cmd": "invalid"},
    ):
        assert (
            owner.post(path, command, format="json", HTTP_X_DESKTOP_SESSION=key).status_code
            == 400
        )
    assert owner.post(path, click, format="json", HTTP_X_DESKTOP_SESSION=key).status_code == 202
    assert cache.get(key + ":input") == click
    assert (
        owner.post(
            path, {"action": "stop"}, format="json", HTTP_X_DESKTOP_SESSION=key
        ).status_code
        == 202
    )
    assert cache.get(key + ":stop")
