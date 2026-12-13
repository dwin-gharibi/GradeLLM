from __future__ import annotations

import re

from django.utils import timezone

from gradellm.core.enums import Modality
from gradellm.evidence.models import Evidence, EvidenceLink
from gradellm.exports.redaction import RedactionPolicy, identifiers_of, identity_for, scrub
from gradellm.i18n.text import detect_language, is_rtl

SCHEMA_VERSION = "1.0"


def _iso(value) -> str:
    return value.isoformat() if value else ""


def _slugish(value: str) -> str:
    cleaned = "".join(char if char.isalnum() or char in "-_" else "-" for char in value)
    return cleaned.strip("-").lower() or "export"


class _Mask:
    def __init__(self, policy: RedactionPolicy, run, *, paths=()):
        learner = run.submission.learner
        self.policy = policy
        self.identity = identity_for(learner, policy)
        self.identifiers = identifiers_of(learner) if policy.anonymise else []
        self.replacement = self.identity["pseudonym"] or "anonymous"
        self.reviewers: set[str] = set()
        self.paths: set[str] = set()
        self.files: dict[str, set[str]] = {}
        if policy.anonymise:
            assets = (run.manifest or {}).get("submission", {})
            inventory = assets.get("assets") if isinstance(assets, dict) else []
            self.paths.update(paths)
            if isinstance(inventory, list):
                self.paths.update(
                    asset["path"]
                    for asset in inventory
                    if isinstance(asset, dict) and isinstance(asset.get("path"), str)
                )
            for name in self.paths:
                word = max(re.findall(r"\w+", name), key=len, default="")
                if word and len(name) > 2:
                    self.files.setdefault(word, set()).add(name)

    def add_reviewers(self, records) -> None:
        if self.policy.anonymise:
            for record in records:
                if isinstance(record, dict):
                    for key in ("actor", "reviewer"):
                        name = record.get(key)
                        if isinstance(name, str) and name:
                            self.reviewers.add(name)

    def text(self, value: str) -> str:
        if not self.policy.anonymise or not value:
            return value
        if self.files:
            candidates: set[str] = set()
            for word in re.finditer(r"\w+", value):
                candidates.update(self.files.get(word[0], ()))
            matches = sorted((p for p in candidates if p in value), key=len, reverse=True)
            if matches:
                parts = re.split("(" + "|".join(map(re.escape, matches)) + ")", value)
                return "".join(
                    self.path(part) if i % 2 else self._prose(part)
                    for i, part in enumerate(parts)
                )
        return self._prose(value)

    def _prose(self, value: str) -> str:
        for reviewer in sorted(self.reviewers, key=len, reverse=True):
            value = re.sub(
                r"(?<!\w)" + re.escape(reviewer) + r"(?!\w)",
                "Reviewer",
                value,
                flags=re.IGNORECASE,
            )
        if self.policy.scrub_free_text:
            if "@" not in value:
                folded = value.casefold()
                if not any(i.casefold() in folded for i in self.identifiers if i):
                    return value
            return scrub(value, self.identifiers, self.replacement)
        return value

    def path(self, value: str) -> str:
        if self.policy.anonymise and value:
            return self.policy.pseudonym(f"path:{value}", prefix="file")
        return value

    def metadata(self, value, field: str = ""):
        if not self.policy.anonymise:
            return value
        if field in {
            "actor",
            "actor_id",
            "reviewer",
            "reviewer_id",
            "username",
            "email",
            "display_name",
            "external_ids",
            "learner_id",
            "api_key",
            "password",
            "secret",
            "token",
            "authorization",
        }:
            return ""
        if isinstance(value, dict):
            result = {}
            for key, child in value.items():
                label = str(key)
                if label in self.paths or "/" in label or "\\" in label:
                    label = self.path(label)
                elif "@" in label or label in self.identifiers:
                    label = self.text(label)
                if label in result:
                    label = self.policy.pseudonym(f"key:{key}", prefix="field")
                result[label] = self.metadata(child, str(key).lower())
            return result
        if isinstance(value, list):
            return [self.metadata(child, field) for child in value]
        if isinstance(value, str):
            if field in {"hash", "fingerprint", "input_hash", "content_hash"} and re.fullmatch(
                r"[a-fA-F0-9]{32,128}", value
            ):
                return value
            if field in {"path", "paths", "file", "filename"} or field.endswith("_path"):
                return self.path(value)
            return self.text(value)
        return value

    def manifest(self, data: dict) -> dict:
        if not self.policy.anonymise:
            return data
        result = dict(data)
        if "options" in result:
            options = result["options"]
            result["options"] = {
                key: options[key]
                for key in (
                    "seed",
                    "judges",
                    "workers",
                    "exclude_workers",
                    "agentic_judges",
                    "max_panel_size",
                    "step_timeout_s",
                    "budget_usd",
                    "no_cache",
                )
                if isinstance(options, dict) and key in options
            }
        return self.metadata(result)


def run_snapshot(run, *, policy: RedactionPolicy | None = None) -> dict:
    policy = policy or RedactionPolicy.identifying()
    submission = run.submission
    assignment = submission.assignment
    rubric = run.rubric

    grade = getattr(run, "grade", None)
    report = getattr(run, "report", None)
    assets = list(submission.assets.all())
    masks = _Mask(policy, run, paths=(asset.path for asset in assets))
    overrides = list(run.overrides.select_related("criterion", "reviewer"))
    masks.add_reviewers({"reviewer": str(item.reviewer or "")} for item in overrides)
    grade_block = _grade_block(grade, masks)

    scores = list(run.criterion_scores.select_related("criterion").order_by("criterion__order"))
    feedback_items = list(
        run.feedback.select_related("criterion").order_by("-importance", "criterion__order")
    )

    language = report.language if report else ""
    if not language:
        language = (
            detect_language(" ".join(item.body for item in feedback_items[:20]))[0] or "en"
        )
    rtl = (
        report.is_rtl if report else is_rtl(" ".join(item.body for item in feedback_items[:20]))
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "run",
        "generated_at": _iso(timezone.now()),
        "redacted": policy.anonymise,
        "filename_stem": f"report-{_slugish(assignment.slug)}-{str(run.id)[:8]}",
        "language": language,
        "is_rtl": bool(rtl),
        "tenant": {"slug": run.tenant.slug, "name": run.tenant.name},
        "run": {
            "id": str(run.id),
            "status": run.status,
            "started_at": _iso(run.started_at),
            "finished_at": _iso(run.finished_at),
            "duration_ms": run.duration_ms,
            "total_cost_usd": float(run.total_cost_usd),
            "total_tokens": run.total_tokens,
            "replay_of": str(run.replay_of_id) if run.replay_of_id else "",
            "manifest": masks.manifest(run.manifest or {}),
        },
        "assignment": {
            "slug": assignment.slug,
            "title": assignment.title,
            "due_at": _iso(assignment.due_at),
        },
        "rubric": {
            "slug": rubric.slug,
            "version": rubric.version,
            "title": rubric.title,
            "fingerprint": rubric.fingerprint,
            "total_points": rubric.total_points,
            "pass_threshold": rubric.pass_threshold,
            "judge_mode": rubric.judge_mode,
        },
        "learner": masks.identity,
        "submission": {
            "id": str(submission.id),
            "attempt": submission.attempt,
            "source": submission.source,
            "submitted_at": _iso(submission.submitted_at),
            "is_late": submission.is_late,
            "assets": [
                {
                    "path": masks.path(asset.path),
                    "kind": asset.kind,
                    "language": asset.language,
                    "size_bytes": asset.size_bytes,
                    "content_hash": asset.content_hash,
                }
                for asset in assets
            ],
        },
        "grade": grade_block,
        "criteria": [_criterion_block(score, masks) for score in scores],
        "feedback": {
            "summary": masks.text(report.summary) if report else "",
            "language": language,
            "is_rtl": bool(rtl),
            "released_at": _iso(report.released_at) if report else "",
            "items": [_feedback_block(item, masks) for item in feedback_items],
        },
        "overrides": [
            {
                "criterion_key": override.criterion.key if override.criterion else "",
                "original_points": override.original_points,
                "new_points": override.new_points,
                "delta": override.delta,
                "reason": masks.text(override.reason),
                "reviewer": "" if policy.anonymise else str(override.reviewer or ""),
                "created_at": _iso(override.created_at),
            }
            for override in overrides
        ],
    }


def _grade_block(grade, masks: _Mask) -> dict:
    if grade is None:
        return {
            "points": 0.0,
            "max_points": 0.0,
            "percentage": 0.0,
            "letter": "",
            "passed": False,
            "confidence": 0.0,
            "interval_low": 0.0,
            "interval_high": 0.0,
            "needs_human_review": False,
            "review_reasons": [],
            "adjustments": [],
            "released_at": "",
            "present": False,
        }
    masks.add_reviewers(grade.adjustments or [])
    return {
        "points": grade.total_points,
        "max_points": grade.max_points,
        "percentage": grade.percentage,
        "letter": grade.letter,
        "passed": grade.passed,
        "confidence": grade.confidence,
        "interval_low": grade.interval_low,
        "interval_high": grade.interval_high,
        "needs_human_review": grade.needs_human_review,
        "review_reasons": masks.metadata(list(grade.review_reasons or [])),
        "adjustments": masks.metadata(list(grade.adjustments or [])),
        "released_at": _iso(grade.released_at),
        "present": True,
    }


def _criterion_block(score, masks: _Mask) -> dict:
    criterion = score.criterion
    return {
        "key": criterion.key,
        "title": criterion.title,
        "description": criterion.description,
        "order": criterion.order,
        "is_critical": criterion.is_critical,
        "points": score.points,
        "max_points": score.max_points,
        "ratio": score.ratio,
        "confidence": score.confidence,
        "interval": score.interval,
        "disagreement": score.disagreement,
        "penalty_applied": score.penalty_applied,
        "bonus_applied": score.bonus_applied,
        "needs_review": score.needs_review,
        "review_reason": masks.text(score.review_reason),
        "breakdown": masks.metadata(score.breakdown or {}),
        "evidence_ids": [str(value) for value in (score.evidence_ids or [])],
    }


def _feedback_block(item, masks: _Mask) -> dict:
    return {
        "sentiment": item.sentiment,
        "criterion_key": item.criterion.key if item.criterion else "",
        "criterion_title": item.criterion.title if item.criterion else "",
        "body": masks.text(item.body),
        "importance": item.importance,
        "points_impact": item.points_impact,
        "language": item.language,
        "is_edited": item.is_edited,
        "citations": [
            masks.metadata({**citation, "summary": str(citation.get("summary", ""))})
            for citation in (item.citations or [])
        ],
    }


EVIDENCE_COLUMNS = (
    "id",
    "created_at",
    "run_id",
    "criterion_key",
    "asset_path",
    "step_worker",
    "step_worker_version",
    "kind",
    "modality",
    "severity",
    "key",
    "summary",
    "value_json",
    "normalized_value",
    "confidence",
    "weight",
    "effective_weight",
    "producer",
    "producer_version",
    "judge",
    "locator_json",
    "input_hash",
    "duration_ms",
    "cost_usd",
    "tokens_used",
    "cache_hit",
    "superseded_by",
)


def evidence_snapshot(run, *, policy: RedactionPolicy | None = None) -> dict:
    policy = policy or RedactionPolicy.identifying()
    rows = list(
        Evidence.objects.filter(run=run)
        .select_related("criterion", "asset", "step")
        .order_by("created_at", "key", "id")
    )
    masks = _Mask(policy, run, paths=(row.asset.path for row in rows if row.asset))
    masks.add_reviewers(row.value for row in rows if row.modality == Modality.HUMAN)
    links = list(
        EvidenceLink.objects.filter(source__run=run)
        .select_related("source", "target")
        .order_by("created_at")
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "evidence",
        "generated_at": _iso(timezone.now()),
        "redacted": policy.anonymise,
        "filename_stem": f"evidence-{str(run.id)[:8]}",
        "columns": list(EVIDENCE_COLUMNS),
        "run": {
            "id": str(run.id),
            "status": run.status,
            "rubric": f"{run.rubric.slug}@{run.rubric.version}",
            "rubric_fingerprint": run.rubric.fingerprint,
            "submission_id": str(run.submission_id),
        },
        "learner": masks.identity,
        "rows": [_evidence_row(row, masks) for row in rows],
        "links": [
            {
                "source": str(link.source_id),
                "target": str(link.target_id),
                "relation": link.relation,
                "note": masks.text(link.note),
            }
            for link in links
        ],
    }


def _evidence_row(row, masks: _Mask) -> dict:
    usage = row.reported_usage
    value = row.value if row.value is not None else {}
    if row.hidden_test:
        value = {key: item for key, item in value.items() if key not in {"stdout", "stderr"}}
        value["hidden"] = True
    return {
        "id": str(row.id),
        "created_at": _iso(row.created_at),
        "run_id": str(row.run_id),
        "criterion_key": row.criterion.key if row.criterion else "",
        "asset_path": masks.path(row.asset.path) if row.asset else "",
        "step_worker": row.step.worker if row.step else "",
        "step_worker_version": row.step.worker_version if row.step else "",
        "kind": row.kind,
        "modality": row.modality,
        "severity": row.severity,
        "key": masks.text(row.key),
        "summary": masks.text(row.display_summary),
        "value_json": masks.metadata(value),
        "normalized_value": row.normalized_value,
        "confidence": row.confidence,
        "weight": row.weight,
        "effective_weight": row.effective_weight,
        "producer": row.producer,
        "producer_version": row.producer_version,
        "judge": row.judge,
        "locator_json": masks.metadata(row.locator or {}),
        "input_hash": row.input_hash,
        **usage,
        "cost_usd": float(usage["cost_usd"]),
        "superseded_by": str(row.superseded_by_id) if row.superseded_by_id else "",
    }


def cohort_snapshot(runs, *, policy: RedactionPolicy | None = None, title: str = "") -> dict:
    policy = policy or RedactionPolicy.identifying()

    runs = list(
        runs.select_related(
            "tenant", "rubric", "grade", "submission__learner", "submission__assignment"
        ).prefetch_related("criterion_scores__criterion")
        if hasattr(runs, "select_related")
        else runs
    )

    columns: dict[str, dict] = {}
    for run in runs:
        for score in run.criterion_scores.all():
            criterion = score.criterion
            columns.setdefault(
                criterion.key,
                {
                    "key": criterion.key,
                    "title": criterion.title,
                    "order": criterion.order,
                    "weight": criterion.weight,
                    "max_points": score.max_points,
                    "is_critical": criterion.is_critical,
                },
            )
    criteria = sorted(columns.values(), key=lambda column: (column["order"], column["key"]))

    assignments = {run.submission.assignment.slug for run in runs}
    assignment = runs[0].submission.assignment if runs else None
    stem = _slugish(assignment.slug if assignment and len(assignments) == 1 else "cohort")

    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "cohort",
        "generated_at": _iso(timezone.now()),
        "redacted": policy.anonymise,
        "filename_stem": f"gradebook-{stem}",
        "title": title
        or (assignment.title if assignment and len(assignments) == 1 else "Cohort gradebook"),
        "tenant": (
            {"slug": runs[0].tenant.slug, "name": runs[0].tenant.name}
            if runs
            else {"slug": "", "name": ""}
        ),
        "assignment": (
            {
                "slug": assignment.slug,
                "title": assignment.title,
                "due_at": _iso(assignment.due_at),
            }
            if assignment and len(assignments) == 1
            else {"slug": "", "title": "", "due_at": ""}
        ),
        "criteria": criteria,
        "rows": [_cohort_row(run, criteria, policy) for run in runs],
    }


def _cohort_row(run, criteria: list[dict], policy: RedactionPolicy) -> dict:
    submission = run.submission
    masks = _Mask(policy, run)
    grade = getattr(run, "grade", None)
    by_key = {score.criterion.key: score for score in run.criterion_scores.all()}

    return {
        "run_id": str(run.id),
        "run_status": run.status,
        "submission_id": str(submission.id),
        "attempt": submission.attempt,
        "submitted_at": _iso(submission.submitted_at),
        "is_late": submission.is_late,
        "assignment_slug": submission.assignment.slug,
        "assignment_title": submission.assignment.title,
        "learner": masks.identity,
        "grade": _grade_block(grade, masks),
        "criteria": {
            column["key"]: (
                {
                    "points": by_key[column["key"]].points,
                    "max_points": by_key[column["key"]].max_points,
                    "ratio": by_key[column["key"]].ratio,
                    "confidence": by_key[column["key"]].confidence,
                    "needs_review": by_key[column["key"]].needs_review,
                }
                if column["key"] in by_key
                else {
                    "points": None,
                    "max_points": column["max_points"],
                    "ratio": None,
                    "confidence": None,
                    "needs_review": False,
                }
            )
            for column in criteria
        },
    }
