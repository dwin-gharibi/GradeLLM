from __future__ import annotations

import math
import statistics
from dataclasses import dataclass, field

import structlog
from django.db import transaction

from gradellm.core.enums import EvidenceKind, Modality, VotingStrategy
from gradellm.evidence.models import Evidence
from gradellm.scoring.calibration import (
    confidence_for_criterion,
    judge_reliability_multiplier,
)
from gradellm.scoring.models import CriterionScore, Grade

logger = structlog.get_logger(__name__)

DETERMINISTIC = frozenset({Modality.RULE, Modality.EXECUTION, Modality.STATIC})


@dataclass
class ModalityResult:
    modality: str
    ratio: float
    weight: float
    evidence_count: int
    disagreement: float = 0.0
    detail: dict = field(default_factory=dict)


@dataclass
class CriterionResult:
    criterion_key: str
    ratio: float
    points: float
    max_points: float
    confidence: float
    interval: float
    disagreement: float
    penalty: float
    bonus: float
    breakdown: dict
    evidence_ids: list[str]
    needs_review: bool
    review_reason: str


@dataclass
class RunResult:
    total_score: float
    max_points: float
    percentage: float
    letter: str
    passed: bool
    confidence: float
    interval_low: float
    interval_high: float
    needs_human_review: bool
    review_reasons: list[str]
    adjustments: list[dict]
    criteria: list[CriterionResult]


def _reduce_metrics(items: list[Evidence]) -> tuple[float, dict]:
    scored = [e for e in items if e.normalized_value is not None and e.effective_weight > 0]
    if any(e.producer == "sandbox.tests" and e.key == "tests.pass_ratio" for e in scored):
        scored = [
            e
            for e in scored
            if not (
                e.producer == "sandbox.tests"
                and e.key in {"tests.all_passed", "tests.failures"}
            )
        ]
    if not scored:
        return 0.0, {"scored": 0, "informational": len(items)}
    total_weight = sum(e.effective_weight for e in scored)
    ratio = sum(e.normalized_value * e.effective_weight for e in scored) / total_weight
    return ratio, {
        "scored": len(scored),
        "informational": len(items) - len(scored),
        "values": {e.key: e.normalized_value for e in scored[:20]},
    }


def _reduce_rules(items: list[Evidence]) -> tuple[float, dict]:
    satisfactions = [e for e in items if e.kind == EvidenceKind.SATISFACTION]
    violations = [e for e in items if e.kind == EvidenceKind.VIOLATION]
    if not satisfactions and not violations:
        return 0.0, {"checked": 0}

    satisfied_weight = sum(e.effective_weight for e in satisfactions)
    violated_weight = sum(e.effective_weight for e in violations)
    possible = satisfied_weight + violated_weight
    if not possible:
        return 0.0, {"checked": len(items)}
    lost = sum(e.effective_weight * max(e.severity_weight, 0.2) for e in violations)
    ratio = max(0.0, min(1.0, (possible - lost) / possible))
    return ratio, {
        "satisfied": len(satisfactions),
        "violated": len(violations),
        "severity_loss": round(lost, 4),
        "top_violations": [
            e.display_summary for e in sorted(violations, key=lambda x: -x.severity_weight)[:5]
        ],
    }


def _reduce_judgments(
    items: list[Evidence], *, strategy: str, tenant, criterion_key: str
) -> tuple[float, float, dict]:
    scored = [e for e in items if e.normalized_value is not None]
    if not scored:
        return 0.0, 0.0, {"judges": 0}

    values = [e.normalized_value for e in scored]
    weights = []
    for e in scored:
        judge_name = e.judge or (e.value or {}).get("judge") or e.producer
        reliability = judge_reliability_multiplier(
            tenant=tenant, judge=judge_name, criterion_key=criterion_key
        )
        weights.append(max(1e-6, e.confidence * reliability * max(e.weight, 0.0)))

    disagreement = statistics.pstdev(values) if len(values) > 1 else 0.0
    ratio = _vote(values, weights, strategy)

    detail = {
        "judges": len(scored),
        "strategy": strategy,
        "scores": [
            {
                "judge": e.judge or (e.value or {}).get("judge") or e.producer,
                "normalized": round(e.normalized_value, 4),
                "confidence": round(e.confidence, 3),
                "weight": round(w, 4),
            }
            for e, w in zip(scored, weights, strict=False)
        ],
        "spread": round(disagreement, 4),
    }
    return ratio, disagreement, detail


def _vote(values: list[float], weights: list[float], strategy: str) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]

    if strategy == VotingStrategy.MEAN:
        return statistics.fmean(values)
    if strategy == VotingStrategy.MEDIAN:
        return statistics.median(values)
    if strategy == VotingStrategy.TRIMMED_MEAN and len(values) >= 3:
        ordered = sorted(values)
        return statistics.fmean(ordered[1:-1])
    if strategy == VotingStrategy.MAJORITY:
        buckets = [round(v * 10) for v in values]
        try:
            return statistics.mode(buckets) / 10
        except statistics.StatisticsError:
            return statistics.median(values)
    total = sum(weights)
    if total <= 0:
        return statistics.fmean(values)
    return sum(v * w for v, w in zip(values, weights, strict=False)) / total


def aggregate_criterion(*, run, criterion, evidence: list[Evidence]) -> CriterionResult:
    tenant = run.tenant
    relevant = [e for e in evidence if e.superseded_by_id is None]
    scoring_evidence = [
        e
        for e in relevant
        if e.kind not in (EvidenceKind.ERROR, EvidenceKind.ARTIFACT, EvidenceKind.ANNOTATION)
        and (
            e.producer != "tests.defined"
            or (
                e.key.startswith("tests.defined.pass_ratio.")
                and e.normalized_value is not None
                and e.effective_weight > 0
            )
        )
    ]
    errors = [e for e in relevant if e.kind == EvidenceKind.ERROR]

    by_modality: dict[str, list[Evidence]] = {}
    for item in scoring_evidence:
        by_modality.setdefault(item.modality, []).append(item)

    configured = criterion.resolved_modality_weights()
    results: list[ModalityResult] = []
    disagreement = 0.0

    for modality, items in by_modality.items():
        weight = configured.get(modality, 0.0)
        if weight <= 0:
            continue

        if modality == Modality.JUDGE:
            ratio, spread, detail = _reduce_judgments(
                items,
                strategy=run.rubric.voting_strategy,
                tenant=tenant,
                criterion_key=criterion.key,
            )
            disagreement = max(disagreement, spread)
        elif modality in (Modality.RULE, Modality.HUMAN):
            ratio, detail = _reduce_rules(items)
            spread = 0.0
        else:
            ratio, detail = _reduce_metrics(items)
            if modality == Modality.EXECUTION and not detail["scored"]:
                continue
            spread = 0.0

        results.append(
            ModalityResult(
                modality=modality,
                ratio=ratio,
                weight=weight,
                evidence_count=len(items),
                disagreement=spread,
                detail=detail,
            )
        )

    active_weight = sum(r.weight for r in results)
    if active_weight > 0:
        ratio = sum(r.ratio * r.weight for r in results) / active_weight
    else:
        ratio = 0.0

    penalty, bonus, blocked = _apply_checks(criterion, relevant)
    max_points = float(criterion.weight)
    points = max(0.0, min(max_points, ratio * max_points) - penalty + bonus)
    if blocked:
        points = 0.0
        ratio = 0.0

    judge_panel_size = next(
        (int(r.detail.get("judges", 0)) for r in results if r.modality == Modality.JUDGE),
        0,
    )

    confidence, review_reason = confidence_for_criterion(
        modality_results=[(r.modality, r.weight, r.evidence_count) for r in results],
        evidence_count=len(scoring_evidence),
        error_count=len(errors),
        disagreement=disagreement,
        deterministic_only=bool(results) and all(r.modality in DETERMINISTIC for r in results),
        intended_weights=configured,
        judge_panel_size=judge_panel_size,
    )

    needs_review = (
        confidence < run.rubric.review_confidence_threshold
        or disagreement > run.rubric.review_disagreement_threshold
    )
    if criterion.is_optional and not results:
        needs_review = False
        review_reason = ""
    elif (
        configured.get(Modality.EXECUTION, 0) > 0
        and not any(r.modality == Modality.EXECUTION for r in results)
        and any(
            (check.config or {}).get("worker") == "sandbox.tests"
            for check in criterion.checks.all()
        )
    ):
        needs_review = True
        review_reason = "The required test run returned no scorable execution evidence."
    if any(e.key == "judge.incomplete" for e in errors):
        needs_review = True
        review_reason = "Only part of the requested panel returned a verdict."
    if any(e.key == "judge.no_verdict" for e in errors) or (
        any(e.key == "worker.judge.panel.failed" for e in errors)
        and not any(
            e.producer == "judge.panel" and e.kind == EvidenceKind.JUDGMENT
            for e in scoring_evidence
        )
    ):
        needs_review = True
        review_reason = "The requested panel returned no verdict."
    if any(e.key in {"judge.media_omitted", "judge.media_unavailable"} for e in errors):
        needs_review = True
        review_reason = "Media evidence was missing from the panel."
    if any(e.producer in {"agent.langgraph", "judge.agentic"} for e in errors):
        needs_review = True
        review_reason = "The requested agent review was incomplete."
    if needs_review and not review_reason:
        review_reason = (
            f"judges disagree (spread {disagreement:.2f})"
            if disagreement > run.rubric.review_disagreement_threshold
            else f"low confidence ({confidence:.2f})"
        )

    interval = max_points * (1.0 - confidence) * 0.5

    ranked = sorted(
        scoring_evidence,
        key=lambda e: e.effective_weight * (1.0 - (e.normalized_value or 0.0)),
        reverse=True,
    )

    return CriterionResult(
        criterion_key=criterion.key,
        ratio=round(ratio, 6),
        points=round(points, 4),
        max_points=max_points,
        confidence=round(confidence, 4),
        interval=round(interval, 4),
        disagreement=round(disagreement, 4),
        penalty=penalty,
        bonus=bonus,
        breakdown={
            "modalities": [
                {
                    "modality": r.modality,
                    "ratio": round(r.ratio, 4),
                    "weight": round(r.weight / active_weight, 4) if active_weight else 0,
                    "configured_weight": r.weight,
                    "evidence_count": r.evidence_count,
                    "detail": r.detail,
                }
                for r in results
            ],
            "errors": [e.display_summary for e in errors],
            "blocked": blocked,
            "unweighted_modalities": sorted(set(by_modality) - {r.modality for r in results}),
        },
        evidence_ids=[str(e.id) for e in ranked[:50]],
        needs_review=needs_review,
        review_reason=review_reason,
    )


def _apply_checks(criterion, evidence: list[Evidence]) -> tuple[float, float, bool]:
    penalty = 0.0
    bonus = 0.0
    blocked = False

    for check in criterion.checks.all():
        prefix = f"{criterion.key}.{check.key}"
        related = [e for e in evidence if e.key.startswith(prefix)]
        if not related:
            continue
        violated = any(e.kind == EvidenceKind.VIOLATION for e in related)
        satisfied = any(e.kind == EvidenceKind.SATISFACTION for e in related)

        if violated and not satisfied:
            penalty += check.penalty
            if check.is_blocking:
                blocked = True
        elif satisfied and not violated:
            bonus += check.bonus

    return penalty, bonus, blocked


def partition_evidence(criteria, evidence: list[Evidence]) -> dict[str, list[Evidence]]:
    grouped: dict[str, list[Evidence]] = {criterion.key: [] for criterion in criteria}
    unassigned: list[Evidence] = []

    for item in evidence:
        if item.criterion_id and item.criterion and item.criterion.key in grouped:
            grouped[item.criterion.key].append(item)
        elif item.producer != "tests.defined":
            unassigned.append(item)

    for item in unassigned:
        for criterion in criteria:
            kinds = criterion.applies_to_kinds or []
            if not kinds:
                grouped[criterion.key].append(item)
            elif item.asset is None:
                grouped[criterion.key].append(item)
            elif item.asset.kind in kinds:
                grouped[criterion.key].append(item)

    return grouped


@transaction.atomic
def aggregate_run(run, *, reassess: set[str] | None = None) -> RunResult:
    rubric = run.rubric
    criteria = list(rubric.criteria.prefetch_related("checks"))
    previous = None
    if reassess is not None:
        previous = Grade.objects.select_for_update().filter(run=run).first()
    all_evidence = list(Evidence.objects.filter(run=run).select_related("criterion", "asset"))
    by_criterion = partition_evidence(criteria, all_evidence)

    results: list[CriterionResult] = []
    for criterion in criteria:
        if previous and criterion.key not in reassess:
            continue
        result = aggregate_criterion(
            run=run, criterion=criterion, evidence=by_criterion[criterion.key]
        )
        results.append(result)
        CriterionScore.objects.update_or_create(
            tenant=run.tenant,
            run=run,
            criterion=criterion,
            defaults={
                "ratio": result.ratio,
                "points": result.points,
                "max_points": result.max_points,
                "confidence": result.confidence,
                "interval": result.interval,
                "disagreement": result.disagreement,
                "penalty_applied": result.penalty,
                "bonus_applied": result.bonus,
                "breakdown": result.breakdown,
                "evidence_ids": result.evidence_ids,
                "needs_review": result.needs_review,
                "review_reason": result.review_reason,
            },
        )

    if previous:
        return aggregate_stored_scores(run, previous)
    return _persist_grade(run, criteria, results, all_evidence)


def aggregate_stored_scores(run, previous: Grade) -> RunResult:
    rows = list(run.criterion_scores.select_related("criterion"))
    results = [
        CriterionResult(
            criterion_key=row.criterion.key,
            ratio=row.ratio,
            points=row.points,
            max_points=row.max_points,
            confidence=row.confidence,
            interval=row.interval,
            disagreement=row.disagreement,
            penalty=row.penalty_applied,
            bonus=row.bonus_applied,
            breakdown=row.breakdown,
            evidence_ids=row.evidence_ids,
            needs_review=(
                row.needs_review
                and (not row.excluded_from_grade or bool(row.breakdown.get("errors")))
            ),
            review_reason=row.review_reason,
        )
        for row in rows
    ]
    tests = run.evidence.filter(producer="tests.defined", superseded_by__isnull=True)
    return _persist_grade(run, [row.criterion for row in rows], results, tests, previous)


def _persist_grade(
    run, criteria, results, all_evidence, previous: Grade | None = None
) -> RunResult:
    rubric = run.rubric
    included = [
        (result, criterion)
        for result, criterion in zip(results, criteria, strict=True)
        if not (criterion.is_optional and result.breakdown.get("modalities") == [])
    ]
    scored = [result for result, _ in included]
    total_points = sum(r.points for r in scored)
    max_points = sum(r.max_points for r in scored) or rubric.total_points

    adjustments: list[dict] = []

    for result, criterion in included:
        if criterion.is_critical and result.ratio < rubric.pass_threshold:
            cap = max_points * rubric.pass_threshold * 0.99
            if total_points > cap:
                adjustments.append(
                    {
                        "type": "critical_criterion_cap",
                        "criterion": criterion.key,
                        "from": round(total_points, 2),
                        "to": round(cap, 2),
                        "reason": f"critical criterion '{criterion.title}' not met",
                    }
                )
                total_points = cap

    if previous is None:
        late_penalty = _late_penalty(run, max_points)
        if late_penalty:
            adjustments.append(late_penalty)
            total_points = max(0.0, total_points - late_penalty["points"])
    else:
        for item in previous.adjustments or []:
            kind = item.get("type") or item.get("kind")
            if kind == "critical_criterion_cap":
                continue
            if kind == "late_penalty":
                total_points = max(0.0, total_points - abs(item["points"]))
            elif kind == "integrity":
                item = {**item, "points": -round(total_points, 4)}
                total_points = 0.0
            adjustments.append(item)

    percentage = (total_points / max_points * 100) if max_points else 0.0
    ratio = percentage / 100

    weight_total = sum(r.max_points for r in scored) or 1.0
    confidence = sum(r.confidence * r.max_points for r in scored) / weight_total

    interval = math.sqrt(sum(r.interval**2 for r in scored))

    review_reasons = [
        f"{r.criterion_key}: {r.review_reason}" for r in results if r.needs_review
    ]
    if previous:
        if previous.released_at:
            review_reasons.append(
                "Score edited after release. Review and release the revised grade."
            )
        else:
            review_reasons.extend(previous.manual_review_reasons)
    suite_keys = {
        item.key
        for item in all_evidence
        if item.producer == "tests.defined" and item.superseded_by_id is None
    }
    selected = set(run.options.get("test_suite_ids") or [])
    reported = sum(key.startswith("tests.defined.pass_ratio.") for key in suite_keys)
    if "tests.defined.changed" in suite_keys:
        review_reasons.append(
            "A selected test suite changed. Review the tests and grade again."
        )
    elif reported < len(selected) or suite_keys.intersection(
        {
            "tests.defined.unavailable",
            "tests.defined.sandbox_failed",
            "worker.tests.defined.failed",
        }
    ):
        review_reasons.append("One or more instructor test suites returned no results.")
    if any(key.startswith("tests.defined.setup.") for key in suite_keys):
        review_reasons.append("A test suite setup failed. Review the skipped tests.")
    if any(key.startswith("tests.defined.blocked.") for key in suite_keys):
        review_reasons.append("A blocking instructor test failed. Review before release.")
    if confidence < rubric.review_confidence_threshold:
        review_reasons.append(f"overall confidence {confidence:.2f} below threshold")

    grade_result = RunResult(
        total_score=round(total_points, 2),
        max_points=round(max_points, 2),
        percentage=round(percentage, 2),
        letter=rubric.letter_for(ratio),
        passed=ratio >= rubric.pass_threshold,
        confidence=round(confidence, 4),
        interval_low=round(max(0.0, total_points - interval), 2),
        interval_high=round(min(max_points, total_points + interval), 2),
        needs_human_review=bool(review_reasons),
        review_reasons=review_reasons,
        adjustments=adjustments,
        criteria=results,
    )

    grade, _ = Grade.objects.update_or_create(
        tenant=run.tenant,
        run=run,
        defaults={
            **({"released_at": None} if previous is not None else {}),
            "total_points": grade_result.total_score,
            "max_points": grade_result.max_points,
            "percentage": grade_result.percentage,
            "letter": grade_result.letter,
            "passed": grade_result.passed,
            "confidence": grade_result.confidence,
            "interval_low": grade_result.interval_low,
            "interval_high": grade_result.interval_high,
            "needs_human_review": grade_result.needs_human_review,
            "review_reasons": grade_result.review_reasons,
            "adjustments": grade_result.adjustments,
        },
    )
    run.grade = grade
    logger.info(
        "aggregate.done",
        run_id=str(run.id),
        points=grade_result.total_score,
        confidence=grade_result.confidence,
        review=grade_result.needs_human_review,
    )
    return grade_result


def _late_penalty(run, max_points: float) -> dict | None:
    submission = run.submission
    assignment = submission.assignment
    if not submission.is_late:
        return None
    from gradellm.configuration.policy import config_for, late_assessment

    config = config_for(run)
    assessment = late_assessment(submission, config)
    if not assessment.applies:
        return None
    return {
        "type": "late_penalty",
        "days_late": math.ceil(assessment.days_late),
        "rate_per_day": assignment.late_penalty_per_day or config.policy.late.penalty_per_day,
        "points": round(max_points * assessment.penalty_ratio, 2),
        "reason": assessment.reason,
    }
