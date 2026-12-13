from __future__ import annotations

import structlog
from django.db import transaction
from django.utils import timezone

from gradellm.core.enums import EvidenceKind, Severity
from gradellm.integrity.models import FlagCategory, FlagState, ReviewFlag

logger = structlog.get_logger(__name__)

CATEGORY_BY_KEY: dict[str, str] = {
    "integrity.ai_authored": FlagCategory.AI_AUTHORSHIP,
    "integrity.exact_duplicate": FlagCategory.PLAGIARISM,
    "integrity.high_similarity": FlagCategory.PLAGIARISM,
    "integrity.fingerprint_overlap": FlagCategory.PLAGIARISM,
    "integrity.token_overlap": FlagCategory.PLAGIARISM,
    "integrity.prompt_injection": FlagCategory.MANIPULATION,
    "guardrail.prompt_injection": FlagCategory.MANIPULATION,
    "guardrail.verdict_steering": FlagCategory.MANIPULATION,
    "sandbox.network_attempt": FlagCategory.SANDBOX,
    "sandbox.escape_attempt": FlagCategory.SANDBOX,
}

BLOCKING_CATEGORIES = frozenset(
    {FlagCategory.AI_AUTHORSHIP, FlagCategory.PLAGIARISM, FlagCategory.MANIPULATION}
)

SEVERITY_SCORE: dict[str, float] = {
    Severity.INFO: 0.1,
    Severity.LOW: 0.3,
    Severity.MEDIUM: 0.6,
    Severity.HIGH: 0.85,
    Severity.CRITICAL: 1.0,
}


def _score_of(finding) -> float:
    artifacts = finding.artifacts or {}
    for key in ("score", "similarity"):
        if key in artifacts:
            try:
                return max(0.0, min(1.0, float(artifacts[key])))
            except (TypeError, ValueError):
                pass
    matches = artifacts.get("matches") or []
    if matches:
        best = max(
            (float(m.get("similarity") or 0.0) for m in matches if isinstance(m, dict)),
            default=0.0,
        )
        if best:
            return max(0.0, min(1.0, best))
    return SEVERITY_SCORE.get(finding.severity, 0.5)


def _signals_of(finding) -> list[dict]:
    artifacts = finding.artifacts or {}
    files = artifacts.get("files") or []
    if files:
        return files[:20]
    matches = artifacts.get("matches") or []
    if matches:
        return matches[:20]
    findings = artifacts.get("findings") or []
    return findings[:20]


@transaction.atomic
def raise_flags(run) -> list[ReviewFlag]:
    from gradellm.evidence.models import Evidence

    findings = Evidence.objects.filter(
        run=run, kind=EvidenceKind.VIOLATION, key__in=tuple(CATEGORY_BY_KEY)
    ).order_by("key")

    raised: list[ReviewFlag] = []
    for finding in findings:
        category = CATEGORY_BY_KEY[finding.key]
        locator = finding.locator or {}
        flag, created = ReviewFlag.objects.get_or_create(
            run=run,
            key=finding.key,
            locator=locator,
            defaults={
                "tenant": run.tenant,
                "submission": run.submission,
                "category": category,
                "score": _score_of(finding),
                "severity": finding.severity,
                "summary": finding.summary,
                "signals": _signals_of(finding),
                "blocks_release": category in BLOCKING_CATEGORIES,
            },
        )
        if created:
            raised.append(flag)

    if raised:
        logger.info(
            "integrity.flags_raised",
            run_id=str(run.id),
            flags=[f"{f.category}:{f.key}" for f in raised],
        )
    return raised


def open_flags(run) -> list[ReviewFlag]:
    return list(run.review_flags.filter(state=FlagState.OPEN))


def blocking_flags(run) -> list[ReviewFlag]:
    return list(run.review_flags.filter(state=FlagState.OPEN, blocks_release=True))


@transaction.atomic
def resolve_flag(*, flag: ReviewFlag, state: str, actor=None, note: str = "") -> ReviewFlag:
    if state not in {FlagState.UPHELD, FlagState.CLEARED, FlagState.DISMISSED}:
        raise ValueError(
            f"{state!r} is not a resolution. Use one of: upheld, cleared, dismissed."
        )
    flag.state = state
    flag.reviewer = actor if getattr(actor, "pk", None) else None
    flag.reviewed_at = timezone.now()
    flag.resolution_note = note
    flag.save(
        update_fields=["state", "reviewer", "reviewed_at", "resolution_note", "updated_at"]
    )

    from gradellm.tenancy.services import record_audit

    record_audit(
        tenant=flag.tenant,
        action="integrity.flag_resolved",
        actor=actor,
        target=flag.run,
        payload={
            "flag_id": str(flag.id),
            "category": flag.category,
            "key": flag.key,
            "state": state,
            "note": note,
        },
    )
    return flag
