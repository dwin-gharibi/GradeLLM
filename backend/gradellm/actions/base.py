from __future__ import annotations

from gradellm.core.enums import EvidenceKind, Modality, RunStatus, Severity
from gradellm.evidence.models import Evidence

IN_FLIGHT: frozenset[str] = frozenset(
    {
        RunStatus.PENDING,
        RunStatus.DETECTING,
        RunStatus.RUNNING,
        RunStatus.AGGREGATING,
    }
)

GRADED: frozenset[str] = frozenset({RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW})

MIN_REASON_LENGTH = 8

HUMAN_PRODUCER = "human.review"
HUMAN_PRODUCER_VERSION = "1.0.0"


class ActionRefused(Exception):
    def __init__(self, detail: str, *, status_code: int = 409) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


def actor_label(actor) -> str:
    if actor is None:
        return "unknown"
    username = getattr(actor, "get_username", None)
    if callable(username):
        return str(username())
    return str(actor)


def require_reason(reason: str | None, *, what: str) -> str:
    text = (reason or "").strip()
    if len(text) < MIN_REASON_LENGTH:
        raise ActionRefused(
            f"{what} needs a written reason of at least {MIN_REASON_LENGTH} characters. "
            "It is stored with the grade and is what an appeal will be answered from.",
            status_code=400,
        )
    return text


def record_human_evidence(
    *,
    run,
    action: str,
    actor,
    reason: str,
    summary: str,
    criterion=None,
    detail: dict | None = None,
) -> Evidence:
    return Evidence.objects.create(
        tenant=run.tenant,
        run=run,
        criterion=criterion,
        kind=EvidenceKind.ANNOTATION,
        modality=Modality.HUMAN,
        severity=Severity.INFO,
        key=f"review.{action}",
        summary=summary,
        value={
            "action": action,
            "actor": actor_label(actor),
            "reason": reason,
            **(detail or {}),
        },
        confidence=1.0,
        weight=0.0,
        producer=HUMAN_PRODUCER,
        producer_version=HUMAN_PRODUCER_VERSION,
    )
