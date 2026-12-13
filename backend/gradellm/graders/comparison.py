from __future__ import annotations

from math import ceil
from statistics import fmean, median

from django.db.models import Exists, F, OuterRef, Window
from django.db.models.functions import RowNumber

from gradellm.core.enums import RunStatus
from gradellm.evaluation.models import EvaluationRun

MAX_PAIRS = 100


def _latest(runs):
    return (
        runs.annotate(
            position=Window(
                RowNumber(),
                partition_by=["submission_id"],
                order_by=[F("created_at").desc(), F("id").desc()],
            )
        )
        .filter(position=1)
        .order_by("-created_at", "-id")
        .values(
            "id",
            "submission_id",
            "status",
            "started_at",
            "finished_at",
            "total_cost_usd",
            "total_tokens",
            "grade__percentage",
            "grade__passed",
        )
    )


def _result(row):
    start, end = row["started_at"], row["finished_at"]
    graded = row["status"] in (RunStatus.COMPLETED, RunStatus.NEEDS_REVIEW)
    return {
        "run_id": str(row["id"]),
        "status": row["status"],
        "percentage": row["grade__percentage"] if graded else None,
        "passed": row["grade__passed"] if graded else None,
        "duration_ms": int((end - start).total_seconds() * 1000) if start and end else None,
        "cost_usd": row["total_cost_usd"],
        "tokens": row["total_tokens"],
    }


def _summary(rows, version):
    times = sorted(item["duration_ms"] for item in rows if item["duration_ms"] is not None)
    return {
        "version": version,
        "failures": sum(item["status"] == RunStatus.FAILED for item in rows),
        "reviews": sum(item["status"] == RunStatus.NEEDS_REVIEW for item in rows),
        "cancelled": sum(item["status"] == RunStatus.CANCELLED for item in rows),
        "median_ms": median(times) if times else None,
        "p95_ms": times[ceil(0.95 * len(times)) - 1] if times else None,
        "cost_usd": float(sum(item["cost_usd"] for item in rows)),
        "tokens": sum(item["tokens"] for item in rows),
    }


def compare_versions(*, candidate, baseline):
    if candidate.tenant_id != baseline.tenant_id or candidate.slug != baseline.slug:
        raise ValueError("Both versions must belong to the same pipeline.")
    runs = EvaluationRun.objects.filter(
        tenant_id=candidate.tenant_id, status__in=RunStatus.terminal()
    )
    before = runs.filter(rubric=baseline)
    shared = runs.filter(rubric=candidate).filter(
        Exists(before.filter(submission_id=OuterRef("submission_id")))
    )
    recent = list(_latest(shared)[: MAX_PAIRS + 1])
    ids = [row["submission_id"] for row in recent[:MAX_PAIRS]]
    previous = {
        row["submission_id"]: _result(row)
        for row in _latest(before.filter(submission_id__in=ids))
    }
    pairs = []
    changes = []
    for row in recent[:MAX_PAIRS]:
        left = previous.get(row["submission_id"])
        if left is None:
            continue
        right = _result(row)
        delta = None
        changed = None
        if left["percentage"] is not None and right["percentage"] is not None:
            delta = round(right["percentage"] - left["percentage"], 2)
            changes.append(delta)
            changed = left["passed"] != right["passed"]
        pairs.append(
            {
                "submission": str(row["submission_id"]),
                "baseline": left,
                "candidate": right,
                "delta_pp": delta,
                "pass_changed": changed,
            }
        )
    return {
        "baseline": _summary([p["baseline"] for p in pairs], baseline.version),
        "candidate": _summary([p["candidate"] for p in pairs], candidate.version),
        "truncated": len(recent) > MAX_PAIRS,
        "matched": len(pairs),
        "graded": len(changes),
        "mean_delta_pp": round(fmean(changes), 2) if changes else None,
        "mean_absolute_delta_pp": round(fmean(map(abs, changes)), 2) if changes else None,
        "pass_changes": sum(p["pass_changed"] is True for p in pairs),
        "pairs": pairs,
    }
