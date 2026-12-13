from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import timedelta

import structlog
from django.db import transaction
from django.utils import timezone

from gradellm.configuration import flags
from gradellm.configuration.resolution import resolve_config
from gradellm.configuration.schemas import GradeLLMConfig
from gradellm.core.enums import SEVERITY_WEIGHT, Modality, Severity
from gradellm.tenancy.services import record_audit

logger = structlog.get_logger(__name__)

_PII_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"[\w.+-]+@[\w-]+\.[\w.-]+", "[email]"),
    (r"\+?\d[\d\s().-]{7,}\d", "[phone]"),
    (r"(?i)(?:/home|/Users|C:\\Users)[/\\][\w.-]+", "[path]"),
)


def config_for(run) -> GradeLLMConfig:
    assignment = getattr(getattr(run, "submission", None), "assignment", None)
    return resolve_config(run.tenant, assignment)


@dataclass(frozen=True, slots=True)
class LateAssessment:
    days_late: float
    penalty_ratio: float
    zeroed: bool
    reason: str = ""

    @property
    def applies(self) -> bool:
        return self.penalty_ratio > 0 or self.zeroed


def late_assessment(submission, config: GradeLLMConfig) -> LateAssessment:
    late = config.policy.late
    assignment = submission.assignment
    due = assignment.due_at
    submitted = submission.submitted_at

    if due is None or submitted is None or submitted <= due:
        return LateAssessment(days_late=0.0, penalty_ratio=0.0, zeroed=False)

    overdue = (submitted - due).total_seconds() / 3600.0 - late.grace_hours
    if overdue <= 0:
        return LateAssessment(
            days_late=0.0,
            penalty_ratio=0.0,
            zeroed=False,
            reason=f"within the {late.grace_hours:g}h grace period",
        )

    days_late = overdue / 24.0
    if late.zero_after_days is not None and days_late > late.zero_after_days:
        return LateAssessment(
            days_late=days_late,
            penalty_ratio=1.0,
            zeroed=True,
            reason=(
                f"submitted {days_late:.1f} days late, beyond the "
                f"{late.zero_after_days:g}-day cutoff"
            ),
        )

    per_day = assignment.late_penalty_per_day or late.penalty_per_day
    if per_day <= 0:
        return LateAssessment(days_late=days_late, penalty_ratio=0.0, zeroed=False)

    ratio = min(late.max_penalty_ratio, per_day * math.ceil(days_late))
    return LateAssessment(
        days_late=days_late,
        penalty_ratio=ratio,
        zeroed=False,
        reason=(
            f"{math.ceil(days_late)} day(s) late at {per_day:.0%} per day "
            f"(capped at {late.max_penalty_ratio:.0%})"
        ),
    )


@dataclass(frozen=True, slots=True)
class ResubmissionDecision:
    allowed: bool
    reason: str = ""
    attempts_used: int = 0
    retry_after_s: int = 0


def resubmission_decision(*, assignment, learner, config=None) -> ResubmissionDecision:
    from gradellm.submissions.models import Submission
    from gradellm.submissions.services import next_attempt

    config = config or resolve_config(assignment.tenant, assignment)
    rules = config.policy.resubmission

    used = next_attempt(tenant=assignment.tenant, assignment=assignment, learner=learner) - 1

    if rules.max_attempts is not None and used >= rules.max_attempts:
        return ResubmissionDecision(
            allowed=False,
            reason=(
                f"this assignment allows {rules.max_attempts} attempt(s) and "
                f"{used} have been used"
            ),
            attempts_used=used,
        )

    if not rules.allow_after_release:
        from gradellm.scoring.models import Grade

        released = Grade.objects.filter(
            run__submission__assignment=assignment,
            run__submission__learner=learner,
            released_at__isnull=False,
        ).exists()
        if released:
            return ResubmissionDecision(
                allowed=False,
                reason="a grade for this assignment has already been released",
                attempts_used=used,
            )

    if rules.cooldown_minutes and used:
        latest = (
            Submission.objects.filter(
                tenant=assignment.tenant, assignment=assignment, learner=learner, attempt=used
            )
            .only("external_ref", "created_at", "updated_at")
            .order_by("-updated_at")
            .first()
        )
        received = latest.updated_at if latest.external_ref and used > 1 else latest.created_at
        elapsed = (timezone.now() - received).total_seconds()
        remaining = rules.cooldown_minutes * 60 - elapsed
        if remaining > 0:
            return ResubmissionDecision(
                allowed=False,
                reason=(
                    f"resubmissions are {rules.cooldown_minutes} minute(s) apart; "
                    f"{math.ceil(remaining / 60)} minute(s) remain"
                ),
                attempts_used=used,
                retry_after_s=math.ceil(remaining),
            )

    return ResubmissionDecision(allowed=True, attempts_used=used)


@dataclass(frozen=True, slots=True)
class IntegrityDecision:
    action: str
    similarity: float = 0.0
    reason: str = ""
    matches: list = field(default_factory=list)
    manipulation: bool = False


MANIPULATION_KEYS = (
    "guardrail.prompt_injection",
    "guardrail.verdict_steering",
    "integrity.prompt_injection",
)
AUTHORSHIP_KEYS = ("integrity.ai_authored",)


def integrity_decision(run, config: GradeLLMConfig | None = None) -> IntegrityDecision:
    from gradellm.core.enums import EvidenceKind
    from gradellm.evidence.models import Evidence

    config = config or config_for(run)
    rules = config.policy.integrity

    from django.db.models import Q

    violations = Evidence.objects.filter(run=run, kind=EvidenceKind.VIOLATION)

    manipulation = list(violations.filter(Q(key__in=MANIPULATION_KEYS)))
    if manipulation and rules.manipulation_action != "none":
        detail = manipulation[0]
        return IntegrityDecision(
            action=rules.manipulation_action,
            similarity=0.0,
            reason=(
                "the submission contains text aimed at the grading model rather "
                f"than at the assignment - {detail.summary}"
            ),
            matches=[],
            manipulation=True,
        )

    findings = violations.filter(key__startswith="integrity.").exclude(key__in=AUTHORSHIP_KEYS)

    similarity = 0.0
    matches: list = []
    for finding in findings:
        artifacts = finding.artifacts or {}
        found = artifacts.get("matches") or []
        matches.extend(found)
        if finding.key == "integrity.exact_duplicate":
            similarity = 1.0
        else:
            for match in found:
                similarity = max(similarity, float(match.get("similarity") or 0.0))

    if similarity >= rules.hold_similarity:
        return IntegrityDecision(
            action=rules.action,
            similarity=similarity,
            reason=(
                f"{similarity:.0%} similarity to another submission, at or above this "
                f"tenant's {rules.hold_similarity:.0%} threshold"
            ),
            matches=matches[:20],
        )
    if similarity >= rules.flag_similarity:
        return IntegrityDecision(
            action="flag",
            similarity=similarity,
            reason=f"{similarity:.0%} similarity to another submission",
            matches=matches[:20],
        )
    return IntegrityDecision(action="none", similarity=similarity, matches=matches[:20])


@dataclass(slots=True)
class ReleaseDecision:
    release: bool
    hold_reasons: list[str] = field(default_factory=list)
    release_at: object | None = None
    adjustments: list[dict] = field(default_factory=list)
    integrity: IntegrityDecision | None = None

    def as_dict(self) -> dict:
        return {
            "release": self.release,
            "hold_reasons": self.hold_reasons,
            "release_at": self.release_at.isoformat() if self.release_at else None,
            "adjustments": self.adjustments,
            "integrity": (
                {
                    "action": self.integrity.action,
                    "similarity": round(self.integrity.similarity, 4),
                    "reason": self.integrity.reason,
                    "manipulation": self.integrity.manipulation,
                }
                if self.integrity
                else None
            ),
        }


def release_decision(run, *, now=None) -> ReleaseDecision:
    now = now or timezone.now()
    config = config_for(run)
    policy = config.policy
    grade = getattr(run, "grade", None)

    decision = ReleaseDecision(release=False)
    if grade is None:
        decision.hold_reasons.append("this run produced no grade")
        return decision

    if not flags.is_enabled(flags.AUTO_RELEASE.key, run.tenant):
        decision.hold_reasons.append(
            f"automatic release is disabled fleet-wide ({flags.AUTO_RELEASE.key})"
        )
    if not policy.auto_release:
        decision.hold_reasons.append("this tenant releases grades manually")

    if grade.manual_review_reasons:
        decision.hold_reasons.append("an instructor must release this grade again")
    elif policy.respect_review_flag and grade.needs_human_review:
        reasons = "; ".join(grade.review_reasons or []) or "the aggregator asked for review"
        decision.hold_reasons.append(f"flagged for review: {reasons}")

    if grade.confidence < policy.min_release_confidence:
        decision.hold_reasons.append(
            f"confidence {grade.confidence:.2f} is below this tenant's floor of "
            f"{policy.min_release_confidence:.2f}"
        )

    spread = _max_disagreement(run)
    if spread > policy.max_release_disagreement:
        decision.hold_reasons.append(
            f"judges disagreed by {spread:.2f}, above the {policy.max_release_disagreement:.2f} "
            "this tenant tolerates"
        )

    integrity = integrity_decision(run, config)
    decision.integrity = integrity
    if integrity.action in ("hold", "zero"):
        decision.hold_reasons.append(f"integrity: {integrity.reason}")

    for flag in _open_blocking_flags(run):
        decision.hold_reasons.append(
            f"red flag awaiting review ({flag.category}): {flag.summary}"
        )

    if policy.release_delay_minutes:
        earliest = grade.created_at + timedelta(minutes=policy.release_delay_minutes)
        decision.release_at = earliest
        if now < earliest:
            decision.hold_reasons.append(
                f"held until {earliest.isoformat()} - this tenant keeps a "
                f"{policy.release_delay_minutes} minute window for an instructor to intervene"
            )

    decision.adjustments = _pending_adjustments(run, config, integrity)
    decision.release = not decision.hold_reasons
    return decision


def _open_blocking_flags(run) -> list:
    from gradellm.integrity.services import blocking_flags

    return blocking_flags(run)


def _max_disagreement(run) -> float:
    from gradellm.scoring.models import CriterionScore

    values = CriterionScore.objects.filter(run=run).values_list("disagreement", flat=True)
    return max((value or 0.0 for value in values), default=0.0)


def _pending_adjustments(
    run, config: GradeLLMConfig, integrity: IntegrityDecision
) -> list[dict]:
    grade = run.grade
    adjustments: list[dict] = []

    late = late_assessment(run.submission, config)
    if late.applies and not any(
        (item.get("kind") or item.get("type")) == "late_penalty"
        for item in grade.adjustments or []
    ):
        adjustments.append(
            {
                "kind": "late_penalty",
                "points": -round(grade.max_points * late.penalty_ratio, 4),
                "reason": late.reason,
            }
        )
    if integrity.action == "zero":
        adjustments.append(
            {
                "kind": "integrity",
                "points": -round(grade.total_points, 4),
                "reason": integrity.reason,
            }
        )
    return adjustments


@transaction.atomic
def apply_release(run, *, actor=None, now=None) -> ReleaseDecision:
    from gradellm.scoring.models import Grade

    grade = Grade.objects.select_for_update().filter(run=run).first()
    run.grade = grade
    if grade is not None and grade.released_at is not None:
        return ReleaseDecision(release=True, release_at=grade.released_at)

    now = now or timezone.now()
    decision = release_decision(run, now=now)
    if not decision.release:
        logger.info("policy.release_held", run_id=str(run.id), reasons=decision.hold_reasons)
        record_audit(
            tenant=run.tenant,
            action="policy.release_held",
            actor=actor,
            target=run,
            payload=decision.as_dict(),
        )
        return decision

    total = grade.total_points
    for adjustment in decision.adjustments:
        total = max(0.0, total + adjustment["points"])

    config = config_for(run)
    changed = total != grade.total_points
    if changed:
        below = grade.total_points - grade.interval_low
        above = grade.interval_high - grade.total_points
        radius = max(below, above) if min(below, above) >= 0 else 0.0
        grade.total_points = round(total, 4)
        grade.interval_low = round(max(0.0, total - radius), 2)
        grade.interval_high = round(min(grade.max_points, total + radius), 2)
        grade.percentage = (
            round(100.0 * total / grade.max_points, 2) if grade.max_points else 0.0
        )
        grade.letter = run.rubric.letter_for(
            total / grade.max_points if grade.max_points else 0
        )
        grade.passed = (
            total / grade.max_points >= run.rubric.pass_threshold if grade.max_points else False
        )
        grade.adjustments = list(grade.adjustments or []) + decision.adjustments

    grade.released_at = now
    grade.save(
        update_fields=[
            "total_points",
            "interval_low",
            "interval_high",
            "percentage",
            "letter",
            "passed",
            "adjustments",
            "released_at",
            "updated_at",
        ]
    )

    released_reports = release_feedback(run, config, now, refresh_grade=changed)

    record_audit(
        tenant=run.tenant,
        action="grade.released",
        actor=actor,
        target=run,
        payload={
            **decision.as_dict(),
            "points": grade.total_points,
            "redacted_reports": released_reports,
        },
    )
    logger.info("policy.released", run_id=str(run.id), points=grade.total_points)

    plan = notification_plan(run.tenant, "grade.released", now=now)
    if plan.send_now and plan.connections:
        from gradellm.integrations.delivery import grade_event
        from gradellm.integrations.registry import notify_connectors

        payload = grade_event(run, grade)
        transaction.on_commit(
            lambda: notify_connectors(run.tenant, event="grade.released", payload=payload),
            robust=True,
        )
    return decision


def release_payload(run, config: GradeLLMConfig | None = None) -> dict:
    config = config or config_for(run)
    grade = run.grade
    payload = {
        "run_id": str(run.id),
        "points": grade.total_points,
        "max_points": grade.max_points,
        "learner": learner_label(config, run.submission.learner),
    }
    if config.privacy.share_evidence_with_learner:
        from gradellm.evidence.models import Evidence

        payload["evidence"] = [
            {"key": item.key, "summary": redact(item.display_summary, config)}
            for item in Evidence.objects.filter(run=run)
            .exclude(modality=Modality.HUMAN)
            .exclude(summary="")[:50]
        ]
    return payload


def learner_citations(citations, config: GradeLLMConfig) -> list[dict]:
    if not config.privacy.share_evidence_with_learner:
        return []
    public = [
        citation
        for citation in citations
        if isinstance(citation, dict) and citation.get("modality") != Modality.HUMAN
    ]
    if config.privacy.redact_pii_in_feedback:
        return _redact_structure(public, config)
    return public


def release_feedback(run, config: GradeLLMConfig, now, *, refresh_grade: bool = False) -> int:
    from gradellm.feedback.generator import report_with_grade
    from gradellm.feedback.models import FeedbackItem, FeedbackReport

    reports = list(FeedbackReport.objects.filter(run=run))
    if refresh_grade:
        for report in reports:
            report.summary, report.body = report_with_grade(run, report.body)
    if config.privacy.redact_pii_in_feedback:
        for report in reports:
            report.summary = redact(report.summary, config)
            report.body = _redact_structure(report.body, config)
        for item in FeedbackItem.objects.filter(run=run):
            redacted = redact(item.body, config)
            if redacted != item.body:
                item.body = redacted
                item.save(update_fields=["body", "updated_at"])

    for report in reports:
        report.released_at = now
        report.save(update_fields=["summary", "body", "released_at", "updated_at"])
    return len(reports)


def redact(text: str, config: GradeLLMConfig) -> str:
    if not text or not config.privacy.redact_pii_in_feedback:
        return text
    result = text
    for pattern, replacement in _PII_PATTERNS:
        result = re.sub(pattern, replacement, result)
    for pattern in config.privacy.extra_pii_patterns:
        result = re.sub(pattern, "[redacted]", result)
    return result


def _redact_structure(value, config: GradeLLMConfig):
    if isinstance(value, str):
        return redact(value, config)
    if isinstance(value, dict):
        return {key: _redact_structure(item, config) for key, item in value.items()}
    if isinstance(value, list):
        return [_redact_structure(item, config) for item in value]
    return value


def learner_label(config: GradeLLMConfig, learner) -> str:
    if learner is None:
        return "unknown"
    if not config.privacy.anonymise_learner_names:
        return learner.display_name
    from gradellm.core.hashing import short_hash

    return f"Learner {short_hash(str(learner.id), 8)}"


ESCALATION_SEVERITY: dict[str, str] = {
    "integrity": Severity.HIGH,
    "no_grade": Severity.HIGH,
    "worker_failure": Severity.MEDIUM,
    "low_confidence": Severity.LOW,
}


@dataclass(frozen=True, slots=True)
class Escalation:
    kind: str
    message: str

    @property
    def severity(self) -> str:
        return ESCALATION_SEVERITY.get(self.kind, Severity.LOW)


def escalations(run) -> list[Escalation]:
    config = config_for(run)
    policy = config.policy
    grade = getattr(run, "grade", None)
    found: list[Escalation] = []

    if grade is None:
        return [Escalation("no_grade", "this run produced no grade")]

    if grade.confidence < policy.escalate_below_confidence:
        found.append(
            Escalation(
                "low_confidence",
                f"confidence {grade.confidence:.2f} is below this tenant's escalation "
                f"threshold of {policy.escalate_below_confidence:.2f}",
            )
        )

    if policy.escalate_on_worker_failure:
        from gradellm.core.enums import StepStatus

        failed = list(
            run.steps.filter(status=StepStatus.FAILED).values_list("worker", flat=True)
        )
        if failed:
            found.append(
                Escalation(
                    "worker_failure",
                    f"{len(failed)} step(s) failed: {', '.join(sorted(set(failed))[:5])}",
                )
            )

    integrity = integrity_decision(run, config)
    if integrity.action != "none" and config.policy.integrity.notify_instructor:
        found.append(Escalation("integrity", f"integrity: {integrity.reason}"))

    return found


def escalation_reasons(run) -> list[str]:
    return [escalation.message for escalation in escalations(run)]


def escalation_severity(run) -> str:
    found = escalations(run)
    if not found:
        return ""
    return max(found, key=lambda e: SEVERITY_WEIGHT.get(e.severity, 0.0)).severity


@dataclass(frozen=True, slots=True)
class NotificationPlan:
    event: str
    send_now: bool
    connections: list
    recipients: list[str]
    deferred_until: object | None = None
    reason: str = ""

    def as_dict(self) -> dict:
        return {
            "event": self.event,
            "send_now": self.send_now,
            "connections": [c.label for c in self.connections],
            "recipients": self.recipients,
            "deferred_until": self.deferred_until.isoformat() if self.deferred_until else None,
            "reason": self.reason,
        }


def notification_plan(tenant, event: str, *, severity: str = "", now=None) -> NotificationPlan:
    from gradellm.integrations.models import Connection

    now = now or timezone.now()
    config = resolve_config(tenant)
    integrations = config.integrations
    notifications = config.notifications

    if event not in integrations.notify_events:
        return NotificationPlan(
            event=event,
            send_now=False,
            connections=[],
            recipients=[],
            reason=f"this tenant does not subscribe to {event}",
        )

    if severity and SEVERITY_WEIGHT.get(severity, 0.0) < SEVERITY_WEIGHT.get(
        notifications.min_severity, 0.0
    ):
        return NotificationPlan(
            event=event,
            send_now=False,
            connections=[],
            recipients=[],
            reason=(
                f"{severity} is below the {notifications.min_severity} this tenant "
                "asked to hear about"
            ),
        )

    allowed = set(integrations.allowed_connectors)
    connections = [
        connection
        for connection in Connection.objects.filter(tenant=tenant, is_active=True)
        if event in (connection.subscribed_events or [])
        and (not allowed or connection.connector in allowed)
    ]

    deferred_until = _quiet_until(notifications, now)
    if deferred_until is not None:
        return NotificationPlan(
            event=event,
            send_now=False,
            connections=connections,
            recipients=list(notifications.escalation_recipients),
            deferred_until=deferred_until,
            reason="inside this tenant's quiet hours",
        )

    return NotificationPlan(
        event=event,
        send_now=True,
        connections=connections,
        recipients=list(notifications.escalation_recipients),
    )


def _quiet_until(notifications, now):
    start, end = notifications.quiet_hours_start, notifications.quiet_hours_end
    if start is None or end is None or not notifications.defer_in_quiet_hours:
        return None

    hour = now.hour
    inside = start <= hour < end if start < end else (hour >= start or hour < end)
    if not inside:
        return None

    resume = now.replace(hour=end, minute=0, second=0, microsecond=0)
    if resume <= now:
        resume += timedelta(days=1)
    return resume
