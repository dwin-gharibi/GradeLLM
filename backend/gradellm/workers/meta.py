from __future__ import annotations

import os
import re

import structlog

from gradellm.core.enums import Modality, Severity
from gradellm.detection import content, perceptual, plagiarism
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import BaseWorker, WorkerContext, WorkerResult, register_worker

logger = structlog.get_logger(__name__)


@register_worker
class RuleEngineWorker(BaseWorker):
    name = "rules.evaluate"
    version = "0.2.0"
    scope = "submission"
    depends_on = ("code.metrics", "doc.statistics")
    produces = ("rule.*",)
    estimated_duration_s = 1

    reuse_step_output = False

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.evidence.models import Evidence
        from gradellm.rules.engine import evaluate_rules, load_rules
        from gradellm.rules.facts import build_facts
        from gradellm.rules.models import RuleSet

        run_id = ctx.run_id

        rule_sets = list(
            RuleSet.objects.filter(rubrics__runs__id=run_id, is_active=True).distinct()
        )
        inline = ctx.option("rules")
        rules = []
        for rule_set in rule_sets:
            rules.extend(load_rules(rule_set.compiled))
        if inline:
            rules.extend(load_rules(inline))

        if not rules:
            evidence.observation(
                "rules.none_configured",
                {},
                summary="No rule sets are attached to this rubric.",
            )
            return WorkerResult(output={"rules_evaluated": 0})

        prior = list(Evidence.objects.filter(run_id=run_id).exclude(producer=self.name))
        outcomes = []
        for asset in ctx.assets:
            asset_ctx = WorkerContext(
                run_id=ctx.run_id,
                tenant_slug=ctx.tenant_slug,
                assets=ctx.assets,
                criteria=ctx.criteria,
                asset=asset,
                config=ctx.config,
                instructions=ctx.instructions,
                judge_mode=ctx.judge_mode,
            )
            asset_facts = build_facts(asset_ctx, prior)
            for outcome in evaluate_rules(rules, asset_facts):
                outcomes.append((outcome, asset.path))

        passed = failed = skipped = 0
        for outcome, asset_path in outcomes:
            rule = outcome.rule
            key = f"{rule.criterion}.{rule.id}" if rule.criterion else f"rule.{rule.id}"

            if not outcome.applicable:
                skipped += 1
                continue
            if outcome.passed:
                passed += 1
                if rule.success_message:
                    evidence.satisfaction(
                        key,
                        rule.success_message,
                        criterion_key=rule.criterion,
                        asset_path=asset_path,
                        weight=rule.weight,
                    )
                else:
                    evidence.satisfaction(
                        key,
                        f"Rule '{rule.id}' is satisfied.",
                        criterion_key=rule.criterion,
                        asset_path=asset_path,
                        weight=rule.weight,
                    )
            else:
                failed += 1
                evidence.violation(
                    key,
                    rule.message or f"Rule '{rule.id}' was not satisfied.",
                    severity=rule.severity,
                    criterion_key=rule.criterion,
                    asset_path=asset_path,
                    weight=rule.weight,
                    locator={**rule.locator, "path": asset_path},
                )

        logger.info(
            "rules.evaluated", run=run_id, passed=passed, failed=failed, skipped=skipped
        )
        return WorkerResult(
            output={
                "rules_evaluated": passed + failed,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
            }
        )


@register_worker
class SubmissionStructureWorker(BaseWorker):
    name = "structure.inspect"
    version = "0.2.0"
    scope = "submission"
    produces = ("structure.*",)
    estimated_duration_s = 1

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.detection.engine import infer_submission_profile

        paths = [asset.path for asset in ctx.assets]
        profile = infer_submission_profile(paths)

        evidence.observation(
            "structure.profile", profile, summary="Submission structure profile."
        )
        evidence.metric(
            "structure.file_count", len(paths), summary=f"{len(paths)} files submitted"
        )

        checks = [
            (
                "has_readme",
                "structure.readme",
                "A README is present.",
                "No README was found.",
                Severity.MEDIUM,
            ),
            (
                "has_tests",
                "structure.tests",
                "A test suite is present.",
                "No test files were found.",
                Severity.HIGH,
            ),
            (
                "has_license",
                "structure.license",
                "A licence file is present.",
                "No licence file was found.",
                Severity.LOW,
            ),
            (
                "has_ci",
                "structure.ci",
                "A CI configuration is present.",
                "No CI configuration was found.",
                Severity.LOW,
            ),
        ]
        for flag, key, ok_message, bad_message, severity in checks:
            if profile.get(flag):
                evidence.satisfaction(key, ok_message)
            else:
                evidence.violation(key, bad_message, severity=severity)

        top_level = {path.split("/")[0] for path in paths}
        nested = [path for path in paths if "/" in path]
        if len(paths) > 8 and not nested:
            evidence.violation(
                "structure.flat_layout",
                f"All {len(paths)} files sit at the top level with no directory structure.",
                severity=Severity.LOW,
            )
        elif nested:
            evidence.satisfaction(
                "structure.organised",
                f"Files are organised across {len(top_level)} top-level entries.",
            )

        suspicious = [
            path
            for path in paths
            if re.search(r"(^|/)(node_modules|__pycache__|\.venv|venv|dist|build)/", path)
            or path.endswith((".pyc", ".class", ".o", ".DS_Store"))
        ]
        if suspicious:
            evidence.violation(
                "structure.artifacts_committed",
                f"{len(suspicious)} build artefact(s) or dependency file(s) were submitted "
                f"(e.g. {suspicious[0]}).",
                severity=Severity.LOW,
            )

        return WorkerResult(output=profile)


@register_worker
class SimilarityWorker(BaseWorker):
    name = "integrity.similarity"
    version = "0.3.0"
    scope = "submission"
    produces = ("integrity.*",)
    estimated_duration_s = 6

    REPORT_THRESHOLD = 0.55
    IMAGE_THRESHOLD = 0.6
    MIN_RUN_TOKENS = 20
    MIN_TOKENS = 80
    PEER_LIMIT = 200

    reuse_step_output = False

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.submissions.models import Asset

        run = EvaluationRun.objects.select_related("submission__assignment").get(id=ctx.run_id)
        assignment = run.submission.assignment

        exact_matches: list[dict] = []
        for asset in ctx.assets:
            if not asset.content_hash:
                continue
            duplicates = (
                Asset.objects.filter(
                    tenant=run.tenant,
                    content_hash=asset.content_hash,
                    submission__assignment=assignment,
                )
                .exclude(submission=run.submission)
                .select_related("submission__learner")[:5]
            )
            for duplicate in duplicates:
                exact_matches.append(
                    {
                        "path": asset.path,
                        "matched_submission": str(duplicate.submission_id),
                        "matched_learner": str(duplicate.submission.learner or "unknown"),
                        "matched_path": duplicate.path,
                    }
                )

        if exact_matches:
            evidence.violation(
                "integrity.exact_duplicate",
                f"{len(exact_matches)} file(s) are byte-identical to another submission "
                "for this assignment.",
                severity=Severity.HIGH,
                modality=Modality.EXTERNAL,
                confidence=1.0,
                weight=0.0,
                artifacts={"matches": exact_matches[:20]},
            )

        near: list[dict] = []
        for asset in ctx.assets:
            family = content.family(asset.kind)
            if family == content.IMAGE:
                near.extend(self._image_matches(run, assignment, asset))
            elif family in (content.CODE, content.TEXT):
                near.extend(self._written_matches(run, assignment, asset, family))

        near.sort(key=lambda item: -item["similarity"])
        if near:
            top = near[0]
            evidence.violation(
                "integrity.high_similarity",
                self._describe(top),
                severity=Severity.MEDIUM,
                modality=Modality.EXTERNAL,
                confidence=0.6,
                weight=0.0,
                artifacts={"matches": near[:20]},
            )
        elif not exact_matches:
            evidence.satisfaction(
                "integrity.no_matches",
                "No close matches were found against other submissions for this assignment.",
                modality=Modality.EXTERNAL,
            )

        return WorkerResult(
            output={"exact_matches": len(exact_matches), "near_matches": len(near)}
        )

    @staticmethod
    def _describe(match: dict) -> str:
        head = f"{match['path']} is {match['similarity']:.0%} similar to another submission"
        if match.get("method") == "perceptual hashing":
            detail = (
                " by perceptual hash, so re-saving, rescaling or re-cropping it "
                "would not have hidden the match"
            )
        else:
            detail = (
                f" - {match.get('fingerprint_overlap', 0):.0%} of its fingerprints are "
                f"shared and the longest matching run is "
                f"{match.get('longest_run_tokens', 0)} tokens, with names and comments "
                "ignored, so renaming and reformatting would not have hidden it"
            )
        return (
            f"{head}{detail}. This requires human review - shared starter material "
            "produces the same signal."
        )

    def _peers(self, run, assignment, asset, *, only: tuple[str, ...], **exclude):
        from gradellm.submissions.models import Asset

        queryset = Asset.objects.filter(
            tenant=run.tenant,
            submission__assignment=assignment,
            kind=asset.kind,
        ).exclude(submission=run.submission)
        if exclude:
            queryset = queryset.exclude(**exclude)
        return queryset.only(*only)[: self.PEER_LIMIT]

    def _written_matches(self, run, assignment, asset, family: str) -> list[dict]:
        if not asset.text or len(asset.text) < 400:
            return []
        is_code = family == content.CODE
        mine = plagiarism.fingerprint(asset.text, is_code=is_code)
        if len(mine.tokens) < self.MIN_TOKENS:
            return []

        found: list[dict] = []
        peers = self._peers(
            run,
            assignment,
            asset,
            only=("id", "path", "text_content", "submission_id"),
            text_content="",
        )
        for peer in peers:
            comparison = plagiarism.compare(asset.text, peer.text_content, is_code=is_code)
            if comparison.score < self.REPORT_THRESHOLD:
                continue
            if comparison.longest_run < self.MIN_RUN_TOKENS:
                continue
            found.append(
                {
                    "path": asset.path,
                    "kind": asset.kind,
                    "matched_submission": str(peer.submission_id),
                    "matched_path": peer.path,
                    "similarity": round(comparison.score, 3),
                    "method": "fingerprints and token runs",
                    "fingerprint_overlap": comparison.moss,
                    "token_overlap": comparison.jplag,
                    "longest_run_tokens": comparison.longest_run,
                    "regions": comparison.regions[:5],
                }
            )
        return found

    def _image_matches(self, run, assignment, asset) -> list[dict]:
        from gradellm.submissions.models import Asset as AssetModel
        from gradellm.submissions.storage import read_asset_bytes

        try:
            mine = perceptual.hashes(read_asset_bytes(AssetModel.objects.get(id=asset.id)))
        except Exception:
            logger.warning("integrity.image_unreadable", path=asset.path)
            return []

        found: list[dict] = []
        peers = self._peers(
            run, assignment, asset, only=("id", "path", "submission_id", "content_hash")
        )
        for peer in peers:
            if peer.content_hash and peer.content_hash == asset.content_hash:
                continue
            try:
                theirs = perceptual.hashes(read_asset_bytes(peer))
            except Exception:
                continue
            score = perceptual.similarity(mine, theirs)
            if score < self.IMAGE_THRESHOLD:
                continue
            found.append(
                {
                    "path": asset.path,
                    "kind": asset.kind,
                    "matched_submission": str(peer.submission_id),
                    "matched_path": peer.path,
                    "similarity": round(score, 3),
                    "method": "perceptual hashing",
                    "hashes": mine.as_dict,
                    "matched_hashes": theirs.as_dict,
                }
            )
        return found


@register_worker
class JudgePanelWorker(BaseWorker):
    name = "judge.panel"
    version = "0.6.0"
    scope = "criterion"
    pool = "grader"
    depends_on = (
        "sandbox.tests",
        "tests.defined",
        "code.metrics",
        "code.python_ast",
        "doc.statistics",
        "doc.pdf",
        "sheet.inspect",
        "slides.inspect",
        "structure.inspect",
    )
    produces = ("judge.*",)
    estimated_duration_s = 25
    costs_money = True

    EXCERPT_BUDGET = 24_000

    def cache_fields(self, ctx: WorkerContext) -> dict:
        from gradellm.judges.base import judge_registry

        fields = super().cache_fields(ctx)
        judges = [judge_registry.get(name) for name in sorted(self._judge_names(ctx))]
        fields["judges"] = [
            (
                judge.name,
                judge.version,
                getattr(judge, "model_spec", judge.model),
                getattr(judge, "native_media_kinds", ()),
            )
            for judge in judges
        ]
        fields["mode"] = ctx.judge_mode
        fields["media_mode"] = ctx.option("media_mode") or os.getenv(
            "GRADELLM_MEDIA_MODE", "native"
        )
        fields["guardrails"] = self._guardrail_policy()
        return fields

    @staticmethod
    def _guardrail_policy() -> dict:
        from django.conf import settings

        from gradellm.guardrails.base import enabled_names

        options = getattr(settings, "GRADELLM", {})
        return {
            "enabled": sorted(enabled_names()),
            "actions": dict(sorted((options.get("GUARDRAIL_ACTIONS") or {}).items())),
        }

    def _selection(self, ctx: WorkerContext):
        from django.conf import settings

        from gradellm.judges.base import resolve_judges

        requested = ctx.option("judges", settings.GRADELLM.get("DEFAULT_JUDGES")) or []
        return resolve_judges(list(requested))

    def _judge_names(self, ctx: WorkerContext) -> list[str]:
        return self._selection(ctx).selected

    def _report_degraded_panel(self, ctx: WorkerContext, selection) -> None:
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.notifications import emitters

        run = EvaluationRun.objects.select_related("tenant").filter(id=ctx.run_id).first()
        if run is None:
            return
        emitters.judge_unavailable(
            run, unavailable=list(selection.unavailable), using=list(selection.selected)
        )

    def _guard_excerpts(
        self, ctx: WorkerContext, excerpts: list[dict], evidence: EvidenceBuilder
    ) -> tuple[list[dict], bool]:
        from gradellm.guardrails.base import GuardrailContext, record_findings, run_pre_call

        context = GuardrailContext(
            tenant_slug=ctx.tenant_slug,
            run_id=ctx.run_id,
            criterion_key=ctx.criterion.key if ctx.criterion else "",
        )
        guarded: list[dict] = []
        blocked = False

        for excerpt in excerpts:
            body = str(excerpt.get("content") or excerpt.get("text") or "")
            report = run_pre_call(body, context)
            if not report.findings:
                guarded.append(excerpt)
                continue

            path = str(excerpt.get("path") or "")
            for finding in report.findings:
                finding.locator = {**finding.locator, "path": path}
            blocked = blocked or report.blocking is not None
            record_findings(report, evidence, blocked=report.blocking is not None)
            guarded.append({**excerpt, "content": report.text, "text": report.text})

        return guarded, blocked

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.judges.base import judge_registry
        from gradellm.judges.consensus import merge_feedback, run_panel
        from gradellm.scoring.calibration import judge_reliability_multiplier

        criterion = ctx.criterion
        if criterion is None:
            return WorkerResult()

        selection = self._selection(ctx)
        if selection.unavailable:
            evidence.observation(
                "judge.unavailable",
                {"judges": selection.unavailable, "using": selection.selected},
                summary=(
                    f"{', '.join(selection.unavailable)} could not run here "
                    "(not registered, or no credentials configured)."
                ),
            )
            self._report_degraded_panel(ctx, selection)

        judges = [judge_registry.get(name) for name in selection.selected]
        if not judges:
            evidence.error(
                "judge.no_verdict",
                "No requested judge is available. Check credentials and retry the run.",
            )
            return WorkerResult(output={"judges": 0, "blocked": True}, cacheable=False)

        request = self.prepare_request(ctx, judges, evidence)
        if request is None:
            return WorkerResult(output={"judges": 0, "blocked": True}, cacheable=False)
        omitted = []
        if request.media:
            from gradellm.media.attachments import accepts_media

            omitted = [j.name for j in judges if not accepts_media(j, request.media)]
            judges = [j for j in judges if j.name not in omitted]
            if not judges:
                evidence.error(
                    "judge.media_unavailable",
                    "No panel member accepts all the submitted media formats.",
                )
                return WorkerResult(output={"judges": 0, "blocked": True}, cacheable=False)

        from gradellm.evaluation.models import EvaluationRun

        run = EvaluationRun.objects.select_related("tenant", "rubric").get(id=ctx.run_id)
        reliability = {
            judge.model: judge_reliability_multiplier(
                tenant=run.tenant, judge=judge.model, criterion_key=criterion.key
            )
            for judge in judges
        }

        from gradellm.spend.meter import SpendMeter

        result = run_panel(
            judges,
            request,
            strategy=run.rubric.voting_strategy,
            reliability=reliability,
            meter=SpendMeter.for_run(run),
            parallelism=ctx.option("parallelism", 4),
        )

        for verdict in result.verdicts:
            self.record_verdict(criterion, verdict, evidence)

        for failure in result.failures:
            evidence.error("judge.failed", failure)

        for refusal in result.refusals:
            evidence.observation(
                "judge.refused",
                {"detail": refusal},
                summary=f"A judge was not run: {refusal}",
            )

        if not result.verdicts:
            evidence.error(
                "judge.no_verdict",
                "The requested panel returned no verdict for this criterion.",
            )
        else:
            if selection.unavailable or result.failures or result.refusals or omitted:
                evidence.error(
                    "judge.incomplete",
                    f"Only {len(result.verdicts)} of "
                    f"{len(selection.selected) + len(selection.unavailable)} requested "
                    "judges returned a verdict."
                    + (f" Unsupported media for {', '.join(omitted)}." if omitted else ""),
                )
            merged = merge_feedback(result)
            evidence.observation(
                f"judge.{criterion.key}.consensus",
                {
                    "score": result.score,
                    "disagreement": result.disagreement,
                    "breakdown": result.breakdown(),
                    **merged,
                },
                summary=(
                    f"{len(result.verdicts)} judge(s) agreed on "
                    f"{result.score:.1f}/{result.max_score:.0f} "
                    f"(spread {result.disagreement:.2f})"
                ),
                modality=Modality.JUDGE,
            )

        return WorkerResult(
            output={
                "score": result.score,
                "disagreement": result.disagreement,
                "judges": len(result.verdicts),
                "failures": len(result.failures),
                "refused": len(result.refusals),
            },
            cost_usd=float(result.total_cost_usd),
            tokens_used=result.total_tokens,
            cacheable=bool(result.verdicts)
            and not (selection.unavailable or result.failures or result.refusals or omitted),
        )

    def prepare_request(self, ctx: WorkerContext, judges, evidence: EvidenceBuilder):
        from gradellm.judges.base import JudgeRequest

        criterion = ctx.criterion
        excerpts = self._excerpts(ctx)

        from gradellm.media.attachments import MAX_MEDIA_BYTES, MEDIA_TYPES, MediaAttachment
        from gradellm.media.reading import read_media
        from gradellm.workers.base import asset_bytes

        mode = ctx.option("media_mode") or os.getenv("GRADELLM_MEDIA_MODE", "native")
        media = []
        remaining = MAX_MEDIA_BYTES
        eligible = [
            a
            for a in ctx.assets
            if (not criterion.applies_to_kinds or a.kind in criterion.applies_to_kinds)
            and a.mime_type in MEDIA_TYPES
        ]
        native = [j for j in judges if getattr(j, "accepts_native_media", False)]
        if eligible and not native and mode == "native":
            evidence.observation(
                "judge.media_unavailable",
                {"paths": [asset.path for asset in eligible]},
                summary="This panel can use extracted evidence only. Native media requires a multimedia judge.",
            )
        if eligible and (native or mode == "sampled"):
            for asset in eligible:
                if asset.size_bytes <= remaining:
                    data = asset_bytes(asset)
                    if data and len(data) <= remaining:
                        parts, transcript = read_media(
                            MediaAttachment(asset.path, asset.mime_type, data), mode
                        )
                        media.extend(parts)
                        if transcript:
                            excerpts.append({"path": asset.path, "content": transcript})
                        remaining -= len(data)
                        continue
                evidence.error(
                    "judge.media_omitted",
                    f"Native media unavailable for {asset.path} within the 8 MiB panel limit.",
                )
        if (
            eligible
            and not media
            and not any(
                e.get("content", "").strip()
                and not e["content"].startswith("[binary or empty:")
                for e in excerpts
            )
        ):
            evidence.error(
                "judge.media_unavailable",
                "No readable evidence of this recording or image reached the panel.",
            )
            return None
        if media and not native:
            evidence.error(
                "judge.media_unavailable",
                "The panel has no multimedia judge for the visual evidence.",
            )
            return None
        excerpts, blocked = self._guard_excerpts(ctx, excerpts, evidence)
        if blocked:
            return None
        return JudgeRequest(
            media=media,
            criterion_key=criterion.key,
            criterion_title=criterion.title,
            criterion_description=criterion.description,
            max_score=criterion.weight,
            guidance=criterion.judge_prompt,
            anchors=criterion.score_anchors,
            mode=ctx.judge_mode,
            instructions=ctx.instructions,
            excerpts=excerpts,
            facts=self._facts(ctx, criterion.key),
            seed=ctx.seed,
            tenant_slug=ctx.tenant_slug,
            run_id=ctx.run_id,
            cache_salt=ctx.cache_salt,
        )

    def record_verdict(self, criterion, verdict, evidence):
        evidence.judgment(
            f"judge.{criterion.key}",
            score=verdict.score,
            max_score=verdict.max_score,
            reasoning=verdict.reasoning,
            confidence=verdict.confidence,
            judge=verdict.model,
            cost_usd=verdict.cost_usd,
            tokens_used=verdict.tokens_used,
            cache_hit=verdict.from_cache,
            artifacts={
                "strengths": verdict.strengths,
                "weaknesses": verdict.weaknesses,
                "suggestions": verdict.suggestions,
                "citations": verdict.citations,
                **(
                    {"cached_produced_at": verdict.raw.get("cached_produced_at", "")}
                    if verdict.from_cache
                    else {}
                ),
            },
        )
        self._record_response_findings(verdict, evidence)

    @staticmethod
    def _record_response_findings(verdict, evidence: EvidenceBuilder) -> None:
        from gradellm.guardrails.base import (
            GuardrailFinding,
            GuardrailReport,
            record_findings,
        )

        if not verdict.guardrails:
            return
        record_findings(
            GuardrailReport(
                findings=[GuardrailFinding.from_dict(item) for item in verdict.guardrails]
            ),
            evidence,
        )

    def _excerpts(self, ctx: WorkerContext) -> list[dict]:
        criterion = ctx.criterion
        wanted = set(getattr(criterion, "applies_to_kinds", []) or [])
        assets = [a for a in ctx.assets if not wanted or a.kind in wanted]
        from gradellm.evaluation.models import EvaluationStep

        extracted = {}
        if ctx.run_id and assets:
            records = EvaluationStep.objects.filter(
                run_id=ctx.run_id,
                asset_id__in=[a.id for a in assets],
                worker__in=[
                    "doc.pdf",
                    "doc.statistics",
                    "sheet.inspect",
                    "slides.inspect",
                    "media.ocr",
                    "media.transcribe",
                ],
                output__has_key="text",
            )
            extracted = {
                str(asset_id): body
                for asset_id, body in records.values_list("asset_id", "output__text")
                if isinstance(body, str)
            }
        assets = sorted(assets, key=lambda a: -len(extracted.get(a.id) or a.text or ""))

        excerpts: list[dict] = []
        remaining = self.EXCERPT_BUDGET
        for asset in assets:
            if remaining <= 0:
                break
            text = extracted.get(asset.id) or asset.text or ""
            if not text.strip():
                continue
            if len(text) > remaining:
                head = text[: remaining // 2]
                tail = text[-(remaining // 2) :]
                text = (
                    f"{head}\n\n... [{len(text) - remaining} characters omitted] ...\n\n{tail}"
                )
            remaining -= len(text)
            excerpts.append({"path": asset.path, "language": asset.language, "content": text})

        if not excerpts:
            excerpts = [
                {
                    "path": asset.path,
                    "language": asset.language,
                    "content": f"[binary or empty: {asset.mime_type}, {asset.size_bytes} bytes]",
                }
                for asset in assets[:10]
            ]
        return excerpts

    def _facts(self, ctx: WorkerContext, criterion_key: str) -> list[dict]:
        from gradellm.core.enums import EvidenceKind
        from gradellm.evidence.models import Evidence

        rows = (
            Evidence.objects.filter(run_id=ctx.run_id)
            .exclude(kind__in=(EvidenceKind.JUDGMENT, EvidenceKind.ERROR))
            .exclude(modality=Modality.JUDGE)
            .select_related("asset")
            .only(
                "key", "kind", "summary", "value", "normalized_value", "severity", "asset__path"
            )
            .order_by("-weight", "key", "asset__path", "summary")
        )
        from django.db.models import Q

        rows = rows.with_suite_facts(criterion_key).filter(
            Q(criterion__isnull=True) | Q(criterion__key=criterion_key)
        )
        if ctx.criterion and ctx.criterion.applies_to_kinds:
            rows = rows.filter(
                Q(asset__isnull=True) | Q(asset__kind__in=ctx.criterion.applies_to_kinds)
            )
        return [
            {
                "key": row.key,
                "kind": row.kind,
                "summary": row.summary,
                "value": (row.value or {}).get("value"),
                "normalized": row.normalized_value,
                "severity": row.severity,
                "path": row.asset.path if row.asset else None,
            }
            for row in rows[:120]
        ]
