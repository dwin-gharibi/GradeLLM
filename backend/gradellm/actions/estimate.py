from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings

from gradellm.actions.base import ActionRefused
from gradellm.actions.rejudge import JUDGE_WORKER
from gradellm.core.enums import RunStatus, StepStatus
from gradellm.evaluation.models import EvaluationRun, EvaluationStep

HISTORY_WINDOW = 20

CONFIDENT_SAMPLE_COUNT = 5

FREE_ACTIONS = frozenset({"cancel", "release", "hold", "override"})

ESTIMABLE_ACTIONS = FREE_ACTIONS | {"requeue", "rejudge"}


@dataclass(slots=True)
class Estimate:
    action: str
    cost_usd: float
    duration_s: float
    confidence: str
    based_on: int
    basis: str

    def as_dict(self) -> dict:
        return {
            "action": self.action,
            "cost_usd": round(self.cost_usd, 6),
            "duration_s": round(self.duration_s, 1),
            "confidence": self.confidence,
            "based_on": self.based_on,
            "basis": self.basis,
        }


def estimate(
    *,
    run: EvaluationRun,
    action: str,
    judges: list[str] | None = None,
    criteria: list[str] | None = None,
) -> Estimate:
    name = (action or "").strip()
    if name not in ESTIMABLE_ACTIONS:
        raise ActionRefused(
            f"'{name or action}' cannot be estimated. Estimable actions are: "
            f"{', '.join(sorted(ESTIMABLE_ACTIONS))}.",
            status_code=400,
        )

    if name in FREE_ACTIONS:
        return Estimate(
            action=name,
            cost_usd=0.0,
            duration_s=0.0,
            confidence="high",
            based_on=0,
            basis="this action makes no model calls, so it costs nothing",
        )
    if name == "requeue":
        return _estimate_requeue(run)
    return _estimate_rejudge(run, judges=judges, criteria=criteria)


def _estimate_requeue(run: EvaluationRun) -> Estimate:
    rows = list(
        EvaluationRun.objects.filter(
            tenant=run.tenant,
            status__in=(RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW),
            started_at__isnull=False,
            finished_at__isnull=False,
        )
        .order_by("-created_at")
        .values("total_cost_usd", "started_at", "finished_at")[:HISTORY_WINDOW]
    )
    if not rows:
        return Estimate(
            action="requeue",
            cost_usd=0.0,
            duration_s=0.0,
            confidence="low",
            based_on=0,
            basis="this tenant has no finished runs to price against",
        )

    cost = sum(float(row["total_cost_usd"] or 0) for row in rows) / len(rows)
    duration = sum(
        (row["finished_at"] - row["started_at"]).total_seconds() for row in rows
    ) / len(rows)
    return Estimate(
        action="requeue",
        cost_usd=cost,
        duration_s=duration,
        confidence=_confidence(len(rows)),
        based_on=len(rows),
        basis=f"mean of this tenant's {len(rows)} most recent finished runs",
    )


def _estimate_rejudge(
    run: EvaluationRun, *, judges: list[str] | None, criteria: list[str] | None
) -> Estimate:
    panel_size = len(judges) if judges else len(_configured_panel(run))
    criterion_count = len(criteria) if criteria is not None else run.rubric.criteria.count()

    rows = list(
        EvaluationStep.objects.filter(
            tenant=run.tenant,
            worker=JUDGE_WORKER,
            status=StepStatus.SUCCEEDED,
        )
        .order_by("-created_at")
        .values("cost_usd", "duration_ms", "output")[:HISTORY_WINDOW]
    )

    per_judge_cost: list[float] = []
    per_step_seconds: list[float] = []
    for row in rows:
        panel = int((row["output"] or {}).get("judges") or 0)
        if panel <= 0:
            continue
        per_judge_cost.append(float(row["cost_usd"] or 0) / panel)
        per_step_seconds.append((row["duration_ms"] or 0) / 1000)

    if not per_judge_cost:
        return Estimate(
            action="rejudge",
            cost_usd=0.0,
            duration_s=0.0,
            confidence="low",
            based_on=0,
            basis="this tenant has never run a judge panel, so there is nothing to price against",
        )

    mean_cost = sum(per_judge_cost) / len(per_judge_cost)
    mean_seconds = sum(per_step_seconds) / len(per_step_seconds)
    return Estimate(
        action="rejudge",
        cost_usd=mean_cost * panel_size * criterion_count,
        duration_s=mean_seconds * criterion_count,
        confidence=_confidence(len(per_judge_cost)),
        based_on=len(per_judge_cost),
        basis=(
            f"mean cost per judge across this tenant's {len(per_judge_cost)} most recent "
            f"panels, times {panel_size} judge(s) over {criterion_count} criteria"
        ),
    )


def _configured_panel(run: EvaluationRun) -> list[str]:
    configured = (run.options or {}).get("judges")
    if configured:
        return list(configured)
    return list(settings.GRADELLM.get("DEFAULT_JUDGES") or [])


def _confidence(samples: int) -> str:
    return "high" if samples >= CONFIDENT_SAMPLE_COUNT else "low"
