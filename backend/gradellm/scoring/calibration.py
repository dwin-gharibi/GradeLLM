from __future__ import annotations

import statistics

import structlog
from django.db import transaction

from gradellm.core.enums import Modality
from gradellm.scoring.models import JudgeReliability

logger = structlog.get_logger(__name__)

PRIOR_RELIABILITY = 0.7
PRIOR_STRENGTH = 10.0
DETERMINISTIC_FLOOR = 0.85
DETERMINISTIC_FLOOR_COVERAGE = 0.75
NO_PANEL_AGREEMENT = 0.5
SINGLE_JUDGE_AGREEMENT = 0.7

_DETERMINISTIC = frozenset({Modality.RULE, Modality.EXECUTION, Modality.STATIC})


def confidence_for_criterion(
    *,
    modality_results: list[tuple[str, float, int]],
    evidence_count: int,
    error_count: int,
    disagreement: float,
    deterministic_only: bool,
    intended_weights: dict[str, float] | None = None,
    judge_panel_size: int = 0,
) -> tuple[float, str]:
    if evidence_count == 0:
        return 0.0, "no evidence was produced for this criterion"

    reporting = {m for m, w, n in modality_results if n > 0}
    intended = {m: w for m, w in (intended_weights or {}).items() if w > 0}
    if intended:
        intended_total = sum(intended.values())
        covered = sum(w for m, w in intended.items() if m in reporting)
        coverage = covered / intended_total if intended_total else 0.0
    else:
        coverage = min(1.0, len(reporting) / 3.0)

    volume = min(1.0, 0.4 + 0.6 * (1 - 1 / (1 + evidence_count / 4)))

    deterministic_weight = sum(
        w for m, w, n in modality_results if m in _DETERMINISTIC and n > 0
    )
    if intended:
        determinism = deterministic_weight / sum(intended.values())
    else:
        total_weight = sum(w for m, w, n in modality_results if n > 0) or 1.0
        determinism = deterministic_weight / total_weight
    determinism = min(1.0, determinism)

    judge_count = sum(1 for m, w, n in modality_results if m == Modality.JUDGE and n > 0)
    if judge_count == 0:
        agreement = NO_PANEL_AGREEMENT if Modality.JUDGE in intended else 1.0
    elif judge_panel_size <= 1:
        agreement = SINGLE_JUDGE_AGREEMENT
    else:
        agreement = max(0.0, 1.0 - disagreement * 2.0)

    confidence = 0.25 * coverage + 0.20 * volume + 0.30 * determinism + 0.25 * agreement

    if error_count:
        confidence *= max(0.5, 1.0 - 0.15 * error_count)

    if deterministic_only and not error_count and coverage >= DETERMINISTIC_FLOOR_COVERAGE:
        confidence = max(confidence, DETERMINISTIC_FLOOR)

    confidence = max(0.0, min(1.0, confidence))

    reason = ""
    missing = sorted((w, m) for m, w in intended.items() if m not in reporting)
    if error_count:
        reason = f"{error_count} worker(s) failed while evaluating this criterion"
    elif missing and coverage < DETERMINISTIC_FLOOR_COVERAGE:
        heaviest = missing[-1][1]
        share = intended[heaviest] / sum(intended.values())
        reason = (
            f"no {heaviest} evidence was produced, and this criterion weights it at {share:.0%}"
        )
    elif confidence < 0.4:
        if len(reporting) == 1:
            reason = f"only {next(iter(reporting))} evidence was available"
        else:
            reason = "very little evidence was produced"

    return confidence, reason


def judge_reliability_multiplier(*, tenant, judge: str, criterion_key: str) -> float:
    record = (
        JudgeReliability.objects.filter(
            tenant=tenant, judge=judge, criterion_key=criterion_key
        ).first()
        or JudgeReliability.objects.filter(tenant=tenant, judge=judge, criterion_key="").first()
    )
    return record.reliability if record else PRIOR_RELIABILITY


@transaction.atomic
def record_override_for_calibration(override) -> JudgeReliability | None:
    from gradellm.core.enums import EvidenceKind
    from gradellm.evidence.models import Evidence

    if not override.use_for_calibration or override.criterion is None:
        return None

    judgments = Evidence.objects.filter(
        run=override.run,
        criterion=override.criterion,
        kind=EvidenceKind.JUDGMENT,
    )
    if not judgments:
        return None

    max_points = override.criterion.weight or 1.0
    human_ratio = max(0.0, min(1.0, override.new_points / max_points))

    updated: JudgeReliability | None = None
    for judgment in judgments:
        judge_name = judgment.judge or (judgment.value or {}).get("judge") or judgment.producer
        model_id = (judgment.value or {}).get("model") or ""
        judge_ratio = judgment.normalized_value
        if judge_ratio is None:
            continue

        error = judge_ratio - human_ratio
        updated = _update_reliability(
            tenant=override.tenant,
            judge=judge_name,
            model_id=model_id,
            criterion_key=override.criterion.key,
            error=error,
        )
        _update_reliability(
            tenant=override.tenant,
            judge=judge_name,
            model_id=model_id,
            criterion_key="",
            error=error,
        )

    return updated


def _update_reliability(
    *, tenant, judge: str, model_id: str, criterion_key: str, error: float
) -> JudgeReliability:
    record, _ = JudgeReliability.objects.select_for_update().get_or_create(
        tenant=tenant,
        judge=judge,
        model_id=model_id,
        criterion_key=criterion_key,
        defaults={"reliability": PRIOR_RELIABILITY},
    )

    n = record.samples
    record.bias = (record.bias * n + error) / (n + 1)
    record.mean_absolute_error = (record.mean_absolute_error * n + abs(error)) / (n + 1)
    record.samples = n + 1

    observed = max(0.0, 1.0 - record.mean_absolute_error * 1.5)
    weight = record.samples / (record.samples + PRIOR_STRENGTH)
    record.reliability = round(weight * observed + (1 - weight) * PRIOR_RELIABILITY, 4)

    record.save(
        update_fields=["bias", "mean_absolute_error", "samples", "reliability", "updated_at"]
    )
    logger.info(
        "calibration.updated",
        judge=judge,
        criterion=criterion_key or "*",
        samples=record.samples,
        reliability=record.reliability,
        bias=round(record.bias, 4),
    )
    return record


def agreement_statistics(run) -> dict:
    from gradellm.core.enums import EvidenceKind
    from gradellm.evidence.models import Evidence

    judgments = Evidence.objects.filter(
        run=run, kind=EvidenceKind.JUDGMENT, superseded_by__isnull=True
    ).select_related("criterion")

    per_criterion: dict[str, dict[str, float]] = {}
    for judgment in judgments:
        if judgment.criterion is None or judgment.normalized_value is None:
            continue
        judge = judgment.judge or (judgment.value or {}).get("judge") or judgment.producer
        per_criterion.setdefault(judgment.criterion.key, {})[judge] = round(
            judgment.normalized_value, 4
        )

    rows = []
    for criterion_key, scores in per_criterion.items():
        values = list(scores.values())
        spread = statistics.pstdev(values) if len(values) > 1 else 0.0
        rows.append(
            {
                "criterion": criterion_key,
                "scores": scores,
                "spread": round(spread, 4),
                "range": round(max(values) - min(values), 4) if values else 0.0,
            }
        )

    rows.sort(key=lambda r: r["spread"], reverse=True)
    all_spreads = [r["spread"] for r in rows]
    return {
        "criteria": rows,
        "mean_spread": round(statistics.fmean(all_spreads), 4) if all_spreads else 0.0,
        "most_contested": rows[0]["criterion"] if rows else None,
        "judges": sorted({j for r in rows for j in r["scores"]}),
    }
