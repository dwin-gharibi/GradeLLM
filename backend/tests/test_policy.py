from __future__ import annotations

from datetime import timedelta

import pytest
from django.core.cache import cache
from django.test import override_settings
from django.urls import include, path
from django.utils import timezone
from rest_framework.test import APIClient

from gradellm.configuration import authoring, policy, services
from gradellm.configuration.standalone import ensure_schema
from gradellm.core.enums import EvidenceKind, Modality, Severity
from gradellm.evaluation.models import EvaluationRun
from gradellm.evidence.models import Evidence
from gradellm.feedback.models import FeedbackReport
from gradellm.scoring.models import CriterionScore, Grade
from gradellm.tenancy.models import AuditLog, Membership, Role

pytestmark = pytest.mark.django_db

urlpatterns = [path("governance/", include("gradellm.configuration.urls"))]

API = "/governance"


@pytest.fixture(scope="session", autouse=True)
def configuration_schema(django_db_setup, django_db_blocker):
    with django_db_blocker.unblock():
        ensure_schema()


@pytest.fixture(autouse=True)
def clean_cache():
    cache.clear()
    yield
    cache.clear()


@pytest.fixture
def graded_run(tenant, submission, rubric):
    run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
    Grade.objects.create(
        tenant=tenant,
        run=run,
        total_points=80.0,
        max_points=100.0,
        percentage=80.0,
        letter="B",
        confidence=0.9,
        needs_human_review=False,
    )
    return run


@pytest.fixture
def run_with_report(graded_run):
    from gradellm.core.enums import RunStatus
    from gradellm.feedback.generator import generate_feedback
    from gradellm.scoring.aggregator import aggregate_stored_scores

    run = graded_run
    run.status = RunStatus.COMPLETED
    run.save(update_fields=["status"])
    for criterion in run.rubric.criteria.all():
        run.criterion_scores.create(
            tenant=run.tenant,
            criterion=criterion,
            ratio=0.8,
            points=0.8 * criterion.weight,
            max_points=criterion.weight,
            confidence=0.9,
            interval=5 if criterion.key == "quality" else 0,
        )
    result = aggregate_stored_scores(run, run.grade)
    generate_feedback(run, result)
    return run


def _release_policy(**overrides) -> dict:
    return {"policy": {"auto_release": True, "respect_review_flag": True, **overrides}}


def test_a_grade_is_held_until_the_tenant_says_otherwise(tenant, graded_run):
    decision = policy.apply_release(graded_run)

    assert decision.release is False
    assert "this tenant releases grades manually" in decision.hold_reasons
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.released_at is None
    assert AuditLog.objects.filter(tenant=tenant, action="policy.release_held").exists()

    services.save_configuration(tenant, _release_policy(), reason="pilot is over")
    assert policy.apply_release(graded_run).release is True
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.released_at is not None


def test_a_confidence_floor_holds_a_weak_grade(tenant, graded_run):
    services.save_configuration(
        tenant, _release_policy(min_release_confidence=0.95), reason="be careful"
    )

    decision = policy.apply_release(graded_run)
    assert decision.release is False
    assert "confidence 0.90 is below this tenant's floor of 0.95" in decision.hold_reasons[0]
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.released_at is None


def test_a_review_flag_is_respected_unless_the_tenant_says_not_to(tenant, graded_run):
    graded_run.grade.needs_human_review = True
    graded_run.grade.review_reasons = ["no execution evidence was produced"]
    graded_run.grade.save(update_fields=["needs_human_review", "review_reasons"])

    services.save_configuration(tenant, _release_policy(), reason="pilot")
    decision = policy.release_decision(graded_run)
    assert decision.release is False
    assert "no execution evidence" in decision.hold_reasons[0]

    services.save_configuration(
        tenant,
        _release_policy(respect_review_flag=False, min_release_confidence=0.5),
        reason="we accept the risk",
    )
    assert policy.release_decision(graded_run).release is True


def test_judges_that_disagree_hold_the_grade(tenant, graded_run, rubric):
    criterion = rubric.criteria.first()
    CriterionScore.objects.create(
        tenant=tenant,
        run=graded_run,
        criterion=criterion,
        ratio=0.7,
        points=28,
        max_points=40,
        confidence=0.8,
        disagreement=0.4,
    )
    services.save_configuration(
        tenant, _release_policy(max_release_disagreement=0.25), reason="panel discipline"
    )

    decision = policy.release_decision(graded_run)
    assert decision.release is False
    assert "judges disagreed by 0.40" in decision.hold_reasons[0]


def test_an_embargo_holds_the_grade_for_the_configured_window(tenant, graded_run):
    services.save_configuration(
        tenant, _release_policy(release_delay_minutes=30), reason="let instructors intervene"
    )

    held = policy.release_decision(graded_run)
    assert held.release is False
    assert "held until" in held.hold_reasons[0]
    assert held.release_at is not None

    later = policy.apply_release(graded_run, now=timezone.now() + timedelta(minutes=31))
    assert later.release is True


def test_background_release_rechecks_an_assignment_embargo(
    tenant, graded_run, settings, mocker
):
    from gradellm.evaluation.tasks import maybe_release_grade

    settings.CELERY_TASK_ALWAYS_EAGER = False
    services.set_assignment_override(
        graded_run.submission.assignment, _release_policy(release_delay_minutes=1)
    )
    schedule = mocker.patch.object(maybe_release_grade, "apply_async")
    held = maybe_release_grade.run(str(graded_run.pk))
    assert held["released"] is False and "held until" in held["reason"]
    assert schedule.call_args.kwargs["eta"] == graded_run.grade.created_at + timedelta(
        minutes=1
    )
    Grade.objects.filter(run=graded_run).update(
        created_at=timezone.now() - timedelta(minutes=2)
    )
    assert maybe_release_grade.run(str(graded_run.pk))["released"] is True
    assert maybe_release_grade.run(str(graded_run.pk))["released"] is True
    assert AuditLog.objects.filter(tenant=tenant, action="grade.released").count() == 1


@pytest.mark.parametrize("action", ["hold", "override"])
def test_delayed_release_respects_instructor_withdrawal(
    run_with_report, settings, mocker, action
):
    from gradellm import actions
    from gradellm.evaluation.tasks import maybe_release_grade

    run = run_with_report
    settings.CELERY_TASK_ALWAYS_EAGER = False
    services.save_configuration(
        run.tenant, _release_policy(release_delay_minutes=1, respect_review_flag=False)
    )
    schedule = mocker.patch.object(maybe_release_grade, "apply_async")
    assert not maybe_release_grade.run(str(run.pk))["released"]
    schedule.assert_called_once()
    actions.release(run=run, actor=None, reason="Reviewed before the deadline.")
    if action == "hold":
        actions.hold(run=run, actor=None, reason="Appeal in progress.")
    else:
        actions.override(
            run=run, actor=None, criterion_key="quality", points=20, reason="Revised review."
        )

    Grade.objects.filter(run=run).update(created_at=timezone.now() - timedelta(minutes=2))
    assert not maybe_release_grade.run(str(run.pk))["released"]
    run.refresh_from_db()
    assert run.grade.released_at is None and run.report.released_at is None
    assert actions.release(run=run, actor=None, reason="Appeal resolved.").is_released


def _make_late(submission, *, hours: float) -> None:
    now = timezone.now()
    submission.assignment.due_at = now - timedelta(hours=hours)
    submission.assignment.save(update_fields=["due_at"])
    submission.submitted_at = now
    submission.save(update_fields=["submitted_at"])


def test_release_time_penalty_updates_the_report_and_interval_once(run_with_report):
    run = run_with_report
    assert run.report.body["grade"]["points"] == 80
    _make_late(run.submission, hours=30)
    services.save_configuration(
        run.tenant, _release_policy(late={"penalty_per_day": 0.1, "max_penalty_ratio": 0.5})
    )
    assert policy.apply_release(run).release
    assert policy.apply_release(run).adjustments == []
    run.refresh_from_db()
    grade, report = run.grade, run.report
    assert grade.total_points == 60
    assert report.body["grade"]["points"] == grade.total_points
    assert report.body["grade"]["percentage"] == grade.percentage
    assert report.body["grade"]["letter"] == grade.letter
    assert report.body["grade"]["passed"] == grade.passed
    assert report.body["grade"]["interval"] == [grade.interval_low, grade.interval_high]
    assert (grade.interval_low, grade.interval_high) == (55, 65)
    assert report.body["adjustments"] == grade.adjustments
    assert report.summary.startswith("Score: 60.0/100")
    assert report.summary.count(grade.adjustments[0]["reason"]) == 1
    assert report.released_at == grade.released_at


def test_a_late_submission_loses_the_marks_the_policy_says(tenant, graded_run, submission):
    _make_late(submission, hours=30)
    services.save_configuration(
        tenant,
        {
            "policy": {
                "auto_release": True,
                "late": {"penalty_per_day": 0.1, "max_penalty_ratio": 0.5},
            }
        },
        reason="course handbook",
    )

    decision = policy.apply_release(graded_run)
    assert decision.release is True

    graded_run.grade.refresh_from_db()
    assert graded_run.grade.total_points == 60.0
    assert graded_run.grade.adjustments[0]["kind"] == "late_penalty"
    assert "2 day(s) late at 10% per day" in graded_run.grade.adjustments[0]["reason"]

    released_at = graded_run.grade.released_at
    again = policy.apply_release(graded_run)
    assert again.release and again.release_at == released_at
    assert again.adjustments == []
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.total_points == 60 and len(graded_run.grade.adjustments) == 1
    assert AuditLog.objects.filter(tenant=tenant, action="grade.released").count() == 1


def test_automatic_release_preserves_the_deduction_already_computed_for_a_late_assignment(
    tenant, graded_run, submission
):
    from gradellm.scoring.aggregator import _late_penalty

    _make_late(submission, hours=30)
    services.save_configuration(
        tenant,
        _release_policy(late={"penalty_per_day": 0.1, "grace_hours": 12}),
        reason="one chargeable day",
    )
    adjustment = _late_penalty(graded_run, 100)
    assert adjustment["days_late"] == 1 and adjustment["points"] == 10
    grade = graded_run.grade
    grade.total_points = grade.percentage = 70
    grade.adjustments = [adjustment]
    grade.save()
    decision = policy.apply_release(graded_run)
    grade.refresh_from_db()
    assert decision.release and decision.adjustments == []
    assert grade.total_points == 70 and grade.adjustments == [adjustment]


def test_the_penalty_is_capped(tenant, graded_run, submission):
    _make_late(submission, hours=24 * 20)
    services.save_configuration(
        tenant,
        {
            "policy": {
                "auto_release": True,
                "late": {"penalty_per_day": 0.1, "max_penalty_ratio": 0.3},
            }
        },
        reason="course handbook",
    )

    policy.apply_release(graded_run)
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.total_points == 50.0


def test_a_grace_period_forgives_a_slightly_late_submission(tenant, graded_run, submission):
    _make_late(submission, hours=2)
    services.save_configuration(
        tenant,
        {"policy": {"auto_release": True, "late": {"penalty_per_day": 0.5, "grace_hours": 6}}},
        reason="server clocks and train delays",
    )

    policy.apply_release(graded_run)
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.total_points == 80.0


def test_the_assignment_beats_the_tenant_default_on_lateness(tenant, graded_run, submission):
    _make_late(submission, hours=10)
    submission.assignment.late_penalty_per_day = 0.25
    submission.assignment.save(update_fields=["late_penalty_per_day"])
    services.save_configuration(
        tenant,
        {"policy": {"auto_release": True, "late": {"penalty_per_day": 0.05}}},
        reason="course handbook",
    )

    policy.apply_release(graded_run)
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.total_points == 55.0


def test_beyond_the_cutoff_a_submission_scores_nothing(tenant, graded_run, submission):
    _make_late(submission, hours=24 * 9)
    services.save_configuration(
        tenant,
        {
            "policy": {
                "auto_release": True,
                "late": {"penalty_per_day": 0.1, "zero_after_days": 7},
            }
        },
        reason="the exam board's rule",
    )

    policy.apply_release(graded_run)
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.total_points == 0.0
    assert "beyond the 7-day cutoff" in graded_run.grade.adjustments[0]["reason"]


def test_attempt_limits_and_cooldowns_are_enforced(tenant, assignment, learner, submission):
    services.save_configuration(
        tenant,
        {"policy": {"resubmission": {"max_attempts": 2, "cooldown_minutes": 30}}},
        reason="stop the grader being used as an oracle",
    )

    cooling = policy.resubmission_decision(assignment=assignment, learner=learner)
    assert cooling.allowed is False
    assert "30 minute(s) apart" in cooling.reason
    assert cooling.retry_after_s > 0

    from gradellm.submissions.models import Submission

    Submission.objects.filter(id=submission.id).update(
        created_at=timezone.now() - timedelta(hours=2)
    )
    allowed = policy.resubmission_decision(assignment=assignment, learner=learner)
    assert allowed.allowed is True
    assert allowed.attempts_used == 1

    Submission.objects.create(
        tenant=tenant,
        assignment=assignment,
        learner=learner,
        attempt=2,
        submitted_at=timezone.now() - timedelta(hours=1),
    )
    Submission.objects.filter(learner=learner).update(
        created_at=timezone.now() - timedelta(hours=2)
    )
    exhausted = policy.resubmission_decision(assignment=assignment, learner=learner)
    assert exhausted.allowed is False
    assert "allows 2 attempt(s)" in exhausted.reason


def _flag_similarity(run, score: float) -> None:
    Evidence.objects.create(
        tenant=run.tenant,
        run=run,
        kind=EvidenceKind.VIOLATION,
        modality=Modality.EXTERNAL,
        severity=Severity.MEDIUM,
        key="integrity.high_similarity",
        summary="src/inventory.py is similar to another submission.",
        weight=0.0,
        artifacts={"matches": [{"path": "src/inventory.py", "similarity": score}]},
    )


def test_a_similarity_signal_holds_the_grade_for_a_human(tenant, graded_run):
    _flag_similarity(graded_run, 0.97)
    services.save_configuration(
        tenant,
        _release_policy(integrity={"flag_similarity": 0.8, "hold_similarity": 0.95}),
        reason="integrity policy",
    )

    decision = policy.apply_release(graded_run)
    assert decision.release is False
    assert "97% similarity" in decision.hold_reasons[0]
    graded_run.grade.refresh_from_db()
    assert graded_run.grade.released_at is None


def test_below_the_hold_threshold_it_only_flags(tenant, graded_run):
    _flag_similarity(graded_run, 0.85)
    services.save_configuration(
        tenant,
        _release_policy(integrity={"flag_similarity": 0.8, "hold_similarity": 0.95}),
        reason="integrity policy",
    )

    decision = policy.apply_release(graded_run)
    assert decision.release is True
    assert decision.integrity.action == "flag"
    assert "85% similarity" in policy.escalation_reasons(graded_run)[0]


def test_a_tenant_that_mandates_zero_gets_a_recorded_adjustment(tenant, graded_run):
    _flag_similarity(graded_run, 0.99)
    services.save_configuration(
        tenant,
        _release_policy(integrity={"hold_similarity": 0.95, "action": "zero"}),
        reason="the exam board mandates it",
    )

    decision = policy.release_decision(graded_run)
    assert decision.release is False, "a zeroing action still stops an automatic release"
    assert decision.adjustments[-1]["kind"] == "integrity"
    assert decision.adjustments[-1]["points"] == -80.0


def test_a_contradictory_integrity_policy_is_refused(tenant):
    report = services.validate_change(
        tenant, {"policy": {"integrity": {"flag_similarity": 0.9, "hold_similarity": 0.5}}}
    )
    assert not report.valid
    assert "the flag level would never be used" in report.errors[0].message


def test_released_feedback_is_redacted_when_privacy_asks(tenant, graded_run, learner):
    FeedbackReport.objects.create(
        tenant=tenant,
        run=graded_run,
        summary="Good work. Contact ada@example.edu or +1 415 555 0132 with questions.",
        body={"sections": [{"text": "Reviewed at /home/marker/notes.txt"}]},
    )
    services.save_configuration(
        tenant,
        {
            "policy": {"auto_release": True},
            "privacy": {"redact_pii_in_feedback": True, "anonymise_learner_names": True},
        },
        reason="data protection review",
    )

    policy.apply_release(graded_run)
    report = FeedbackReport.objects.get(run=graded_run)

    assert "ada@example.edu" not in report.summary
    assert "[email]" in report.summary and "[phone]" in report.summary
    assert "[path]" in report.body["sections"][0]["text"]
    assert report.released_at is not None

    config = policy.config_for(graded_run)
    assert policy.learner_label(config, learner).startswith("Learner ")
    assert learner.display_name not in policy.learner_label(config, learner)


def test_redaction_is_off_by_default(tenant, graded_run):
    FeedbackReport.objects.create(
        tenant=tenant, run=graded_run, summary="Email ada@example.edu for a re-mark."
    )
    services.save_configuration(tenant, _release_policy(), reason="pilot")

    policy.apply_release(graded_run)
    assert "ada@example.edu" in FeedbackReport.objects.get(run=graded_run).summary


def test_an_uncompilable_redaction_pattern_is_refused(tenant):
    report = services.validate_change(
        tenant, {"privacy": {"extra_pii_patterns": ["[unclosed"]}}
    )

    assert not report.valid
    assert "not a valid regular expression" in report.errors[0].message


def test_notifications_follow_the_event_list_and_the_allowlist(tenant):
    from gradellm.integrations.models import Connection

    Connection.objects.create(
        tenant=tenant,
        connector="slack",
        label="staff room",
        subscribed_events=["grade.released", "run.needs_review"],
    )
    Connection.objects.create(
        tenant=tenant,
        connector="webhook",
        label="registry sync",
        subscribed_events=["grade.released"],
    )

    services.save_configuration(
        tenant,
        {
            "integrations": {
                "notify_events": ["run.needs_review"],
                "allowed_connectors": ["slack"],
            }
        },
        reason="only Slack, only escalations",
    )

    ignored = policy.notification_plan(tenant, "grade.released")
    assert ignored.send_now is False
    assert "does not subscribe" in ignored.reason

    escalation = policy.notification_plan(tenant, "run.needs_review")
    assert escalation.send_now is True
    assert [connection.label for connection in escalation.connections] == ["staff room"]


def test_quiet_hours_defer_rather_than_drop(tenant):
    services.save_configuration(
        tenant,
        {
            "notifications": {
                "quiet_hours_start": 22,
                "quiet_hours_end": 7,
                "escalation_recipients": ["dean@example.edu"],
            }
        },
        reason="nobody reads these at 3am",
    )
    midnight = timezone.now().replace(hour=2, minute=0, second=0, microsecond=0)

    plan = policy.notification_plan(tenant, "run.needs_review", now=midnight)
    assert plan.send_now is False
    assert plan.deferred_until.hour == 7
    assert plan.recipients == ["dean@example.edu"]

    daytime = midnight.replace(hour=10)
    assert policy.notification_plan(tenant, "run.needs_review", now=daytime).send_now is True


def test_half_configured_quiet_hours_are_refused(tenant):
    report = services.validate_change(tenant, {"notifications": {"quiet_hours_start": 22}})

    assert not report.valid
    assert "both a start and an end" in report.errors[0].message


def test_weights_that_do_not_add_up_are_reported(tenant, rubric):
    criterion = rubric.criteria.get(key="documentation")
    criterion.weight = 15
    criterion.save(update_fields=["weight"])

    validation = authoring.validate_rubric(rubric, tenant=tenant)
    assert not validation.valid
    assert "worth 90 points but the rubric totals 100" in validation.errors[0].message
    assert "no submission can score above 90" in validation.errors[0].message


def test_a_misspelled_modality_is_caught_before_it_grades(tenant, rubric):
    criterion = rubric.criteria.get(key="quality")
    criterion.modality_weights = {"judgement": 0.5, "static": 0.5}
    criterion.save(update_fields=["modality_weights"])

    validation = authoring.validate_rubric(rubric, tenant=tenant)
    assert not validation.valid
    message = validation.errors[0].message
    assert "unknown modality 'judgement'" in message
    assert "silently ignored" in message


def test_a_modality_this_deployment_cannot_produce_is_flagged(tenant, rubric):
    criterion = rubric.criteria.get(key="correctness")
    criterion.modality_weights = {"execution": 0.55, "static": 0.45}
    criterion.save(update_fields=["modality_weights"])

    validation = authoring.validate_rubric(rubric, tenant=tenant)
    assert validation.valid, "this is advice, not a refusal, unless strictness is on"
    warning = validation.warnings[0].message
    assert "weights execution at 55%" in warning
    assert "no sandbox provider is configured" in warning
    assert "escalated for review" in warning

    services.save_configuration(
        tenant,
        {"sandbox": {"provider": "local", "allow_unisolated": True}},
        reason="CI runs on a throwaway box",
    )
    assert not authoring.validate_rubric(rubric, tenant=tenant).warnings


def test_a_check_naming_something_that_does_not_exist_is_refused(tenant, rubric):
    from gradellm.rubrics.models import Check

    criterion = rubric.criteria.get(key="quality")
    Check.objects.create(
        tenant=tenant,
        criterion=criterion,
        key="lint",
        check_type=Check.CheckType.WORKER,
        config={"worker": "code.lintr"},
    )
    Check.objects.create(
        tenant=tenant,
        criterion=criterion,
        key="coverage",
        check_type=Check.CheckType.METRIC,
        config={"evidence_key": "tests.coverage", "operator": "at_least", "value": 0.8},
    )

    validation = authoring.validate_rubric(rubric, tenant=tenant)
    messages = " ".join(issue.message for issue in validation.errors)
    assert "worker 'code.lintr' is not installed" in messages
    assert "unknown operator 'at_least'" in messages
    assert "gte" in messages


def test_an_authored_document_is_validated_before_anything_is_written(tenant):
    document = {
        "slug": "essay",
        "title": "Essay rubric",
        "total_points": 100,
        "criteria": [
            {"key": "argument", "title": "Argument", "weight": 60},
            {
                "key": "argument",
                "title": "Duplicate",
                "weight": 40,
                "checks": [
                    {
                        "key": "cites",
                        "type": "rule",
                        "config": {
                            "rules": [
                                {
                                    "id": "has_citations",
                                    "assert": {"fact": "doc.citations", "at_least": 3},
                                }
                            ]
                        },
                    }
                ],
            },
        ],
    }

    validation = authoring.validate_document(document, tenant=tenant)
    messages = " ".join(issue.message for issue in validation.errors)
    assert "duplicate criterion key" in messages
    assert "unknown operator 'at_least'" in messages

    from gradellm.core.exceptions import ConfigurationError
    from gradellm.rubrics.models import Rubric

    with pytest.raises(ConfigurationError):
        authoring.apply_document(tenant, document)
    assert not Rubric.objects.filter(tenant=tenant, slug="essay").exists()


def test_a_valid_document_becomes_a_versioned_rubric(tenant):
    document = {
        "slug": "essay",
        "title": "Essay rubric",
        "total_points": 100,
        "criteria": [
            {
                "key": "argument",
                "title": "Argument",
                "weight": 60,
                "modality_weights": {"judge": 0.7, "static": 0.3},
            },
            {"key": "style", "title": "Style", "weight": 40},
        ],
    }

    first = authoring.apply_document(tenant, document, reason="new module")
    assert first.version == 1
    assert first.fingerprint
    assert AuditLog.objects.filter(tenant=tenant, action="rubric.authored").exists()

    second = authoring.apply_document(tenant, document, reason="tweaked wording")
    assert second.version == 2
    assert second.parent == first

    exported = authoring.export_document(second)
    assert exported["criteria"][0]["modality_weights"] == {"judge": 0.7, "static": 0.3}
    assert authoring.validate_document(exported, tenant=tenant).valid


def test_a_dry_run_grades_a_sample_and_names_the_missing_evidence(tenant, rubric, submission):
    criterion = rubric.criteria.get(key="correctness")
    criterion.modality_weights = {"execution": 0.5, "static": 0.3, "judge": 0.2}
    criterion.save(update_fields=["modality_weights"])
    rubric.refresh_fingerprint()

    report = authoring.dry_run(rubric, submission)

    assert report["executed"] is True
    assert "execution" in report["missing_modalities"]
    correctness = next(c for c in report["criteria"] if c["criterion"] == "correctness")
    assert correctness["missing_evidence"][0]["modality"] == "execution"
    assert correctness["coverage"] == pytest.approx(0.5)
    assert correctness["confidence"] < 1.0
    assert not EvaluationRun.objects.filter(tenant=tenant).exists()


def test_a_dry_run_refuses_a_rubric_that_does_not_validate(tenant, rubric, submission):
    criterion = rubric.criteria.get(key="documentation")
    criterion.weight = 5
    criterion.save(update_fields=["weight"])

    report = authoring.dry_run(rubric, submission)
    assert report["executed"] is False
    assert report["validation"]["errors"]
    assert not EvaluationRun.objects.filter(tenant=tenant).exists()


@override_settings(ROOT_URLCONF=__name__)
def test_the_api_previews_policy_and_validates_rubrics(
    tenant, graded_run, rubric, django_user_model
):
    user = django_user_model.objects.create_user(username="lead", password="x")
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    client = APIClient()
    client.force_authenticate(user)

    preview = client.post(f"{API}/policy/preview/", {"run": str(graded_run.id)}, format="json")
    assert preview.status_code == 200
    assert preview.data["release"] is False
    assert "this tenant releases grades manually" in preview.data["hold_reasons"]

    validation = client.get(f"{API}/rubrics/{rubric.id}/validate/")
    assert validation.status_code == 200
    assert validation.data["valid"] is True

    document = client.post(
        f"{API}/rubrics/validate/",
        {
            "rubric": {
                "slug": "x",
                "title": "X",
                "criteria": [{"key": "a", "title": "A", "weight": 10}],
            }
        },
        format="json",
    )
    assert document.data["valid"] is False
    assert "worth 10 points" in document.data["errors"][0]["message"]


@override_settings(ROOT_URLCONF=__name__)
def test_the_api_runs_a_dry_run(tenant, rubric, submission, django_user_model):
    user = django_user_model.objects.create_user(username="teacher", password="x")
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    client = APIClient()
    client.force_authenticate(user)

    response = client.post(
        f"{API}/rubrics/{rubric.id}/dry-run/", {"submission": str(submission.id)}, format="json"
    )
    assert response.status_code == 200
    assert response.data["executed"] is True
    assert response.data["grade"]["max_points"] == 100
