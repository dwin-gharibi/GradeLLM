from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import uuid4

import structlog
from django.conf import settings

from gradellm.core.exceptions import ConfigurationError
from gradellm.judges.base import JudgeRequest, judge_registry, resolve_judges
from gradellm.judges.consensus import ConsensusResult, run_panel
from gradellm.media.attachments import MediaAttachment, accepts_media

logger = structlog.get_logger(__name__)

MAX_EXCERPTS = 40
MAX_CONTENT_BYTES = 200_000
MAX_FACTS = 60


@dataclass(slots=True)
class AdHocRequest:
    criterion: str
    excerpts: list[dict] = field(default_factory=list)
    facts: list[dict] = field(default_factory=list)
    title: str = ""
    key: str = "criterion"
    max_score: float = 10.0
    guidance: str = ""
    anchors: list[dict] = field(default_factory=list)
    instructions: str = ""
    mode: str = "balanced"
    judges: list[str] = field(default_factory=list)
    strategy: str = "weighted"
    seed: int = 0
    media: list[MediaAttachment] = field(default_factory=list)
    refresh: bool = False


@dataclass(slots=True)
class AdHocResult:
    consensus: ConsensusResult
    selected: list[str]
    unavailable: list[str]
    guardrail_findings: list[dict] = field(default_factory=list)
    blocked: bool = False


def _total_bytes(excerpts: list[dict]) -> int:
    return sum(len(str(item.get("content") or "").encode("utf-8")) for item in excerpts)


def validate(request: AdHocRequest) -> None:
    if not request.criterion.strip():
        raise ConfigurationError("a criterion is required - say what is being judged")
    if not request.excerpts and not request.facts and not request.media:
        raise ConfigurationError(
            "nothing to judge: pass content, or facts established about something "
            "a judge cannot read directly"
        )
    if len(request.excerpts) > MAX_EXCERPTS:
        raise ConfigurationError(
            f"{len(request.excerpts)} excerpts is more than {MAX_EXCERPTS}. "
            "Judging is per-call; split the work or grade a submission instead."
        )
    size = _total_bytes(request.excerpts)
    if size > MAX_CONTENT_BYTES:
        raise ConfigurationError(
            f"{size} bytes of content exceeds the {MAX_CONTENT_BYTES} byte ceiling. "
            "A model cannot attend to that much at once, and a truncated judgement "
            "that does not say it was truncated is worse than a refusal."
        )
    if len(request.facts) > MAX_FACTS:
        raise ConfigurationError(f"at most {MAX_FACTS} facts")
    if request.max_score <= 0:
        raise ConfigurationError("max_score must be positive")


def _guard(
    excerpts: list[dict], *, tenant_slug: str, criterion_key: str
) -> tuple[list[dict], list[dict], bool]:
    from gradellm.guardrails.base import GuardrailContext, run_pre_call

    context = GuardrailContext(tenant_slug=tenant_slug, run_id="", criterion_key=criterion_key)
    guarded: list[dict] = []
    findings: list[dict] = []
    blocked = False

    for excerpt in excerpts:
        body = str(excerpt.get("content") or "")
        report = run_pre_call(body, context)
        for finding in report.findings:
            findings.append(
                {
                    "guardrail": finding.guardrail,
                    "kind": finding.kind,
                    "severity": getattr(finding, "severity", ""),
                    "path": str(excerpt.get("path") or ""),
                    "detail": getattr(finding, "detail", ""),
                }
            )
        blocked = blocked or report.blocking is not None
        guarded.append({**excerpt, "content": report.text})

    return guarded, findings, blocked


def default_panel(tenant) -> list[str]:
    from gradellm.configuration.resolution import resolve_config

    config = resolve_config(tenant).judges
    return config.panel[: config.max_panel_size]


def judge(request: AdHocRequest, *, tenant=None, meter=None) -> AdHocResult:
    validate(request)

    requested = request.judges or (
        default_panel(tenant) if tenant else settings.GRADELLM.get("DEFAULT_JUDGES") or []
    )
    selection = resolve_judges(requested)
    judges = [judge_registry.get(name) for name in selection.selected]
    if request.media:
        for member in judges[:]:
            if not accepts_media(member, request.media):
                selection.unavailable.append(member.name)
                judges.remove(member)
        selection.selected[:] = [member.name for member in judges]
        if not judges:
            raise ConfigurationError(
                "Choose an available multimedia judge for these attachments, "
                "or replace them with a transcript or text description."
            )
    if not judges:
        raise ConfigurationError(
            "No requested judge is available. Check provider credentials or select "
            "another judge before retrying."
        )

    excerpts, findings, blocked = _guard(
        request.excerpts,
        tenant_slug=getattr(tenant, "slug", ""),
        criterion_key=request.key,
    )
    if blocked:
        return AdHocResult(
            consensus=ConsensusResult(
                score=0.0, max_score=request.max_score, confidence=0.0, disagreement=0.0
            ),
            selected=selection.selected,
            unavailable=list(selection.unavailable),
            guardrail_findings=findings,
            blocked=True,
        )

    payload = JudgeRequest(
        criterion_key=request.key,
        criterion_title=request.title or request.key.replace("_", " ").title(),
        criterion_description=request.criterion,
        max_score=float(request.max_score),
        guidance=request.guidance,
        anchors=request.anchors,
        mode=request.mode,
        instructions=request.instructions,
        excerpts=excerpts,
        media=request.media,
        facts=request.facts,
        seed=request.seed,
        tenant_slug=getattr(tenant, "slug", ""),
        run_id="",
        cache_salt=uuid4().hex if request.refresh else "",
    )

    consensus = run_panel(judges, payload, strategy=request.strategy, meter=meter)

    logger.info(
        "judge.adhoc",
        tenant=getattr(tenant, "slug", ""),
        judges=selection.selected,
        excerpts=len(excerpts),
        score=consensus.score,
        disagreement=consensus.disagreement,
        cost_usd=str(consensus.total_cost_usd),
    )

    return AdHocResult(
        consensus=consensus,
        selected=selection.selected,
        unavailable=list(selection.unavailable),
        guardrail_findings=findings,
    )


def serialise(result: AdHocResult) -> dict[str, Any]:
    consensus = result.consensus
    return {
        "score": round(consensus.score, 4),
        "max_score": consensus.max_score,
        "ratio": round(consensus.ratio, 4),
        "confidence": round(consensus.confidence, 4),
        "disagreement": round(consensus.disagreement, 4),
        "strategy": consensus.strategy,
        "blocked": result.blocked,
        "panel": {
            "used": result.selected,
            "unavailable": result.unavailable,
            "failed": list(consensus.failures),
            "refused": list(consensus.refusals),
        },
        "verdicts": [
            {
                "judge": verdict.model,
                "score": round(verdict.score, 4),
                "max_score": verdict.max_score,
                "confidence": round(verdict.confidence, 4),
                "reasoning": verdict.reasoning,
                "strengths": list(verdict.strengths),
                "weaknesses": list(verdict.weaknesses),
                "citations": list(verdict.citations),
                "tokens_used": verdict.tokens_used,
                "cost_usd": float(verdict.cost_usd or 0),
                "from_cache": verdict.from_cache,
            }
            for verdict in consensus.verdicts
        ],
        "guardrails": result.guardrail_findings,
        "cost_usd": float(consensus.total_cost_usd or Decimal("0")),
        "tokens_used": consensus.total_tokens,
    }


__all__ = ["AdHocRequest", "AdHocResult", "judge", "serialise", "validate"]
