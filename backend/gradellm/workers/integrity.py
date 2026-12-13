from __future__ import annotations

import structlog

from gradellm.core.enums import Modality, Severity
from gradellm.detection import authorship, content, perceptual
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import BaseWorker, WorkerContext, WorkerResult, register_worker

logger = structlog.get_logger(__name__)

MIN_WORDS = 60


@register_worker
class AuthorshipWorker(BaseWorker):
    name = "integrity.authorship"
    version = "0.1.0"
    scope = "submission"
    produces = ("integrity.*",)
    estimated_duration_s = 2

    FLAG_SCORE = 0.45
    HOLD_SCORE = 0.7

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        per_asset: list[dict] = []
        weighted = 0.0
        total_weight = 0

        for asset in ctx.assets:
            family = content.family(asset.kind)
            if family == content.IMAGE:
                found = self._inspect_image(asset)
            elif family in (content.CODE, content.TEXT):
                found = self._inspect_written(asset, is_code=family == content.CODE)
            else:
                found = None
            if found is None:
                continue

            entry, weight = found
            per_asset.append(entry)
            weighted += float(entry["score"]) * weight
            total_weight += weight

        if not per_asset:
            evidence.observation(
                "integrity.authorship_not_assessed",
                {"reason": "nothing in this submission carries an authorship signal"},
                summary=(
                    "There was nothing here to assess for authorship - no writing or "
                    "source long enough to read, and no image carrying provenance."
                ),
                modality=Modality.STATIC,
            )
            return WorkerResult(output={"assessed": 0})

        overall = weighted / total_weight if total_weight else 0.0
        per_asset.sort(key=lambda item: -item["score"])
        top = per_asset[0]
        peak = float(top["score"])
        score = max(overall, peak * 0.85)

        thresholds = self._thresholds(ctx)
        evidence.metric(
            "integrity.ai_authorship_score",
            round(score, 3),
            summary=(
                f"Authorship signals score {score:.0%} across {len(per_asset)} file(s); "
                f"{top['path']} is the strongest at {peak:.0%}."
            ),
            normalized=score,
            modality=Modality.STATIC,
            weight=0.0,
            artifacts={"files": per_asset[:20], "thresholds": thresholds},
        )

        if score >= thresholds["hold"]:
            severity = Severity.HIGH
        elif score >= thresholds["flag"]:
            severity = Severity.MEDIUM
        else:
            evidence.satisfaction(
                "integrity.authorship_unremarkable",
                "Nothing in the work carried a mark of having been generated.",
                modality=Modality.STATIC,
                weight=0.0,
            )
            return WorkerResult(output={"assessed": len(per_asset), "score": round(score, 3)})

        details = "; ".join(
            signal["detail"] for signal in top.get("signals", [])[:4] if signal.get("detail")
        )
        evidence.violation(
            "integrity.ai_authored",
            (
                f"{score:.0%} of the authorship signals this looks for are present "
                f"(strongest in {top['path']}, read from its {top.get('how', 'content')}): "
                f"{details}. This is a red flag for a person to review, not a finding - "
                "a careful writer can trip every one of these, and stripping a file's "
                "metadata clears the image ones."
            ),
            severity=severity,
            modality=Modality.STATIC,
            confidence=round(min(0.75, score), 3),
            weight=0.0,
            locator={"path": top["path"], "lines": self._lines(top)},
            artifacts={"files": per_asset[:20], "score": round(score, 3)},
        )

        return WorkerResult(output={"assessed": len(per_asset), "score": round(score, 3)})

    @staticmethod
    def _inspect_written(asset, *, is_code: bool) -> tuple[dict, int] | None:
        text = asset.text or ""
        if not text.strip():
            return None
        report = authorship.inspect(text, is_code=is_code)
        if report.sampled_words < MIN_WORDS and report.score < 0.5:
            return None
        entry = {"path": asset.path, "kind": asset.kind, "how": "writing", **report.as_dict}
        return entry, max(report.sampled_words, MIN_WORDS)

    @staticmethod
    def _inspect_image(asset) -> tuple[dict, int] | None:
        from gradellm.submissions.models import Asset as AssetModel
        from gradellm.submissions.storage import read_asset_bytes

        try:
            data = read_asset_bytes(AssetModel.objects.get(id=asset.id))
        except Exception:
            logger.warning("authorship.image_unreadable", path=asset.path)
            return None

        report = perceptual.provenance(data)
        if report.score <= 0.0:
            return None
        entry = {
            "path": asset.path,
            "kind": asset.kind,
            "how": "file metadata",
            "score": round(report.score, 3),
            "words": 0,
            "signals": [{"key": "provenance", "detail": detail} for detail in report.signals],
            "generator": report.generator,
        }
        return entry, MIN_WORDS

    def _thresholds(self, ctx: WorkerContext) -> dict:
        from gradellm.configuration.resolution import resolve_config
        from gradellm.evaluation.models import EvaluationRun

        run = (
            EvaluationRun.objects.select_related("tenant", "submission__assignment")
            .filter(id=ctx.run_id)
            .first()
        )
        if run is None:
            return {"flag": self.FLAG_SCORE, "hold": self.HOLD_SCORE}
        config = resolve_config(run.tenant, run.submission.assignment)
        rules = config.policy.authorship
        return {"flag": rules.flag_score, "hold": rules.hold_score}

    @staticmethod
    def _lines(report: dict) -> list[int]:
        lines: list[int] = []
        for signal in report.get("signals", []):
            lines.extend(signal.get("lines") or [])
        return sorted(set(lines))[:20]
