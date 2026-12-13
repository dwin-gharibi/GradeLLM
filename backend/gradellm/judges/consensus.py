from __future__ import annotations

import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from decimal import Decimal

import structlog
from django.db import connections

from gradellm.core.enums import VotingStrategy
from gradellm.core.exceptions import JudgeError, TransientError
from gradellm.judges.base import BaseJudge, JudgeRequest, JudgeVerdict
from gradellm.observability import metrics

logger = structlog.get_logger(__name__)

MAX_PARALLEL_JUDGES = 4


@dataclass(slots=True)
class ConsensusResult:
    score: float
    max_score: float
    confidence: float
    disagreement: float
    verdicts: list[JudgeVerdict] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    refusals: list[str] = field(default_factory=list)
    strategy: str = VotingStrategy.WEIGHTED
    total_cost_usd: Decimal = Decimal("0")
    total_tokens: int = 0

    @property
    def ratio(self) -> float:
        return self.score / self.max_score if self.max_score else 0.0

    @property
    def is_contested(self) -> bool:
        return self.disagreement > 0.2 or len(self.verdicts) < 2

    def breakdown(self) -> list[dict]:
        return [
            {
                "judge": verdict.model or "unknown",
                "score": round(verdict.score, 2),
                "ratio": round(verdict.ratio, 4),
                "confidence": round(verdict.confidence, 3),
                "reasoning": verdict.reasoning[:400],
                "citations": verdict.citations[:10],
            }
            for verdict in self.verdicts
        ]


def _timed(judge, request) -> tuple:
    started = time.perf_counter()
    try:
        verdict = judge.judge(request)
    except Exception as exc:
        return None, exc, time.perf_counter() - started
    finally:
        connections.close_all()
    return verdict, None, time.perf_counter() - started


@dataclass(slots=True)
class JudgeOutcome:
    verdict: JudgeVerdict | None = None
    failure: str = ""
    refusal: str = ""


def run_judges(
    calls: list[tuple[BaseJudge, JudgeRequest]], *, meter=None, parallelism=MAX_PARALLEL_JUDGES
) -> list[JudgeOutcome]:
    outcomes = [JudgeOutcome() for _ in calls]
    admitted = []
    for (judge, request), outcome in zip(calls, outcomes, strict=True):
        if meter is not None:
            decision = meter.guard(judge.name)
            if not decision.allowed:
                metrics.judge_requests.labels(judge=judge.name, outcome="refused").inc()
                outcome.refusal = f"{judge.name}: {decision.reason}"
                logger.info("consensus.judge_refused", judge=judge.name, code=decision.code)
                continue
        admitted.append((judge, request, outcome))

    if not admitted:
        return outcomes
    with ThreadPoolExecutor(
        max_workers=min(len(admitted), MAX_PARALLEL_JUDGES, parallelism)
    ) as pool:
        futures = {
            pool.submit(_timed, judge, request): (judge, outcome)
            for judge, request, outcome in admitted
        }
        for future in as_completed(futures):
            judge, outcome = futures[future]
            verdict, error, elapsed = future.result()
            metrics.judge_latency.labels(judge=judge.name).observe(elapsed)
            try:
                if error is not None:
                    raise error
                metrics.judge_requests.labels(judge=judge.name, outcome="ok").inc()
                metrics.judge_cost.labels(judge=judge.name).inc(float(verdict.cost_usd))
                metrics.judge_tokens.labels(judge=judge.name).inc(verdict.tokens_used)
                if meter is not None:
                    meter.record(judge.name, verdict=verdict, latency_s=elapsed)
                outcome.verdict = verdict
            except JudgeError as exc:
                metrics.judge_requests.labels(judge=judge.name, outcome="error").inc()
                _record_failure(meter, judge, "error", elapsed)
                outcome.failure = f"{judge.name}: {exc}"
                logger.warning("consensus.judge_failed", judge=judge.name, error=str(exc))
            except TransientError as exc:
                metrics.judge_requests.labels(judge=judge.name, outcome="unavailable").inc()
                _record_failure(meter, judge, "unavailable", elapsed)
                outcome.failure = f"{judge.name}: {exc}"
                logger.warning(
                    "consensus.judge_unavailable",
                    judge=judge.name,
                    error=str(exc),
                    reason=type(exc).__name__,
                )
            except Exception as exc:
                metrics.judge_requests.labels(judge=judge.name, outcome="crash").inc()
                _record_failure(meter, judge, "error", elapsed)
                outcome.failure = f"{judge.name}: {type(exc).__name__}: {exc}"
                logger.exception("consensus.judge_crashed", judge=judge.name)

    return outcomes


def run_panel(
    judges: list[BaseJudge],
    request: JudgeRequest,
    *,
    strategy: str = VotingStrategy.WEIGHTED,
    reliability: dict[str, float] | None = None,
    meter=None,
    parallelism=MAX_PARALLEL_JUDGES,
) -> ConsensusResult:
    started = time.perf_counter()
    outcomes = run_judges(
        [(judge, request) for judge in judges], meter=meter, parallelism=parallelism
    )
    verdicts = [item.verdict for item in outcomes if item.verdict is not None]
    failures = [item.failure for item in outcomes if item.failure]
    refusals = [item.refusal for item in outcomes if item.refusal]

    if not verdicts:
        return ConsensusResult(
            score=0.0,
            max_score=request.max_score,
            confidence=0.0,
            disagreement=0.0,
            failures=failures,
            refusals=refusals,
            strategy=strategy,
        )

    ratios = [verdict.ratio for verdict in verdicts]
    weights = _weights_for(verdicts, strategy=strategy, reliability=reliability or {})
    if strategy == "min":
        consensus_ratio = min(ratios)
    elif strategy == "max":
        consensus_ratio = max(ratios)
    else:
        consensus_ratio = _combine(ratios, weights, strategy)
    disagreement = statistics.pstdev(ratios) if len(ratios) > 1 else 0.0

    self_confidence = _combine([v.confidence for v in verdicts], weights, strategy)
    agreement_factor = max(0.0, 1.0 - disagreement * 2.0)
    panel_factor = min(1.0, 0.6 + 0.2 * len(verdicts))
    confidence = max(0.0, min(1.0, self_confidence * agreement_factor * panel_factor))

    result = ConsensusResult(
        score=round(consensus_ratio * request.max_score, 4),
        max_score=request.max_score,
        confidence=round(confidence, 4),
        disagreement=round(disagreement, 4),
        verdicts=verdicts,
        failures=failures,
        refusals=refusals,
        strategy=strategy,
        total_cost_usd=sum((v.cost_usd for v in verdicts), Decimal("0")),
        total_tokens=sum(v.tokens_used for v in verdicts),
    )
    if len(verdicts) > 1:
        metrics.judge_disagreement.observe(result.disagreement)

    logger.info(
        "consensus.done",
        criterion=request.criterion_key,
        judges=len(verdicts),
        failed=len(failures),
        score=result.score,
        spread=result.disagreement,
        elapsed_s=round(time.perf_counter() - started, 3),
    )
    return result


def _record_failure(meter, judge, outcome: str, elapsed: float) -> None:
    if meter is None:
        return

    from gradellm.spend.models import CallOutcome

    try:
        meter.record_failure(judge.name, outcome=CallOutcome(outcome), latency_s=elapsed)
    except Exception:  # pragma: no cover
        logger.warning("consensus.spend_record_failed", judge=judge.name)


def _weights_for(
    verdicts: list[JudgeVerdict], *, strategy: str, reliability: dict[str, float]
) -> list[float]:
    if strategy == VotingStrategy.CONFIDENCE_WEIGHTED:
        return [max(1e-6, v.confidence) for v in verdicts]
    if strategy == VotingStrategy.WEIGHTED:
        return [max(1e-6, v.confidence * reliability.get(v.model, 0.7)) for v in verdicts]
    return [1.0] * len(verdicts)


def _combine(values: list[float], weights: list[float], strategy: str) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]

    if strategy == VotingStrategy.MEDIAN:
        return statistics.median(values)
    if strategy == VotingStrategy.MEAN:
        return statistics.fmean(values)
    if strategy == VotingStrategy.TRIMMED_MEAN and len(values) >= 3:
        return statistics.fmean(sorted(values)[1:-1])
    if strategy == VotingStrategy.MAJORITY:
        buckets = [round(value * 10) for value in values]
        try:
            return statistics.mode(buckets) / 10
        except statistics.StatisticsError:
            return statistics.median(values)

    total = sum(weights)
    if total <= 0:
        return statistics.fmean(values)
    return sum(value * weight for value, weight in zip(values, weights, strict=False)) / total


def merge_feedback(result: ConsensusResult, *, limit: int = 5) -> dict[str, list[str]]:
    merged: dict[str, list[str]] = {}
    for field_name in ("strengths", "weaknesses", "suggestions"):
        counts: dict[str, int] = {}
        originals: dict[str, str] = {}
        for verdict in result.verdicts:
            seen_in_this_verdict: set[str] = set()
            for item in getattr(verdict, field_name):
                key = _normalise(item)
                if not key or key in seen_in_this_verdict:
                    continue
                seen_in_this_verdict.add(key)
                counts[key] = counts.get(key, 0) + 1
                originals.setdefault(key, item)
        ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
        merged[field_name] = [originals[key] for key, _ in ranked[:limit]]
    return merged


def _normalise(text: str) -> str:
    return " ".join(sorted(text.lower().split()))[:160]
