from __future__ import annotations

import statistics
from collections import Counter
from datetime import timedelta

from django.core.exceptions import EmptyResultSet
from django.db import connections
from django.db.models import Avg, Count, DecimalField, Q, Sum
from django.db.models.functions import Coalesce, TruncDate
from django.utils import timezone

from gradellm.evaluation.models import EvaluationRun
from gradellm.evidence.models import Evidence
from gradellm.scoring.models import CriterionScore, Grade


def _grade_summary(grades) -> dict:
    if connections[grades.db].vendor == "postgresql":
        return _postgres_grade_summary(grades)
    return _python_grade_summary(grades)


def _postgres_grade_summary(grades) -> dict:
    alias = grades.db
    sample = grades.order_by().values(
        "percentage", "letter", "passed", "needs_human_review", "confidence"
    )
    try:
        sql, params = sample.query.get_compiler(using=alias).as_sql()
    except EmptyResultSet:
        return _python_grade_summary(grades)

    counts = [0] * HISTOGRAM_BUCKETS
    letters = Counter()
    with connections[alias].cursor() as cursor:
        cursor.execute(
            f"""
            WITH sample AS ({sql}),
            totals AS (
                SELECT COUNT(*) AS graded,
                       AVG(percentage::numeric)::double precision AS mean,
                       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY percentage) AS median,
                       COUNT(*) FILTER (WHERE passed) AS passed_count,
                       COUNT(*) FILTER (WHERE needs_human_review) AS review_count,
                       AVG(confidence) AS certainty
                FROM sample
            ),
            distribution AS (
                SELECT letter,
                       GREATEST(0, LEAST(%s, FLOOR(percentage / %s)))::integer AS bucket,
                       COUNT(*) AS n
                FROM sample
                GROUP BY 1, 2
            )
            SELECT totals.*, distribution.letter, distribution.bucket, distribution.n
            FROM totals LEFT JOIN distribution ON TRUE
            """,
            [*params, HISTOGRAM_BUCKETS - 1, 100 / HISTOGRAM_BUCKETS],
        )
        rows = cursor.fetchall()
        count, mean, median, passed, review, confidence = rows[0][:6]
        for *_, letter, bucket, n in rows:
            if n:
                counts[bucket] += n
                letters[letter] += n
    return _summary(
        count, mean, median, passed, review, confidence, letters, _histogram_rows(counts)
    )


def _python_grade_summary(grades) -> dict:
    percentages = []
    letters = Counter()
    passed = review = 0
    confidence = 0.0
    rows = grades.order_by().values_list(
        "percentage", "letter", "passed", "needs_human_review", "confidence"
    )
    for percentage, letter, did_pass, needs_review, certainty in rows.iterator():
        percentages.append(percentage)
        letters[letter] += 1
        passed += did_pass
        review += needs_review
        confidence += certainty
    count = len(percentages)
    return _summary(
        count,
        statistics.fmean(percentages) if count else None,
        statistics.median(percentages) if count else None,
        passed,
        review,
        confidence / count if count else None,
        letters,
        _histogram(percentages, HISTOGRAM_BUCKETS),
    )


def _summary(count, mean, median, passed, review, confidence, letters, histogram) -> dict:
    return {
        "graded": count,
        "mean_percentage": round(mean, 2) if count else None,
        "median_percentage": round(median, 2) if count else None,
        "pass_rate": round(passed / count, 4) if count else None,
        "review_rate": round(review / count, 4) if count else None,
        "mean_confidence": confidence,
        "grade_distribution": dict(letters),
        "automation_rate": round((count - review) / count, 4) if count else None,
        "score_histogram": histogram,
    }


def tenant_overview(tenant) -> dict:
    return {
        "runs": EvaluationRun.objects.filter(tenant=tenant).count(),
        **_grade_summary(Grade.objects.filter(tenant=tenant)),
        "daily": daily_series(tenant),
    }


HISTOGRAM_BUCKETS = 10


def score_histogram(tenant, *, buckets: int = HISTOGRAM_BUCKETS, grades=None) -> list[dict]:
    if grades is None:
        grades = Grade.objects.filter(tenant=tenant)
    return _histogram(grades.order_by().values_list("percentage", flat=True), buckets)


def _histogram(percentages, buckets):
    width = 100 / buckets
    counts = [0] * buckets
    for percentage in percentages:
        index = max(0, min(int(float(percentage) // width), buckets - 1))
        counts[index] += 1
    return _histogram_rows(counts)


def _histogram_rows(counts):
    width = 100 / len(counts)
    return [
        {
            "lower": round(index * width, 1),
            "upper": round((index + 1) * width, 1),
            "label": f"{int(index * width)}-{int((index + 1) * width)}",
            "count": count,
        }
        for index, count in enumerate(counts)
    ]


def daily_series(tenant, *, days: int = 30) -> list[dict]:
    since = timezone.now() - timedelta(days=days)

    runs = (
        EvaluationRun.objects.filter(tenant=tenant, created_at__gte=since)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            runs=Count("id"),
            cost=Coalesce(
                Sum("total_cost_usd"),
                0,
                output_field=DecimalField(max_digits=12, decimal_places=6),
            ),
        )
    )
    by_day = {row["day"]: row for row in runs}

    confidence = (
        Grade.objects.filter(tenant=tenant, created_at__gte=since)
        .annotate(day=TruncDate("created_at"))
        .values("day")
        .annotate(
            confidence=Avg("confidence"), review=Count("id", filter=Q(needs_human_review=True))
        )
    )
    confidence_by_day = {row["day"]: row for row in confidence}

    start = (timezone.now() - timedelta(days=days - 1)).date()
    out = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        run_row = by_day.get(day) or {}
        grade_row = confidence_by_day.get(day) or {}
        out.append(
            {
                "date": day.isoformat(),
                "runs": run_row.get("runs", 0),
                "cost_usd": float(run_row.get("cost", 0) or 0),
                "mean_confidence": grade_row.get("confidence"),
                "escalated": grade_row.get("review", 0),
            }
        )
    return out


def assignment_analytics(assignment) -> dict:
    scores = CriterionScore.objects.filter(
        run__submission__assignment=assignment
    ).select_related("criterion")

    per_criterion: dict[str, list[CriterionScore]] = {}
    for score in scores:
        per_criterion.setdefault(score.criterion.key, []).append(score)

    criteria_stats = []
    for key, items in per_criterion.items():
        ratios = [item.ratio for item in items]
        criteria_stats.append(
            {
                "criterion": key,
                "title": items[0].criterion.title,
                "n": len(items),
                "mean": round(statistics.fmean(ratios), 4),
                "median": round(statistics.median(ratios), 4),
                "stddev": round(statistics.pstdev(ratios), 4) if len(ratios) > 1 else 0.0,
                "min": round(min(ratios), 4),
                "max": round(max(ratios), 4),
                "mean_confidence": round(
                    statistics.fmean([item.confidence for item in items]), 4
                ),
                "mean_disagreement": round(
                    statistics.fmean([item.disagreement for item in items]), 4
                ),
                "review_rate": round(
                    sum(1 for item in items if item.needs_review) / len(items), 4
                ),
            }
        )
    criteria_stats.sort(key=lambda row: row["mean"])

    grades = Grade.objects.filter(run__submission__assignment=assignment)
    percentages = list(grades.order_by().values_list("percentage", flat=True))

    return {
        "assignment": assignment.slug,
        "title": assignment.title,
        "submissions": assignment.submissions.count(),
        "graded": len(percentages),
        "mean_percentage": round(statistics.fmean(percentages), 2) if percentages else None,
        "median_percentage": round(statistics.median(percentages), 2) if percentages else None,
        "stddev_percentage": round(statistics.pstdev(percentages), 2)
        if len(percentages) > 1
        else 0.0,
        "pass_rate": round(grades.filter(passed=True).count() / len(percentages), 4)
        if percentages
        else None,
        "grade_distribution": dict(grades.values_list("letter").annotate(n=Count("letter"))),
        "criteria": criteria_stats,
        "hardest_criteria": [
            {
                "criterion": row["criterion"],
                "title": row["title"],
                "mean_ratio": row["mean"],
                "submissions": row["n"],
            }
            for row in criteria_stats[:5]
        ],
        "score_histogram": _histogram(percentages, HISTOGRAM_BUCKETS),
        "most_contested_criteria": [
            row["criterion"]
            for row in sorted(criteria_stats, key=lambda r: -r["mean_disagreement"])[:3]
        ],
        "common_mistakes": common_mistakes(assignment),
    }


def common_mistakes(assignment, *, limit: int = 15) -> list[dict]:
    violations = Evidence.objects.filter(
        run__submission__assignment=assignment, kind="violation"
    ).values_list("key", "summary", "severity")

    counter: Counter[str] = Counter()
    examples: dict[str, tuple[str, str]] = {}
    for key, summary, severity in violations:
        counter[key] += 1
        examples.setdefault(key, (summary, severity))

    total_runs = max(1, EvaluationRun.objects.filter(submission__assignment=assignment).count())
    return [
        {
            "key": key,
            "count": count,
            "affected_share": round(count / total_runs, 4),
            "example": examples[key][0],
            "severity": examples[key][1],
        }
        for key, count in counter.most_common(limit)
    ]


def learner_portfolio(learner, *, released_only: bool = False) -> dict:
    runs = (
        EvaluationRun.objects.filter(
            tenant_id=learner.tenant_id, submission__learner=learner, grade__isnull=False
        )
        .select_related("grade", "submission__assignment")
        .prefetch_related("criterion_scores__criterion")
        .order_by("created_at")
    )

    if released_only:
        runs = runs.filter(grade__released_at__isnull=False)

    timeline = []
    per_criterion: dict[str, list[float]] = {}
    for run in runs:
        timeline.append(
            {
                "run_id": str(run.id),
                "assignment": run.submission.assignment.slug,
                "at": run.created_at.isoformat(),
                "percentage": run.grade.percentage,
                "letter": run.grade.letter,
                "passed": run.grade.passed,
                "confidence": run.grade.confidence,
            }
        )
        for score in run.criterion_scores.all():
            per_criterion.setdefault(score.criterion.key, []).append(score.ratio)

    skills = []
    for key, ratios in per_criterion.items():
        skills.append(
            {
                "criterion": key,
                "samples": len(ratios),
                "first": round(ratios[0], 4),
                "latest": round(ratios[-1], 4),
                "best": round(max(ratios), 4),
                "mean": round(statistics.fmean(ratios), 4),
                "trend": round(_slope(ratios), 5),
            }
        )
    skills.sort(key=lambda row: row["mean"])

    return {
        "learner": {"id": str(learner.id), "name": learner.display_name},
        "submissions": len(timeline),
        "timeline": timeline,
        "skills": skills,
        "improving": [row["criterion"] for row in skills if row["trend"] > 0.02],
        "declining": [row["criterion"] for row in skills if row["trend"] < -0.02],
        "weakest": [row["criterion"] for row in skills[:3]],
    }


def judge_reliability_report(tenant) -> list[dict]:
    from gradellm.scoring.models import JudgeReliability

    return [
        {
            "judge": record.judge,
            "model": record.model_id,
            "criterion": record.criterion_key or "*",
            "samples": record.samples,
            "reliability": record.reliability,
            "bias": round(record.bias, 4),
            "tendency": "generous"
            if record.bias > 0.02
            else "harsh"
            if record.bias < -0.02
            else "calibrated",
            "mean_absolute_error": round(record.mean_absolute_error, 4),
        }
        for record in JudgeReliability.objects.filter(tenant=tenant).order_by("-samples")
    ]


def _slope(values: list[float]) -> float:
    n = len(values)
    if n < 2:
        return 0.0
    mean_x = (n - 1) / 2
    mean_y = statistics.fmean(values)
    numerator = sum((index - mean_x) * (value - mean_y) for index, value in enumerate(values))
    denominator = sum((index - mean_x) ** 2 for index in range(n))
    return numerator / denominator if denominator else 0.0
