from __future__ import annotations

import re

import structlog
from django.db import transaction

from gradellm.core.enums import EvidenceKind, Modality
from gradellm.evidence.models import Evidence
from gradellm.feedback.models import FeedbackItem, FeedbackReport
from gradellm.scoring.aggregator import partition_evidence

logger = structlog.get_logger(__name__)

MAX_STRENGTHS = 6
MAX_WEAKNESSES = 8
MAX_SUGGESTIONS = 6
MAX_CITATIONS_PER_ITEM = 5

_CITATION_RANK = {
    Modality.EXECUTION: 0,
    Modality.RULE: 1,
    Modality.STATIC: 2,
    Modality.EXTERNAL: 3,
    Modality.VISION: 4,
}

_WORD = re.compile(r"[\w']+", re.UNICODE)
_STOPWORDS = frozenset(
    "a an the is are was were be been being of in on at to for with and or not "
    "no this that it its from by as has have had there here which what".split()
)


@transaction.atomic
def generate_feedback(run, result) -> FeedbackReport:
    FeedbackItem.objects.filter(run=run).delete()

    evidence = list(
        Evidence.objects.filter(run=run, superseded_by__isnull=True)
        .exclude(modality=Modality.HUMAN)
        .select_related("criterion", "asset")
    )
    criteria = list(run.rubric.criteria.all())

    by_criterion = partition_evidence(criteria, evidence)
    criteria_by_key = {criterion.key: criterion for criterion in criteria}

    items: list[FeedbackItem] = []
    for criterion_result in result.criteria:
        criterion_evidence = by_criterion.get(criterion_result.criterion_key, [])
        criterion = criteria_by_key.get(criterion_result.criterion_key)
        items.extend(_items_for_criterion(run, criterion, criterion_result, criterion_evidence))

    items.extend(_general_items(run, evidence))
    items = _deduplicate(items)
    FeedbackItem.objects.bulk_create(items)

    language, is_rtl = _resolve_language(evidence)
    report = _build_report(run, result, items, language=language, is_rtl=is_rtl)

    logger.info(
        "feedback.generated",
        run_id=str(run.id),
        items=len(items),
        language=language,
    )
    return report


def _words(text: str) -> set[str]:
    return {
        word
        for word in (match.group().casefold() for match in _WORD.finditer(text))
        if word not in _STOPWORDS
    }


def _says_the_same_thing(
    sentence: set[str], summary: set[str], *, threshold: float = 0.6
) -> bool:
    if not sentence or not summary:
        return False
    return len(sentence & summary) / min(len(sentence), len(summary)) >= threshold


def _cite(statement: str, judgment: Evidence, evidence: list[Evidence]) -> list[dict]:
    sentence = _words(statement)
    named = " ".join(str(c) for c in (judgment.artifacts or {}).get("citations") or [])

    matched = [
        row
        for row in evidence
        if row.pk != judgment.pk
        and row.key
        and (
            row.key in statement
            or _says_the_same_thing(sentence, _words(row.display_summary or ""))
        )
    ]

    matched.sort(key=lambda row: (row.key not in named, _CITATION_RANK.get(row.modality, 9)))

    seen: set[str] = set()
    citations: list[dict] = []
    for row in matched:
        if row.key in seen:
            continue
        seen.add(row.key)
        citations.append(row.as_citation())
        if len(citations) >= MAX_CITATIONS_PER_ITEM - 1:
            break

    return [*citations, judgment.as_citation()]


def _deduplicate(items: list[FeedbackItem]) -> list[FeedbackItem]:
    merged: dict[tuple[str, str], FeedbackItem] = {}
    for item in items:
        key = (item.sentiment, " ".join(item.body.split()).casefold())
        existing = merged.get(key)
        if existing is None:
            merged[key] = item
            continue

        by_key = {citation["key"]: citation for citation in item.citations}
        by_key.update({citation["key"]: citation for citation in existing.citations})
        existing.citations = sorted(
            by_key.values(), key=lambda c: _CITATION_RANK.get(c.get("modality", ""), 9)
        )[:MAX_CITATIONS_PER_ITEM]
        existing.importance = max(existing.importance, item.importance)
        existing.points_impact = max(existing.points_impact, item.points_impact)
        if existing.criterion_id and item.criterion_id != existing.criterion_id:
            existing.criterion = None

    return list(merged.values())


def _items_for_criterion(
    run, criterion, criterion_result, evidence: list[Evidence]
) -> list[FeedbackItem]:
    items: list[FeedbackItem] = []
    lost_points = criterion_result.max_points - criterion_result.points

    violations = [e for e in evidence if e.kind == EvidenceKind.VIOLATION]
    satisfactions = [e for e in evidence if e.kind == EvidenceKind.SATISFACTION]
    judgments = [e for e in evidence if e.kind == EvidenceKind.JUDGMENT]

    violations.sort(key=lambda e: (-e.severity_weight, -e.effective_weight))
    severity_total = sum(max(e.severity_weight, 0.1) for e in violations) or 1.0
    for violation in violations[:MAX_WEAKNESSES]:
        share = max(violation.severity_weight, 0.1) / severity_total
        items.append(
            FeedbackItem(
                tenant=run.tenant,
                run=run,
                criterion=criterion,
                sentiment=FeedbackItem.Sentiment.WEAKNESS,
                body=violation.display_summary,
                citations=[violation.as_citation()],
                importance=round(0.5 + violation.severity_weight / 2, 3),
                points_impact=round(-lost_points * share, 2),
            )
        )

    for satisfaction in satisfactions[:MAX_STRENGTHS]:
        items.append(
            FeedbackItem(
                tenant=run.tenant,
                run=run,
                criterion=criterion,
                sentiment=FeedbackItem.Sentiment.STRENGTH,
                body=satisfaction.display_summary,
                citations=[satisfaction.as_citation()],
                importance=0.4,
            )
        )

    for judgment in judgments:
        artifacts = judgment.artifacts or {}
        judge_name = judgment.judge or (judgment.value or {}).get("judge") or judgment.producer
        for strength in (artifacts.get("strengths") or [])[:3]:
            items.append(
                FeedbackItem(
                    tenant=run.tenant,
                    run=run,
                    criterion=criterion,
                    sentiment=FeedbackItem.Sentiment.STRENGTH,
                    body=strength,
                    citations=_cite(strength, judgment, evidence),
                    importance=0.55,
                )
            )
        for weakness in (artifacts.get("weaknesses") or [])[:4]:
            items.append(
                FeedbackItem(
                    tenant=run.tenant,
                    run=run,
                    criterion=criterion,
                    sentiment=FeedbackItem.Sentiment.WEAKNESS,
                    body=weakness,
                    citations=_cite(weakness, judgment, evidence),
                    importance=0.6,
                )
            )
        for suggestion in (artifacts.get("suggestions") or [])[:3]:
            items.append(
                FeedbackItem(
                    tenant=run.tenant,
                    run=run,
                    criterion=criterion,
                    sentiment=FeedbackItem.Sentiment.SUGGESTION,
                    body=suggestion,
                    citations=_cite(suggestion, judgment, evidence),
                    importance=0.65,
                )
            )
        logger.debug(
            "feedback.from_judge", judge=judge_name, criterion=criterion_result.criterion_key
        )

    if criterion_result.needs_review:
        items.append(
            FeedbackItem(
                tenant=run.tenant,
                run=run,
                criterion=criterion,
                sentiment=FeedbackItem.Sentiment.NOTE,
                body=(
                    f"This criterion has been flagged for human review: "
                    f"{criterion_result.review_reason}."
                ),
                importance=0.9,
            )
        )

    return items


def _general_items(run, evidence: list[Evidence]) -> list[FeedbackItem]:
    items: list[FeedbackItem] = []
    integrity = [
        e
        for e in evidence
        if e.key.startswith("integrity.") and e.kind == EvidenceKind.VIOLATION
    ]
    for finding in integrity:
        items.append(
            FeedbackItem(
                tenant=run.tenant,
                run=run,
                sentiment=FeedbackItem.Sentiment.NOTE,
                body=finding.summary,
                citations=[finding.as_citation()],
                importance=1.0,
            )
        )

    errors = [e for e in evidence if e.kind == EvidenceKind.ERROR]
    if errors:
        items.append(
            FeedbackItem(
                tenant=run.tenant,
                run=run,
                sentiment=FeedbackItem.Sentiment.NOTE,
                body=(
                    f"{len(errors)} analysis step(s) did not complete, so parts of "
                    "this submission were assessed on less evidence than usual. "
                    "This lowers the confidence of the grade; it has not lowered "
                    "the grade itself."
                ),
                citations=[error.as_citation() for error in errors[:5]],
                importance=0.8,
            )
        )
    return items


def _build_report(
    run, result, items: list[FeedbackItem], *, language: str, is_rtl: bool
) -> FeedbackReport:
    strengths = _top(items, FeedbackItem.Sentiment.STRENGTH, MAX_STRENGTHS)
    weaknesses = _top(items, FeedbackItem.Sentiment.WEAKNESS, MAX_WEAKNESSES)
    suggestions = _top(items, FeedbackItem.Sentiment.SUGGESTION, MAX_SUGGESTIONS)
    notes = _top(items, FeedbackItem.Sentiment.NOTE, 5)

    body = {
        "criteria": [
            {
                "key": criterion.criterion_key,
                "points": criterion.points,
                "max_points": criterion.max_points,
                "ratio": criterion.ratio,
                "confidence": criterion.confidence,
                "disagreement": criterion.disagreement,
                "needs_review": criterion.needs_review,
                "review_reason": criterion.review_reason,
                "breakdown": criterion.breakdown,
            }
            for criterion in result.criteria
        ],
        "strengths": [_serialise(item) for item in strengths],
        "weaknesses": [_serialise(item) for item in weaknesses],
        "suggestions": [_serialise(item) for item in suggestions],
        "notes": [_serialise(item) for item in notes],
        "review_reasons": result.review_reasons,
    }
    summary, body = report_with_grade(run, body)

    report, _ = FeedbackReport.objects.update_or_create(
        tenant=run.tenant,
        run=run,
        defaults={
            "summary": summary,
            "body": body,
            "language": language,
            "is_rtl": is_rtl,
        },
    )
    return report


def report_with_grade(run, body: dict) -> tuple[str, dict]:
    grade = run.grade
    adjustments = [
        a for a in grade.adjustments if (a.get("type") or a.get("kind")) != "human_override"
    ]
    body = {
        **body,
        "grade": {
            "points": grade.total_points,
            "max_points": grade.max_points,
            "percentage": grade.percentage,
            "letter": grade.letter,
            "passed": grade.passed,
            "confidence": grade.confidence,
            "interval": [grade.interval_low, grade.interval_high],
        },
        "adjustments": adjustments,
    }
    lines = [
        f"Score: {grade.total_points:.1f}/{grade.max_points:.0f} "
        f"({grade.percentage:.0f}%, grade {grade.letter}) - "
        f"{'pass' if grade.passed else 'fail'}.",
    ]

    if grade.confidence < run.rubric.review_confidence_threshold:
        lines.append(
            f"Confidence in this grade is {grade.confidence:.0%}, below the "
            f"{run.rubric.review_confidence_threshold:.0%} threshold, so it has "
            "been sent for human review before release."
        )
    else:
        lines.append(
            f"Confidence {grade.confidence:.0%} "
            f"(likely range {grade.interval_low:.1f}-{grade.interval_high:.1f} points)."
        )

    strengths = body.get("strengths", [])
    weaknesses = body.get("weaknesses", [])
    if strengths:
        lines.append(
            "Strongest points: " + "; ".join(item["body"] for item in strengths[:3]) + "."
        )
    if weaknesses:
        lines.append(
            "Most costly issues: " + "; ".join(item["body"] for item in weaknesses[:3]) + "."
        )
    for adjustment in adjustments:
        lines.append(
            f"Adjustment applied - {adjustment.get('reason', adjustment.get('type'))}."
        )

    return "\n\n".join(lines), body


def _top(items: list[FeedbackItem], sentiment: str, limit: int) -> list[FeedbackItem]:
    selected = [item for item in items if item.sentiment == sentiment]
    selected.sort(key=lambda item: (-item.importance, item.body))
    seen: set[str] = set()
    unique: list[FeedbackItem] = []
    for item in selected:
        key = " ".join(sorted(item.body.lower().split()))[:120]
        if key in seen:
            continue
        seen.add(key)
        unique.append(item)
    return unique[:limit]


def _serialise(item: FeedbackItem) -> dict:
    return {
        "body": item.body,
        "citations": item.citations,
        "importance": item.importance,
        "points_impact": item.points_impact,
        "criterion": item.criterion.key if item.criterion else None,
    }


def _resolve_language(evidence: list[Evidence]) -> tuple[str, bool]:
    for item in evidence:
        if item.key == "lang.detected" and item.value:
            language = item.value.get("language") or "en"
            return (language if language not in ("und", "") else "en"), bool(
                item.value.get("rtl")
            )
    for item in evidence:
        if item.key == "ocr.language" and item.value:
            language = item.value.get("detected") or "en"
            return (language if language not in ("und", "") else "en"), bool(
                item.value.get("rtl")
            )
    return "en", False


def evidence_timeline(run) -> list[dict]:
    rows = (
        Evidence.objects.filter(run=run)
        .select_related("step", "asset", "criterion")
        .only(
            "id",
            "created_at",
            "producer",
            "producer_version",
            "step__label",
            "kind",
            "modality",
            "severity",
            "key",
            "summary",
            "value",
            "asset__path",
            "criterion__key",
            "confidence",
            "locator",
            "duration_ms",
            "cost_usd",
        )
        .order_by("created_at")
    )
    return [
        {
            "id": str(row.id),
            "at": row.created_at.isoformat(),
            "producer": f"{row.producer}@{row.producer_version}",
            "step": row.step.label if row.step else None,
            "kind": row.kind,
            "modality": row.modality,
            "severity": row.severity,
            "key": row.key,
            "summary": row.display_summary,
            "asset": row.asset.path if row.asset else None,
            "criterion": row.criterion.key if row.criterion else None,
            "confidence": row.confidence,
            "locator": row.locator,
            "duration_ms": row.duration_ms,
            "cost_usd": str(row.cost_usd),
            "is_deterministic": row.modality
            in (Modality.RULE, Modality.EXECUTION, Modality.STATIC),
        }
        for row in rows
    ]
