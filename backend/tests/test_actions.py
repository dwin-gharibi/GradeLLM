from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from gradellm import actions
from gradellm.core.enums import EvidenceKind, Modality, RunStatus, StepStatus
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.judges.base import BaseJudge, judge_registry
from gradellm.scoring.models import CriterionScore, Grade, ScoreOverride
from gradellm.tenancy.models import AuditLog, Membership, Role, Tenant

pytestmark = pytest.mark.django_db


@pytest.fixture
def user(db):
    return get_user_model().objects.create_user(username="marker", password="test-password")


@pytest.fixture
def client(user, tenant):
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    api = APIClient()
    api.force_authenticate(user=user)
    return api


@pytest.fixture
def headers(tenant):
    return {"HTTP_X_TENANT": tenant.slug}


@pytest.fixture
def graded_run(submission, rubric):
    return run_evaluation(create_run(submission=submission, rubric=rubric))


@pytest.fixture
def stranger(db, user):
    other = Tenant.objects.create(slug="other-uni", name="Other University")
    Membership.objects.create(tenant=other, user=user, role=Role.INSTRUCTOR)
    return other


def _deterministic(run) -> list[Evidence]:
    return list(
        Evidence.objects.filter(
            run=run, modality__in=(Modality.STATIC, Modality.RULE, Modality.EXECUTION)
        )
    )


def test_requeue_starts_a_new_run_that_replays_from_cache(client, graded_run, tenant, headers):
    response = client.post(
        f"/api/v1/runs/{graded_run.id}/requeue/",
        {"bust_cache": False, "reason": "checking reproducibility"},
        format="json",
        **headers,
    )
    assert response.status_code == 202, response.content

    payload = response.json()
    fresh_id = payload["run"]["id"]
    assert fresh_id != str(graded_run.id)
    assert payload["requeued_from"] == str(graded_run.id)

    fresh = EvaluationRun.objects.get(id=fresh_id)
    assert fresh.submission_id == graded_run.submission_id
    assert fresh.rubric_id == graded_run.rubric_id
    assert fresh.replay_of_id == graded_run.id
    assert fresh.status in (RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW)

    assert fresh.steps.filter(status=StepStatus.CACHED).count() > 0
    assert AuditLog.objects.filter(tenant=tenant, action="run.requeued").exists()


def test_requeue_with_bust_cache_really_re_executes_every_step(client, graded_run, headers):
    replayed = client.post(
        f"/api/v1/runs/{graded_run.id}/requeue/",
        {"bust_cache": False, "reason": "baseline for the comparison"},
        format="json",
        **headers,
    ).json()["run"]["id"]
    cached_when_allowed = EvaluationRun.objects.get(id=replayed).steps.filter(
        status=StepStatus.CACHED
    )
    assert cached_when_allowed.exists(), "the baseline must genuinely hit the cache"

    busted_id = client.post(
        f"/api/v1/runs/{graded_run.id}/requeue/",
        {"bust_cache": True, "reason": "the linter was upgraded underneath us"},
        format="json",
        **headers,
    ).json()["run"]["id"]

    busted = EvaluationRun.objects.get(id=busted_id)
    steps = list(busted.steps.all())
    assert steps
    assert not [s for s in steps if s.cache_hit], "bust_cache must not replay anything"
    assert not [s for s in steps if s.status == StepStatus.CACHED]

    assert busted.options["cache_salt"]
    assert set(busted.steps.values_list("cache_key", flat=True)).isdisjoint(
        set(graded_run.steps.values_list("cache_key", flat=True))
    )


def test_requeue_is_refused_while_a_run_is_in_flight(client, graded_run, submission, headers):
    pending = create_run(submission=submission, rubric=graded_run.rubric)
    assert pending.status == RunStatus.PENDING

    response = client.post(
        f"/api/v1/runs/{graded_run.id}/requeue/",
        {"reason": "impatient"},
        format="json",
        **headers,
    )
    assert response.status_code == 409
    assert str(pending.id) in response.json()["detail"]


def test_rejudge_reuses_deterministic_evidence_and_supersedes_the_old_verdicts(
    client, graded_run, tenant, headers
):
    before_steps = {
        step.id: step.status for step in graded_run.steps.exclude(worker="judge.panel")
    }
    before_deterministic = {item.id for item in _deterministic(graded_run)}
    old_judgments = set(
        Evidence.objects.filter(
            run=graded_run, kind=EvidenceKind.JUDGMENT, superseded_by__isnull=True
        ).values_list("id", flat=True)
    )
    assert old_judgments, "the fixture run must have produced judgments to supersede"
    old_panel_evidence = set(
        Evidence.objects.filter(
            run=graded_run,
            modality=Modality.JUDGE,
            producer="judge.panel",
            superseded_by__isnull=True,
        ).values_list("id", flat=True)
    )

    response = client.post(
        f"/api/v1/runs/{graded_run.id}/rejudge/",
        {
            "judges": ["heuristic"],
            "criteria": None,
            "stance": "strict",
            "reason": "the panel misread the README",
        },
        format="json",
        **headers,
    )
    assert response.status_code == 200, response.content
    payload = response.json()
    assert payload["judges"] == ["heuristic"]
    assert payload["superseded_evidence"] == len(old_panel_evidence)

    graded_run.refresh_from_db()

    after_steps = {
        step.id: step.status for step in graded_run.steps.exclude(worker="judge.panel")
    }
    assert after_steps == before_steps, "a rejudge must not touch the execution workers"
    assert graded_run.steps.filter(worker="judge.panel").count() > len(payload["criteria"])

    after_deterministic = _deterministic(graded_run)
    assert {item.id for item in after_deterministic} == before_deterministic
    assert all(item.superseded_by_id is None for item in after_deterministic)

    superseded = Evidence.objects.filter(id__in=old_panel_evidence)
    assert superseded.count() == len(old_panel_evidence)
    assert all(item.superseded_by_id is not None for item in superseded)
    assert old_judgments <= old_panel_evidence

    assert AuditLog.objects.filter(tenant=tenant, action="run.rejudged").exists()
    assert Evidence.objects.filter(
        run=graded_run, key="review.rejudge", modality=Modality.HUMAN
    ).exists()


def test_each_rejudge_uses_a_fresh_model_cache_salt(submission, user, mocker):
    from gradellm.core.exceptions import JudgeError
    from gradellm.llmcache.base import cache_key

    run = run_evaluation(
        create_run(
            submission=submission,
            options={"workers": ["code.metrics"], "cache_salt": "initial-run"},
        )
    )
    judge = judge_registry.get("or-nemotron-free")
    mocker.patch.object(judge, "is_available", return_value=True)
    call = mocker.patch.object(judge, "judge", side_effect=JudgeError("Provider unavailable"))
    for _ in range(2):
        actions.rejudge(run=run, actor=user, judges=[judge.name], criteria=["quality"])

    first, second = [item.args[0] for item in call.call_args_list]
    assert first.cache_salt and second.cache_salt
    assert len({first.cache_salt, second.cache_salt, "initial-run"}) == 3
    assert cache_key(judge.model_call(first)) != cache_key(judge.model_call(second))
    assert run.options["cache_salt"] == "initial-run"


def test_rejudge_moves_the_grade_when_the_stance_changes(graded_run, user):
    before = Grade.objects.get(run=graded_run).total_points

    outcome = actions.rejudge(
        run=graded_run,
        actor=user,
        judges=["heuristic"],
        criteria=["quality"],
        stance="strict",
        reason="second opinion on code quality",
    )

    after = Grade.objects.get(run=graded_run).total_points
    assert outcome.points_before == pytest.approx(before)
    assert outcome.points_after == pytest.approx(after)
    score = CriterionScore.objects.get(run=graded_run, criterion__key="quality")
    judge_block = [
        block for block in score.breakdown["modalities"] if block["modality"] == Modality.JUDGE
    ]
    assert judge_block and judge_block[0]["evidence_count"] > 0


def test_rejudge_names_the_judge_it_cannot_run(client, graded_run, headers):
    response = client.post(
        f"/api/v1/runs/{graded_run.id}/rejudge/",
        {"judges": ["heuristic", "nonexistent-judge"], "reason": "trying a new model"},
        format="json",
        **headers,
    )
    assert response.status_code == 400
    assert "nonexistent-judge" in response.json()["detail"]


def test_rejudge_refuses_a_registered_judge_that_cannot_run_here(client, graded_run, headers):
    class GroundedJudge(BaseJudge):
        name = "grounded"
        version = "1.0.0"
        model = "grounded-1"

        def is_available(self) -> bool:
            return False

    judge_registry.register("grounded", GroundedJudge(), version="1.0.0")
    try:
        response = client.post(
            f"/api/v1/runs/{graded_run.id}/rejudge/",
            {"judges": ["grounded"], "reason": "the panel we actually want"},
            format="json",
            **headers,
        )
    finally:
        judge_registry.unregister("grounded")

    assert response.status_code == 400
    detail = response.json()["detail"]
    assert "grounded" in detail and "credentials" in detail


def test_rejudge_is_refused_on_a_run_that_never_graded(client, submission, rubric, headers):
    pending = create_run(submission=submission, rubric=rubric)
    response = client.post(
        f"/api/v1/runs/{pending.id}/rejudge/",
        {"judges": ["heuristic"], "reason": "too early"},
        format="json",
        **headers,
    )
    assert response.status_code == 409


def test_cancel_stops_a_pending_run_before_it_executes(client, submission, rubric, headers):
    pending = create_run(submission=submission, rubric=rubric)

    response = client.post(
        f"/api/v1/runs/{pending.id}/cancel/",
        {"reason": "wrong rubric"},
        format="json",
        **headers,
    )
    assert response.status_code == 200, response.content
    payload = response.json()
    assert payload["stopped"] is True
    assert payload["run"]["status"] == RunStatus.CANCELLED

    pending.refresh_from_db()
    assert pending.status == RunStatus.CANCELLED
    assert pending.cancel_requested_at is not None
    assert pending.finished_at is not None

    from gradellm.evaluation.tasks import execute_run

    assert execute_run(str(pending.id))["skipped"] is True
    pending.refresh_from_db()
    assert pending.status == RunStatus.CANCELLED
    assert not Grade.objects.filter(run=pending).exists()


def test_cancel_is_refused_on_a_finished_run(client, graded_run, headers):
    response = client.post(
        f"/api/v1/runs/{graded_run.id}/cancel/",
        {"reason": "too late"},
        format="json",
        **headers,
    )
    assert response.status_code == 409
    assert graded_run.status in response.json()["detail"]


def test_the_orchestrator_honours_a_cancellation_between_steps(submission, rubric, user):
    run = create_run(submission=submission, rubric=rubric)
    EvaluationRun.objects.filter(pk=run.pk).update(status=RunStatus.RUNNING)
    run.refresh_from_db()

    outcome = actions.cancel(run=run, actor=user, reason="the sandbox is wedged")
    assert outcome.stopped is False
    assert "cannot be interrupted" in outcome.detail

    run.refresh_from_db()
    assert run.cancel_requested_at is not None

    run_evaluation(run)
    run.refresh_from_db()
    assert run.status == RunStatus.CANCELLED
    assert set(run.steps.values_list("status", flat=True)) == {StepStatus.SKIPPED}
    assert not Grade.objects.filter(run=run).exists()


def test_release_requires_a_reason(client, graded_run, headers):
    missing = client.post(
        f"/api/v1/runs/{graded_run.id}/release/", {}, format="json", **headers
    )
    assert missing.status_code == 400

    too_short = client.post(
        f"/api/v1/runs/{graded_run.id}/release/", {"reason": "ok"}, format="json", **headers
    )
    assert too_short.status_code == 400
    assert Grade.objects.get(run=graded_run).released_at is None


def test_release_records_who_and_why_and_stamps_the_grade(
    client, graded_run, tenant, headers, mocker, django_capture_on_commit_callbacks
):
    notify = mocker.patch("gradellm.integrations.registry.notify_connectors")
    url = f"/api/v1/runs/{graded_run.id}/release/"
    body = {"reason": "reviewed the failing test and agree with the deduction"}
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post(url, body, format="json", **headers)
        assert client.post(url, body, format="json", **headers).status_code == 409
        notify.assert_not_called()
    notify.assert_called_once()
    assert notify.call_args.kwargs["event"] == "grade.released"
    assert response.status_code == 200, response.content
    assert response.json()["run"]["id"] == str(graded_run.id)

    grade = Grade.objects.get(run=graded_run)
    assert grade.released_at is not None

    note = Evidence.objects.get(run=graded_run, key="review.released")
    assert note.modality == Modality.HUMAN
    assert note.kind == EvidenceKind.ANNOTATION
    assert note.value["actor"] == "marker"
    assert "failing test" in note.value["reason"]
    assert note.weight == 0.0

    entry = AuditLog.objects.get(tenant=tenant, action="grade.released")
    assert entry.payload["released_by"] == "marker"


def test_hold_reverses_a_release(client, graded_run, headers):
    client.post(
        f"/api/v1/runs/{graded_run.id}/release/",
        {"reason": "released a little too eagerly"},
        format="json",
        **headers,
    )
    response = client.post(
        f"/api/v1/runs/{graded_run.id}/hold/",
        {"reason": "the learner appealed the correctness score"},
        format="json",
        **headers,
    )
    assert response.status_code == 200, response.content

    grade = Grade.objects.get(run=graded_run)
    assert grade.released_at is None
    assert grade.needs_human_review is True
    assert any("appealed" in reason for reason in grade.review_reasons)

    graded_run.refresh_from_db()
    assert graded_run.status == RunStatus.NEEDS_REVIEW
    assert Evidence.objects.filter(run=graded_run, key="review.held").exists()

    queue = client.get("/api/v1/review-queue/", **headers).json()
    assert str(graded_run.id) in {row["run_id"] for row in queue}


def test_holding_a_grade_that_was_never_released_is_refused(client, graded_run, headers):
    response = client.post(
        f"/api/v1/runs/{graded_run.id}/hold/",
        {"reason": "nothing to hold here"},
        format="json",
        **headers,
    )
    assert response.status_code == 409


def test_override_moves_the_total_and_keeps_the_original_recoverable(
    client, graded_run, headers
):
    before_total = Grade.objects.get(run=graded_run).total_points
    score = CriterionScore.objects.get(run=graded_run, criterion__key="quality")
    machine_points = score.points
    new_points = score.max_points if machine_points < score.max_points else 0.0

    response = client.post(
        f"/api/v1/runs/{graded_run.id}/override/",
        {
            "criterion": "quality",
            "points": new_points,
            "reason": "the structure is idiomatic; the linter is wrong here",
        },
        format="json",
        **headers,
    )
    assert response.status_code == 200, response.content

    grade = Grade.objects.get(run=graded_run)
    assert grade.total_points != pytest.approx(before_total)
    assert grade.total_points == pytest.approx(
        sum(item.points for item in CriterionScore.objects.filter(run=graded_run)), abs=0.02
    )

    record = ScoreOverride.objects.get(run=graded_run, criterion__key="quality")
    assert record.original_points == pytest.approx(machine_points)
    assert record.new_points == pytest.approx(new_points)

    adjustment = [a for a in grade.adjustments if a["type"] == "human_override"]
    assert adjustment and adjustment[0]["from"] == pytest.approx(machine_points)
    assert adjustment[0]["actor"] == "marker"

    note = Evidence.objects.get(run=graded_run, key="review.override")
    assert note.modality == Modality.HUMAN
    assert "linter is wrong" in note.value["reason"]
    assert note.criterion.key == "quality"


def test_override_without_a_reason_is_rejected(client, graded_run, headers):
    before = Grade.objects.get(run=graded_run).total_points

    missing = client.post(
        f"/api/v1/runs/{graded_run.id}/override/",
        {"criterion": "quality", "points": 10},
        format="json",
        **headers,
    )
    assert missing.status_code == 400

    too_short = client.post(
        f"/api/v1/runs/{graded_run.id}/override/",
        {"criterion": "quality", "points": 10, "reason": "nope"},
        format="json",
        **headers,
    )
    assert too_short.status_code == 400
    assert Grade.objects.get(run=graded_run).total_points == pytest.approx(before)
    assert not ScoreOverride.objects.filter(run=graded_run).exists()


def test_override_outside_the_criterion_range_is_rejected(client, graded_run, headers):
    response = client.post(
        f"/api/v1/runs/{graded_run.id}/override/",
        {"criterion": "quality", "points": 999, "reason": "generous to a fault"},
        format="json",
        **headers,
    )
    assert response.status_code == 400
    assert "out of range" in response.json()["detail"]


def test_estimate_admits_low_confidence_with_no_history(client, graded_run, headers):
    from gradellm.evaluation.models import EvaluationStep

    EvaluationStep.objects.filter(tenant=graded_run.tenant, worker="judge.panel").delete()

    response = client.get(
        f"/api/v1/runs/{graded_run.id}/estimate/?action=rejudge&judges=heuristic",
        **headers,
    )
    assert response.status_code == 200, response.content
    payload = response.json()
    assert payload["based_on"] == 0
    assert payload["confidence"] == "low"
    assert payload["cost_usd"] == 0.0
    assert "nothing to price" in payload["basis"]


def test_estimate_uses_the_tenants_own_judge_history(graded_run, user):
    from decimal import Decimal

    from gradellm.evaluation.models import EvaluationStep

    EvaluationStep.objects.filter(tenant=graded_run.tenant, worker="judge.panel").delete()
    for index in range(6):
        EvaluationStep.objects.create(
            tenant=graded_run.tenant,
            run=graded_run,
            worker="judge.panel",
            worker_version="0.2.0",
            label=f"history-{index}",
            status=StepStatus.SUCCEEDED,
            cost_usd=Decimal("0.04"),
            duration_ms=10_000,
            output={"judges": 2},
        )

    result = actions.estimate(
        run=graded_run, action="rejudge", judges=["a", "b", "c"], criteria=["quality"]
    )
    assert result.based_on == 6
    assert result.confidence == "high"
    assert result.cost_usd == pytest.approx(0.02 * 3 * 1)
    assert result.duration_s == pytest.approx(10.0)


def test_estimate_is_certain_that_a_release_costs_nothing(client, graded_run, headers):
    payload = client.get(
        f"/api/v1/runs/{graded_run.id}/estimate/?action=release", **headers
    ).json()
    assert payload["cost_usd"] == 0.0
    assert payload["confidence"] == "high"


def test_estimate_refuses_an_action_it_cannot_price(client, graded_run, headers):
    response = client.get(f"/api/v1/runs/{graded_run.id}/estimate/?action=teleport", **headers)
    assert response.status_code == 400


def _three_runs(submission, rubric) -> list[EvaluationRun]:
    return [run_evaluation(create_run(submission=submission, rubric=rubric)) for _ in range(3)]


def test_bulk_release_reports_each_run_separately(client, submission, rubric, headers):
    runs = _three_runs(submission, rubric)
    Grade.objects.filter(run=runs[1]).delete()

    response = client.post(
        "/api/v1/runs/bulk/",
        {
            "action": "release",
            "run_ids": [str(run.id) for run in runs],
            "params": {"reason": "moderation meeting signed these off"},
        },
        format="json",
        **headers,
    )
    assert response.status_code == 200, response.content

    payload = response.json()
    assert payload["applied"] == 2
    results = {row["run_id"]: row for row in payload["results"]}
    assert results[str(runs[0].id)]["ok"] is True
    assert results[str(runs[2].id)]["ok"] is True
    assert results[str(runs[1].id)]["ok"] is False
    assert results[str(runs[1].id)]["status"] == "refused"
    assert "no grade" in results[str(runs[1].id)]["detail"]

    assert Grade.objects.get(run=runs[0]).released_at is not None
    assert Grade.objects.get(run=runs[2]).released_at is not None
    assert Evidence.objects.filter(run=runs[0], key="review.released").exists()
    assert not Evidence.objects.filter(run=runs[1], key="review.released").exists()


def test_bulk_reports_runs_it_cannot_see_without_confirming_they_exist(
    client, submission, rubric, stranger, headers
):
    mine = run_evaluation(create_run(submission=submission, rubric=rubric))
    theirs = create_run(submission=submission, rubric=rubric)
    EvaluationRun.objects.filter(pk=theirs.pk).update(tenant=stranger)

    response = client.post(
        "/api/v1/runs/bulk/",
        {
            "action": "release",
            "run_ids": [str(mine.id), str(theirs.id)],
            "params": {"reason": "clearing the moderation backlog"},
        },
        format="json",
        **headers,
    )
    assert response.status_code == 200
    results = {row["run_id"]: row for row in response.json()["results"]}
    assert results[str(mine.id)]["ok"] is True
    assert results[str(theirs.id)]["status"] == "not_found"


def test_bulk_refuses_an_oversized_batch(client, graded_run, headers):
    import uuid

    response = client.post(
        "/api/v1/runs/bulk/",
        {
            "action": "cancel",
            "run_ids": [str(uuid.uuid4()) for _ in range(actions.MAX_BATCH_SIZE + 1)],
            "params": {},
        },
        format="json",
        **headers,
    )
    assert response.status_code == 400
    assert str(actions.MAX_BATCH_SIZE) in response.json()["detail"]


def test_bulk_validates_params_before_touching_any_run(client, submission, rubric, headers):
    runs = _three_runs(submission, rubric)
    response = client.post(
        "/api/v1/runs/bulk/",
        {"action": "release", "run_ids": [str(run.id) for run in runs], "params": {}},
        format="json",
        **headers,
    )
    assert response.status_code == 400
    assert not Grade.objects.filter(run__in=runs, released_at__isnull=False).exists()


def test_bulk_enforces_the_tenants_run_rate_limit(client, graded_run, tenant, headers):
    tenant.settings = {**(tenant.settings or {}), "limits": {"runs_per_minute": 1}}
    tenant.save(update_fields=["settings", "updated_at"])

    response = client.post(
        "/api/v1/runs/bulk/",
        {
            "action": "requeue",
            "run_ids": [str(graded_run.id)] * 1,
            "params": {"reason": "re-run the cohort"},
        },
        format="json",
        **headers,
    )
    assert response.status_code == 429


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", "requeue", {"reason": "not yours to requeue"}),
        ("post", "rejudge", {"judges": ["heuristic"], "reason": "not yours to judge"}),
        ("post", "cancel", {"reason": "not yours to cancel"}),
        ("post", "release", {"reason": "not yours to release"}),
        ("post", "hold", {"reason": "not yours to hold"}),
        ("post", "override", {"criterion": "quality", "points": 1, "reason": "not yours"}),
        ("get", "estimate", None),
    ],
)
def test_every_action_hides_another_tenants_run(
    client, graded_run, stranger, method, path, body
):
    url = f"/api/v1/runs/{graded_run.id}/{path}/"
    headers = {"HTTP_X_TENANT": stranger.slug}
    if method == "post":
        response = client.post(url, body, format="json", **headers)
    else:
        response = client.get(f"{url}?action=requeue", **headers)
    assert response.status_code == 404


def test_bulk_hides_a_batch_of_another_tenants_runs(client, graded_run, stranger):
    response = client.post(
        "/api/v1/runs/bulk/",
        {
            "action": "release",
            "run_ids": [str(graded_run.id)],
            "params": {"reason": "reaching across the tenant boundary"},
        },
        format="json",
        HTTP_X_TENANT=stranger.slug,
    )
    assert response.status_code == 404
