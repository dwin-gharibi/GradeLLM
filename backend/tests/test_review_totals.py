import pytest

from gradellm import actions
from gradellm.configuration import services
from gradellm.core.enums import EvidenceKind, Modality, RunStatus
from gradellm.evaluation.services import create_run
from gradellm.feedback.models import FeedbackReport
from gradellm.scoring.models import CriterionScore, Grade

pytestmark = pytest.mark.django_db


@pytest.fixture
def reviewed_run(submission, rubric):
    run = create_run(submission=submission, rubric=rubric)
    run.status = RunStatus.COMPLETED
    run.save()
    rubric.criteria.filter(key="documentation").update(is_optional=True)
    for criterion in rubric.criteria.all():
        optional = criterion.is_optional
        CriterionScore.objects.create(
            run=run,
            tenant=run.tenant,
            criterion=criterion,
            max_points=criterion.weight,
            points=0 if optional else criterion.weight,
            ratio=0 if optional else 1,
            confidence=0 if optional else 1,
            interval=10 if optional else 1,
            breakdown={"modalities": [] if optional else [{"modality": "static"}]},
        )
    Grade.objects.create(
        tenant=run.tenant,
        run=run,
        max_points=75,
        total_points=70,
        adjustments=[{"type": "late_penalty", "points": 5}],
    )
    FeedbackReport.objects.create(run=run, tenant=run.tenant, summary="Before review")
    return run


def test_manual_review_keeps_cap_penalty_and_optional_denominator(reviewed_run):
    run = reviewed_run
    actions.release(run=run, actor=None, reason="The original score was checked.")
    actions.override(
        run=run,
        actor=None,
        criterion_key="correctness",
        points=20,
        reason="Incorrect result on negatives",
    )
    run.refresh_from_db()
    assert run.status == RunStatus.NEEDS_REVIEW
    assert run.grade.max_points == 75
    assert run.grade.total_points == 39.55
    assert not run.grade.passed
    assert [a["type"] for a in run.grade.adjustments] == [
        "critical_criterion_cap",
        "late_penalty",
        "human_override",
    ]
    assert run.grade.confidence == 1
    assert run.grade.interval_high == 40.55
    assert not run.grade.is_released and run.report.released_at is None
    assert run.report.body["grade"]["points"] == 39.55
    assert run.report.body["review_reasons"] == run.grade.review_reasons
    actions.override(
        run=run,
        actor=None,
        criterion_key="correctness",
        points=30,
        reason="Partial credit for revised logic",
    )
    run.refresh_from_db()
    assert run.grade.total_points == 60
    assert run.grade.passed
    assert run.grade.needs_human_review
    assert [a["type"] for a in run.grade.adjustments] == [
        "late_penalty",
        "human_override",
        "human_override",
    ]
    assert run.report.body["grade"]["points"] == 60
    assert "Incorrect result on negatives" not in run.report.summary
    assert "Partial credit for revised logic" not in run.report.summary
    assert "late_penalty" in run.report.summary


def test_an_excluded_criterion_cannot_change_the_denominator(reviewed_run):
    with pytest.raises(actions.ActionRefused, match="excluded"):
        actions.override(
            run=reviewed_run,
            actor=None,
            criterion_key="documentation",
            points=12,
            reason="Missing optional criterion",
        )
    assert reviewed_run.grade.total_points == 70
    assert not reviewed_run.overrides.exists()


def test_human_review_preserves_an_integrity_zero(reviewed_run):
    run = reviewed_run
    Grade.objects.filter(run=run).update(
        total_points=0, adjustments=[{"kind": "integrity", "points": -75}]
    )
    actions.override(
        run=run,
        actor=None,
        criterion_key="quality",
        points=23,
        reason="Missing handling of overflow",
    )
    assert run.grade.total_points == 0
    assert run.grade.adjustments[0]["points"] == -63
    assert run.report.body["grade"]["points"] == 0


def test_partial_reassessment_preserves_unrelated_scores_and_replaces_feedback(reviewed_run):
    from gradellm.actions.rejudge import _reaggregate
    from gradellm.configuration.policy import release_payload

    run = reviewed_run
    actions.override(
        run=run,
        actor=None,
        criterion_key="quality",
        points=23,
        reason="Private reviewer comment about overflow",
    )
    actions.release(run=run, actor=None, reason="Checked the changes.")
    values = {
        "tenant": run.tenant,
        "criterion": run.rubric.criteria.get(key="correctness"),
        "kind": EvidenceKind.JUDGMENT,
        "modality": Modality.JUDGE,
        "key": "correctness.result",
        "producer": "judge.panel",
        "normalized_value": 1.0,
    }
    current = run.evidence.create(**values, artifacts={"strengths": ["New explanation"]})
    run.evidence.create(
        **values, artifacts={"weaknesses": ["Stale verdict"]}, superseded_by=current
    )
    _reaggregate(run, {"correctness"})
    run.refresh_from_db()
    assert run.criterion_scores.get(criterion__key="quality").points == 23
    assert run.grade.released_at is None
    assert run.report.released_at is None
    assert run.feedback.filter(body="New explanation").exists()
    assert not run.feedback.filter(body="Stale verdict").exists()
    assert "Private reviewer comment" not in str(run.report.body)
    assert "Private reviewer comment" not in run.report.summary
    assert "Private reviewer comment" not in str(release_payload(run))


def test_regenerated_feedback_never_cites_an_earlier_override(reviewed_run):
    run = reviewed_run
    verdict = run.evidence.create(
        tenant=run.tenant,
        criterion=run.rubric.criteria.get(key="quality"),
        kind=EvidenceKind.JUDGMENT,
        modality=Modality.JUDGE,
        producer="judge.panel",
        key="quality.result",
        artifacts={"weaknesses": ["Missing overflow handling"]},
    )
    private = "Missing overflow handling, internal appeal 9751"
    actions.override(run=run, actor=None, criterion_key="quality", points=23, reason=private)
    actions.override(
        run=run, actor=None, criterion_key="quality", points=24, reason="Revised partial credit"
    )
    item = run.feedback.get(body="Missing overflow handling")
    assert item.citations == [verdict.as_citation()]
    assert run.report.body["weaknesses"][0]["citations"] == item.citations
    assert private in run.evidence.get(key="review.override", summary__contains=private).summary


@pytest.fixture
def learner_api(reviewed_run):
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    from gradellm.tenancy.models import Membership, Role

    run = reviewed_run
    student = get_user_model().objects.create_user(username="motion-learner")
    Membership.objects.create(tenant=run.tenant, user=student, role=Role.STUDENT)
    learner = run.submission.learner
    learner.user = student
    learner.save(update_fields=["user"])
    api = APIClient()
    api.force_authenticate(user=student)
    return api


def test_learner_report_hides_stored_human_citations(reviewed_run, learner_api):
    run = reviewed_run
    reason = "Private appeal note 9751"
    actions.override(run=run, actor=None, criterion_key="quality", points=23, reason=reason)
    actions.release(run=run, actor=None, reason="Manual approval.")
    public = {"modality": "static", "key": "syntax.valid", "summary": "Valid syntax"}
    private = run.evidence.get(key="review.override").as_citation()
    item = {"body": "Parses successfully", "citations": [private, public]}
    run.feedback.create(tenant=run.tenant, sentiment="strength", **item)
    FeedbackReport.objects.filter(run=run).update(body={"strengths": [item]})
    response = learner_api.get(f"/api/v1/runs/{run.pk}/report/")
    assert response.status_code == 200
    data = response.json()
    assert data["body"]["strengths"][0]["citations"] == [public]
    assert data["items"][0]["citations"] == [public]
    assert reason.encode() not in response.content


@pytest.fixture
def cited_run(reviewed_run):
    run = reviewed_run
    citation = {
        "modality": "static",
        "key": "syntax.valid",
        "summary": "Checked by grader@example.org",
        "locator": {"path": "author@example.org/answer.py"},
    }
    item = {"body": "Parses successfully", "citations": [citation]}
    run.feedback.create(tenant=run.tenant, sentiment="strength", **item)
    FeedbackReport.objects.filter(run=run).update(body={"strengths": [item]})
    return run


def test_learner_report_redacts_personal_data_in_both_citation_copies(cited_run, learner_api):
    run = cited_run
    services.set_assignment_override(
        run.submission.assignment, {"privacy": {"redact_pii_in_feedback": True}}
    )
    actions.release(run=run, actor=None, reason="Manual approval.")
    response = learner_api.get(f"/api/v1/runs/{run.pk}/report/")
    assert response.status_code == 200
    data = response.json()
    for item in (data["body"]["strengths"][0], data["items"][0]):
        citation = item["citations"][0]
        assert citation["summary"] == "Checked by [email]"
        assert citation["locator"]["path"] == "[email]/answer.py"
    assert b"@example.org" not in response.content


def test_learner_report_honors_disabling_evidence_after_release(cited_run, learner_api):
    from django.contrib.auth import get_user_model

    from gradellm.tenancy.models import Membership, Role

    run = cited_run
    actions.release(run=run, actor=None, reason="Manual approval.")
    services.set_assignment_override(
        run.submission.assignment, {"privacy": {"share_evidence_with_learner": False}}
    )
    url = f"/api/v1/runs/{run.pk}/report/"
    response = learner_api.get(url)
    assert response.status_code == 200
    data = response.json()
    for item in (data["body"]["strengths"][0], data["items"][0]):
        assert item["body"] == "Parses successfully"
        assert item["citations"] == []
    staff = get_user_model().objects.create_user(username="review-instructor")
    Membership.objects.create(tenant=run.tenant, user=staff, role=Role.INSTRUCTOR)
    learner_api.force_authenticate(user=staff)
    assert learner_api.get(url).json()["items"][0]["citations"][0]["key"] == "syntax.valid"


def test_only_staff_see_review_notes_and_a_correction_withdraws_both_views(
    reviewed_run, learner_api
):
    run = reviewed_run
    api = learner_api
    url = f"/api/v1/runs/{run.pk}/"
    actions.release(run=run, actor=None, reason="Original review complete.")
    assert api.get(url + "report/").status_code == 200
    reason = "Internal appeal ticket 9751"
    actions.override(run=run, actor=None, criterion_key="quality", points=23, reason=reason)
    assert api.get(url).status_code == 404
    assert api.get(url + "report/").status_code == 404
    assert api.get("/api/v1/runs/").json()["count"] == 0
    actions.release(run=run, actor=None, reason="Verified corrected grade.")
    for path in (url, url + "report/", "/api/v1/runs/"):
        response = api.get(path)
        assert response.status_code == 200
        assert reason.encode() not in response.content
    assert api.get(url).json()["grade"]["total_points"] == 58
    assert api.get(url + "report/").json()["body"]["grade"]["points"] == 58
    assert run.grade.adjustments[-1]["reason"] == reason


def test_private_adjustments_are_removed_from_existing_released_reports(reviewed_run):
    from importlib import import_module

    from django.apps import apps
    from django.db import connection

    run = reviewed_run
    reason = "Internal notes\n\nMore private notes"
    actions.override(run=run, actor=None, criterion_key="quality", points=23, reason=reason)
    actions.release(run=run, actor=None, reason="Review complete.")
    original = run.report.summary
    run.report.summary = original + f"\n\nAdjustment applied - {reason}."
    run.report.body["adjustments"].append({"kind": "human_override", "reason": reason})
    run.report.save(update_fields=["summary", "body"])
    migration = import_module("gradellm.feedback.migrations.0002_private_adjustments")
    for _ in range(2):
        migration.remove_private_adjustments(apps, connection.schema_editor())
    run.refresh_from_db()
    assert run.report.summary == original
    assert run.report.released_at
    assert reason not in str(run.report.body)
    assert run.grade.adjustments[-1]["reason"] == reason


def test_manual_release_honors_feedback_privacy(reviewed_run):
    run = reviewed_run
    services.save_configuration(
        run.tenant, {"privacy": {"redact_pii_in_feedback": True}}, reason="Enforce redaction."
    )
    FeedbackReport.objects.filter(run=run).update(summary="Ask grader@example.org for details")
    actions.release(run=run, actor=None, reason="Manual instructor approval.")
    report = FeedbackReport.objects.get(run=run)
    assert report.released_at
    assert "[email]" in report.summary and "grader@example.org" not in report.summary
