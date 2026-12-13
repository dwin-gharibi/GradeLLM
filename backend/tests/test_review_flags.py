from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.core.enums import EvidenceKind, RunStatus, Severity
from gradellm.evaluation.models import EvaluationRun
from gradellm.evidence.models import Evidence
from gradellm.integrity.models import FlagCategory, FlagState, ReviewFlag
from gradellm.integrity.services import blocking_flags, raise_flags, resolve_flag
from gradellm.scoring.models import Grade
from gradellm.tenancy.models import Membership, Role

pytestmark = pytest.mark.django_db


def _user(tenant, role=Role.INSTRUCTOR, username="reviewer"):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username=username, password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=role)
    return user


@pytest.fixture
def run(tenant, submission, rubric):
    return EvaluationRun.objects.create(
        tenant=tenant, submission=submission, rubric=rubric, status=RunStatus.COMPLETED
    )


@pytest.fixture
def graded(run):
    Grade.objects.create(
        tenant=run.tenant,
        run=run,
        total_points=82.0,
        max_points=100.0,
        percentage=82.0,
        letter="B",
        passed=True,
        confidence=0.9,
    )
    return run


def _authorship_finding(run, *, score=0.8, path="README.md"):
    return Evidence.objects.create(
        tenant=run.tenant,
        run=run,
        key="integrity.ai_authored",
        kind=EvidenceKind.VIOLATION,
        modality="static",
        severity=Severity.HIGH,
        summary=f"{score:.0%} of the authorship signals are present in {path}.",
        producer="integrity.authorship",
        confidence=0.7,
        weight=0.0,
        locator={"path": path},
        artifacts={"score": score, "files": [{"path": path, "score": score}]},
    )


class TestTurningEvidenceIntoSomethingAPersonCanTriage:
    def test_an_authorship_finding_becomes_an_open_flag(self, run):
        _authorship_finding(run)

        raised = raise_flags(run)

        assert len(raised) == 1
        flag = raised[0]
        assert flag.category == FlagCategory.AI_AUTHORSHIP
        assert flag.state == FlagState.OPEN
        assert flag.score == pytest.approx(0.8)
        assert flag.submission_id == run.submission_id

    def test_running_twice_does_not_stack_duplicate_flags(self, run):
        _authorship_finding(run)

        raise_flags(run)
        second = raise_flags(run)

        assert second == []
        assert ReviewFlag.objects.filter(run=run).count() == 1

    def test_a_similarity_finding_lands_under_plagiarism(self, run):
        Evidence.objects.create(
            tenant=run.tenant,
            run=run,
            key="integrity.high_similarity",
            kind=EvidenceKind.VIOLATION,
            modality="external",
            severity=Severity.MEDIUM,
            summary="src/main.py is 91% similar to another submission.",
            producer="integrity.similarity",
            artifacts={"matches": [{"path": "src/main.py", "similarity": 0.91}]},
        )

        (flag,) = raise_flags(run)

        assert flag.category == FlagCategory.PLAGIARISM
        assert flag.score == pytest.approx(0.91)

    def test_ordinary_evidence_raises_nothing(self, run):
        Evidence.objects.create(
            tenant=run.tenant,
            run=run,
            key="code.complexity",
            kind=EvidenceKind.METRIC,
            modality="static",
            summary="Average cyclomatic complexity is 3.1.",
            producer="code.metrics",
        )

        assert raise_flags(run) == []


class TestWhatAnOpenFlagDoesToARelease:
    def test_a_grade_is_not_released_while_a_red_flag_is_open(self, graded):
        _authorship_finding(graded)
        raise_flags(graded)

        from gradellm.configuration.policy import release_decision

        decision = release_decision(graded)

        assert not decision.release
        assert any("red flag" in reason for reason in decision.hold_reasons), (
            "a flag nobody has looked at must stop the grade reaching a student, "
            "or the queue is decorative"
        )

    def test_clearing_the_flag_lets_the_release_proceed(self, graded, tenant):
        _authorship_finding(graded)
        (flag,) = raise_flags(graded)

        resolve_flag(
            flag=flag,
            state=FlagState.CLEARED,
            actor=_user(tenant),
            note="Read the draft history; the student wrote it.",
        )

        assert blocking_flags(graded) == []

        from gradellm.configuration.policy import release_decision

        decision = release_decision(graded)
        assert not any("red flag" in reason for reason in decision.hold_reasons)

    def test_detection_alone_never_zeroes_a_grade(self, graded):
        _authorship_finding(graded, score=0.99)
        raise_flags(graded)

        from gradellm.configuration.policy import integrity_decision

        decision = integrity_decision(graded)

        assert decision.action != "zero", (
            "authorship signals are probabilistic; a person decides what they "
            "mean, so the platform holds the grade rather than zeroing it"
        )
        assert decision.similarity == 0.0


class TestResolving:
    def test_a_resolution_records_who_and_when(self, run, tenant):
        _authorship_finding(run)
        (flag,) = raise_flags(run)
        reviewer = _user(tenant)

        resolve_flag(
            flag=flag,
            state=FlagState.UPHELD,
            actor=reviewer,
            note="Confirmed with the student.",
        )

        flag.refresh_from_db()
        assert flag.state == FlagState.UPHELD
        assert flag.reviewer_id == reviewer.pk
        assert flag.reviewed_at is not None
        assert flag.resolution_note

    def test_an_unknown_state_is_refused(self, run):
        _authorship_finding(run)
        (flag,) = raise_flags(run)

        with pytest.raises(ValueError, match="not a resolution"):
            resolve_flag(flag=flag, state="maybe")

    def test_the_resolution_is_written_to_the_audit_log(self, run, tenant):
        from gradellm.tenancy.models import AuditLog

        _authorship_finding(run)
        (flag,) = raise_flags(run)

        resolve_flag(flag=flag, state=FlagState.DISMISSED, actor=_user(tenant), note="Noise.")

        assert AuditLog.objects.filter(tenant=tenant, action="integrity.flag_resolved").exists()


class TestTheQueueOverTheApi:
    @pytest.fixture
    def api(self, tenant):
        client = APIClient()
        client.force_authenticate(user=_user(tenant, username="queue-reader"))
        client.credentials(HTTP_X_TENANT=tenant.slug)
        return client

    def test_open_flags_are_listed_newest_risk_first(self, api, run):
        _authorship_finding(run, score=0.6, path="a.md")
        _authorship_finding(run, score=0.9, path="b.md")
        raise_flags(run)

        response = api.get("/api/v1/review-flags/?state=open")

        assert response.status_code == 200
        rows = response.json()["results"]
        assert [row["score"] for row in rows] == sorted(
            (row["score"] for row in rows), reverse=True
        )

    def test_the_row_names_the_learner_and_the_assignment(self, api, run):
        _authorship_finding(run)
        raise_flags(run)

        row = api.get("/api/v1/review-flags/").json()["results"][0]

        assert row["learner"] == "Ada Lovelace"
        assert row["assignment"] == "Inventory tracker"
        assert row["summary"]

    def test_the_summary_endpoint_counts_what_is_waiting(self, api, run):
        _authorship_finding(run)
        raise_flags(run)

        body = api.get("/api/v1/review-flags/summary/").json()

        assert body["open"] == 1
        assert body["blocking"] == 1
        assert body["by_category"][FlagCategory.AI_AUTHORSHIP] == 1

    def test_upholding_without_a_note_is_refused(self, api, run):
        _authorship_finding(run)
        (flag,) = raise_flags(run)

        response = api.post(
            f"/api/v1/review-flags/{flag.id}/resolve/", {"state": "upheld"}, format="json"
        )

        assert response.status_code == 400
        assert "note" in response.json()

    def test_resolving_over_the_api_closes_the_flag(self, api, run):
        _authorship_finding(run)
        (flag,) = raise_flags(run)

        response = api.post(
            f"/api/v1/review-flags/{flag.id}/resolve/",
            {"state": "cleared", "note": "Checked the commit history."},
            format="json",
        )

        assert response.status_code == 200
        flag.refresh_from_db()
        assert flag.state == FlagState.CLEARED

    def test_a_reader_from_another_tenant_sees_nothing(self, run):
        from gradellm.tenancy.models import Tenant

        _authorship_finding(run)
        raise_flags(run)
        other = Tenant.objects.create(slug="other-uni", name="Other University")
        client = APIClient()
        client.force_authenticate(user=_user(other, username="outsider"))
        client.credentials(HTTP_X_TENANT=other.slug)

        response = client.get("/api/v1/review-flags/")

        assert response.status_code == 200
        assert response.json()["results"] == []

    def test_a_student_cannot_read_the_queue(self, tenant, run):
        _authorship_finding(run)
        raise_flags(run)
        client = APIClient()
        client.force_authenticate(user=_user(tenant, role=Role.STUDENT, username="student"))
        client.credentials(HTTP_X_TENANT=tenant.slug)

        assert client.get("/api/v1/review-flags/").status_code == 403

    def test_a_viewer_can_read_but_not_resolve(self, tenant, run):
        _authorship_finding(run)
        (flag,) = raise_flags(run)
        client = APIClient()
        client.force_authenticate(user=_user(tenant, role=Role.VIEWER, username="viewer"))
        client.credentials(HTTP_X_TENANT=tenant.slug)

        assert client.get("/api/v1/review-flags/").status_code == 200
        response = client.post(
            f"/api/v1/review-flags/{flag.id}/resolve/",
            {"state": "cleared", "note": "looks fine"},
            format="json",
        )
        assert response.status_code == 403


class TestTheWorkerThatProducesTheFinding:
    def _run_over(self, tenant, assignment, learner, files):
        from gradellm.evaluation.orchestrator import asset_view
        from gradellm.submissions.services import IncomingFile, ingest_submission
        from gradellm.workers.base import WorkerContext, worker_registry

        submission = ingest_submission(
            tenant=tenant,
            assignment=assignment,
            learner=learner,
            files=[IncomingFile(path=path, data=body.encode()) for path, body in files],
        )
        run = EvaluationRun.objects.create(
            tenant=tenant, submission=submission, rubric=assignment.default_rubric
        )
        views = [asset_view(asset) for asset in submission.assets.all()]
        worker = worker_registry.get("integrity.authorship")
        ctx = WorkerContext(
            run_id=str(run.id), tenant_slug=tenant.slug, assets=views, criteria=[]
        )
        evidence = worker.builder(ctx)
        worker.run(ctx, evidence)
        return run, {draft.key: draft for draft in evidence.drafts}

    def test_a_model_written_readme_produces_a_reviewable_violation(
        self, tenant, assignment, learner
    ):
        from tests.test_authorship_detection import ASSISTANT_PROSE

        _, drafts = self._run_over(
            tenant, assignment, learner, [("README.md", ASSISTANT_PROSE)]
        )

        assert "integrity.ai_authored" in drafts
        finding = drafts["integrity.ai_authored"]
        assert finding.weight == 0.0, (
            "the finding routes a person to the submission; it must not quietly "
            "move the score on its own"
        )
        assert finding.locator.get("path") == "README.md"
        assert "review" in finding.summary.lower()

    def test_a_students_own_write_up_is_recorded_as_unremarkable(
        self, tenant, assignment, learner
    ):
        from tests.test_authorship_detection import STUDENT_PROSE

        _, drafts = self._run_over(tenant, assignment, learner, [("README.md", STUDENT_PROSE)])

        assert "integrity.ai_authored" not in drafts
        assert "integrity.authorship_unremarkable" in drafts

    def test_the_score_is_always_published_as_a_metric(self, tenant, assignment, learner):
        from tests.test_authorship_detection import ASSISTANT_PROSE

        _, drafts = self._run_over(
            tenant, assignment, learner, [("README.md", ASSISTANT_PROSE)]
        )

        metric = drafts["integrity.ai_authorship_score"]
        assert 0.0 <= metric.value["value"] <= 1.0
        assert metric.artifacts["files"], "a reviewer needs the per-file breakdown"

    def test_a_submission_with_nothing_to_read_says_so(self, tenant, assignment, learner):
        _, drafts = self._run_over(tenant, assignment, learner, [("data.csv", "a,b\n1,2\n")])

        assert "integrity.authorship_not_assessed" in drafts

    def test_the_tenants_thresholds_decide_where_the_line_sits(
        self, tenant, assignment, learner
    ):
        from gradellm.configuration.models import ConfigurationVersion
        from gradellm.configuration.resolution import invalidate
        from tests.test_authorship_detection import STUDENT_CODE

        ConfigurationVersion.objects.create(
            tenant=tenant,
            version=1,
            payload={"policy": {"authorship": {"flag_score": 0.0, "hold_score": 0.0}}},
            is_active=True,
        )
        invalidate(tenant)

        _, drafts = self._run_over(tenant, assignment, learner, [("main.py", STUDENT_CODE)])

        assert (
            "integrity.ai_authored" in drafts
        ), "a tenant that sets the threshold to zero has asked to see everything"
