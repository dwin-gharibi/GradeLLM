from __future__ import annotations

import time

import structlog

from gradellm.core.enums import EvidenceKind, Modality
from gradellm.core.exceptions import JudgeError, WorkerError
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.media.attachments import (
    MAX_MEDIA_BYTES,
    MEDIA_TYPES,
    MediaAttachment,
    accepts_media,
)
from gradellm.tools.actions import ToolContext
from gradellm.workers.agent_inputs import (
    EXCERPT_BUDGET,
    agent_excerpts,
    agent_review_enabled,
    available_agents,
    configured_agents,
)
from gradellm.workers.base import BaseWorker, WorkerContext, WorkerResult

logger = structlog.get_logger(__name__)


def _agent_media(ctx: WorkerContext) -> list[MediaAttachment]:
    from gradellm.agents.judge import MAX_NATIVE_FILES
    from gradellm.core.hashing import hash_bytes
    from gradellm.workers.base import asset_bytes

    team = ctx.option("team", {})
    if not (team.get("enabled") and team.get("native_media")):
        return []
    kinds = ctx.criterion.applies_to_kinds
    assets = [
        asset
        for asset in ctx.assets
        if (not kinds or asset.kind in kinds)
        and (
            asset.kind in {"image", "audio"} or asset.mime_type.startswith(("image/", "audio/"))
        )
    ]
    if (
        len(assets) > MAX_NATIVE_FILES
        or sum(asset.size_bytes for asset in assets) > MAX_MEDIA_BYTES
    ):
        raise JudgeError(
            "Agent review supports up to 8 images or recordings and 8 MiB in total."
        )
    remaining = MAX_MEDIA_BYTES
    media = []
    for asset in assets:
        if MEDIA_TYPES.get(asset.mime_type) not in {"image_url", "input_audio"}:
            raise JudgeError("Use PNG, JPEG, WebP, GIF, WAV or MP3 for native agent review.")
        try:
            data = asset_bytes(asset)
        except WorkerError:
            raise JudgeError("An original image or audio file could not be read.") from None
        if (
            not data
            or len(data) != asset.size_bytes
            or len(data) > remaining
            or hash_bytes(data) != asset.content_hash
        ):
            raise JudgeError(
                "An original media file could not be verified. Re-upload the submission."
            )
        remaining -= len(data)
        media.append(MediaAttachment(asset.path, asset.mime_type, data))
    return media


class LangGraphAgentWorker(BaseWorker):
    name = "agent.langgraph"
    version = "0.5.0"
    scope = "criterion"
    pool = "agent"
    depends_on = ("sandbox.tests", "tests.defined", "code.metrics", "structure.inspect")
    produces = ("judge.*", "agent.graph", "agent.transcript", "agent.findings")
    estimated_duration_s = 240
    costs_money = True

    def matches(self, asset) -> bool:
        return True

    def cache_fields(self, ctx: WorkerContext) -> dict:
        from gradellm.graders.models import GraderProfile, SandboxProfile, WorkspaceExtension
        from gradellm.judges.base import judge_available
        from gradellm.sandbox.providers import sandbox_cache_identity
        from gradellm.testing.selection import suite_cache_identity

        fields = super().cache_fields(ctx)
        if self._is_enabled(ctx):
            fields["suites"] = suite_cache_identity(ctx.run_id)
        fields["requested"] = self._judge_names(ctx)
        fields["judges"] = [
            (
                judge.name,
                judge.version,
                getattr(judge, "model_spec", judge.model),
                judge_available(judge),
                getattr(judge, "native_media_kinds", ()),
            )
            for judge in configured_agents(fields["requested"])
        ]
        from django.conf import settings

        fields["visual"] = settings.GRADELLM.get("VISUAL_SANDBOX", False)
        fields["sandbox"] = sandbox_cache_identity()
        fields["mode"] = ctx.judge_mode
        fields["profiles"] = list(
            GraderProfile.objects.filter(tenant__slug=ctx.tenant_slug, is_active=True)
            .order_by("slug")
            .values_list("slug", "updated_at", "skills")
        )
        fields["reviewer_sandboxes"] = [
            (
                str(profile.pk),
                profile.updated_at,
                profile.is_active,
                profile.driver(ctx.tenant_slug),
            )
            for profile in SandboxProfile.objects.filter(
                tenant__slug=ctx.tenant_slug, reviewers__is_active=True
            )
            .order_by("pk")
            .distinct()
        ]
        fields["extensions"] = list(
            WorkspaceExtension.objects.filter(tenant__slug=ctx.tenant_slug, is_active=True)
            .order_by("pk")
            .values_list("pk", "updated_at", "kind")
        )
        if (
            fields["reviewer_sandboxes"]
            or any(kind == "mcp" for _, _, kind in fields["extensions"])
            or any(
                {"web_fetch", "web_search"}.intersection(skills or [])
                for _, _, skills in fields["profiles"]
            )
        ):
            fields["external_run"] = ctx.run_id
        return fields

    def _judge_names(self, ctx: WorkerContext) -> list[str]:
        from django.conf import settings

        defaults = settings.GRADELLM.get("LANGGRAPH_JUDGES") or ["langgraph-agentic"]
        requested = ctx.option("langgraph_judges", defaults)
        return list(dict.fromkeys(requested or []))

    def _is_enabled(self, ctx: WorkerContext) -> bool:
        return agent_review_enabled(self.name, ctx)

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        from gradellm.agents.judge import LANGGRAPH_LIMITS
        from gradellm.judges.base import JudgeRequest
        from gradellm.sandbox.providers import session_for_worker

        criterion = ctx.criterion
        if criterion is None or not self._is_enabled(ctx):
            return WorkerResult(output={"skipped": True})

        available = available_agents(self._judge_names(ctx), evidence, "agent.unavailable")
        if not available:
            return WorkerResult(output={"available": False}, cacheable=False)

        try:
            media = _agent_media(ctx)
            if media:
                compatible = [judge for judge in available if accepts_media(judge, media)]
                if not compatible:
                    raise JudgeError(
                        "No configured agent accepts all the images and audio for this criterion."
                    )
                if len(compatible) < len(available):
                    evidence.error(
                        "agent.media_unavailable",
                        "Some requested reviewers cannot process all the required media.",
                        detail={
                            "unavailable": [j.name for j in available if j not in compatible]
                        },
                    )
                available = compatible
        except JudgeError as exc:
            evidence.error("agent.media_unavailable", str(exc))
            return WorkerResult(
                output={"available": False, "error": "media_unavailable"}, cacheable=False
            )
        request = JudgeRequest(
            media=media,
            tenant_slug=ctx.tenant_slug,
            run_id=ctx.run_id,
            cache_salt=ctx.cache_salt,
            criterion_key=criterion.key,
            criterion_title=criterion.title,
            criterion_description=criterion.description,
            max_score=criterion.weight,
            guidance=criterion.judge_prompt,
            anchors=criterion.score_anchors,
            mode=ctx.judge_mode,
            instructions=ctx.instructions,
            excerpts=agent_excerpts(ctx),
            facts=self._facts(ctx),
            seed=ctx.seed,
        )

        session = session_for_worker(ctx, limits=LANGGRAPH_LIMITS)
        if session is None:
            if ctx.option("team", {}):
                evidence.error(
                    "agent.no_sandbox",
                    "The configured team requires its approved sandbox. No review was run.",
                )
                return WorkerResult(
                    output={"available": False, "error": "sandbox_required"}, cacheable=False
                )
            evidence.observation(
                "agent.no_sandbox",
                {},
                summary=(
                    "No sandbox is available, so the agent assessed this "
                    "criterion by reading rather than by running it."
                ),
            )
            return self._run_without_sandbox(ctx, evidence, available, request)

        try:
            with session:
                return self._run_with_sandbox(ctx, evidence, available, request, session)
        except Exception as exc:
            evidence.error("agent.sandbox_failed", f"The sandbox failed: {exc}")
            return WorkerResult(output={"available": False, "error": str(exc)}, cacheable=False)

    def _run_with_sandbox(self, ctx, evidence, judges, request, session) -> WorkerResult:
        criterion = ctx.criterion
        total_cost = 0.0
        total_tokens = 0
        scores: list[float] = []
        meter = self._meter(ctx)

        for judge in judges:
            decision = meter.guard(judge.name)
            if not decision.allowed:
                self._record_refusal(evidence, judge, decision)
                continue

            started = time.perf_counter()
            try:
                context = ToolContext.from_worker(ctx, session=session)
                context.extra["team"] = ctx.option("team", {})
                verdict, transcript = judge.judge_with_sandbox(request, session, context)
                for index, snapshot in enumerate(context.extra.get("frames", [])):
                    evidence.artifact(
                        f"agent.screen.{criterion.key}.{index}",
                        summary=f"Desktop step {index+1}",
                        artifacts=snapshot,
                    )
            except Exception as exc:
                self._record_error(meter, judge, started)
                evidence.error("agent.failed", f"{judge.name}: {exc}")
                continue

            meter.record(judge.name, verdict=verdict, latency_s=time.perf_counter() - started)
            scores.append(verdict.score)
            total_cost += float(verdict.cost_usd)
            total_tokens += verdict.tokens_used
            self._record(evidence, criterion, judge, verdict, transcript, session.provider)

        return WorkerResult(
            output={
                "available": bool(scores),
                "judges": len(scores),
                "mean_score": round(sum(scores) / len(scores), 2) if scores else None,
                "sandbox": session.provider,
            },
            cost_usd=total_cost,
            tokens_used=total_tokens,
            cacheable=len(scores) == len(self._judge_names(ctx)),
        )

    def _run_without_sandbox(self, ctx, evidence, judges, request) -> WorkerResult:
        criterion = ctx.criterion
        total_cost = 0.0
        total_tokens = 0
        scores: list[float] = []
        meter = self._meter(ctx)

        for judge in judges:
            decision = meter.guard(judge.name)
            if not decision.allowed:
                self._record_refusal(evidence, judge, decision)
                continue

            started = time.perf_counter()
            try:
                verdict = judge.judge(request)
            except Exception as exc:
                self._record_error(meter, judge, started)
                evidence.error("agent.failed", f"{judge.name}: {exc}")
                continue
            meter.record(judge.name, verdict=verdict, latency_s=time.perf_counter() - started)
            scores.append(verdict.score)
            total_cost += float(verdict.cost_usd)
            total_tokens += verdict.tokens_used
            self._record(evidence, criterion, judge, verdict, [], "none")

        return WorkerResult(
            output={
                "available": bool(scores),
                "judges": len(scores),
                "sandbox": None,
                "mean_score": round(sum(scores) / len(scores), 2) if scores else None,
            },
            cost_usd=total_cost,
            tokens_used=total_tokens,
            cacheable=False,
        )

    def _meter(self, ctx: WorkerContext):
        from gradellm.spend.meter import SpendMeter

        return SpendMeter.for_run_id(ctx.run_id)

    @staticmethod
    def _record_refusal(evidence, judge, decision) -> None:
        evidence.error(
            "agent.refused",
            f"{judge.name} was not run: {decision.reason}",
            detail={"judge": judge.name, "detail": decision.reason},
        )

    @staticmethod
    def _record_error(meter, judge, started: float) -> None:
        from gradellm.spend.models import CallOutcome

        meter.record_failure(
            judge.name, latency_s=time.perf_counter() - started, outcome=CallOutcome.ERROR
        )

    def _record(self, evidence, criterion, judge, verdict, transcript, provider) -> None:
        raw = verdict.raw or {}

        evidence.judgment(
            f"judge.{criterion.key}",
            score=verdict.score,
            max_score=verdict.max_score,
            reasoning=verdict.reasoning,
            confidence=verdict.confidence,
            judge=verdict.model,
            cost_usd=verdict.cost_usd,
            tokens_used=verdict.tokens_used,
            weight=1.5 if raw.get("commands_run") else 1.0,
            artifacts={
                "strengths": verdict.strengths,
                "weaknesses": verdict.weaknesses,
                "suggestions": verdict.suggestions,
                "citations": verdict.citations,
                "commands_run": raw.get("commands_run", 0),
                "specialists": raw.get("specialists", []),
                "reflections": raw.get("reflections", 0),
            },
        )

        evidence.artifact(
            f"agent.transcript.{criterion.key}",
            summary=(
                f"{judge.name} ran {raw.get('commands_run', 0)} command(s) across "
                f"{len(transcript)} tool call(s) via "
                f"{', '.join(raw.get('specialists') or []) or 'no specialists'}."
            ),
            artifacts={
                "judge": judge.name,
                "model": verdict.model,
                "sandbox": provider,
                "transcript": transcript,
            },
        )

        evidence.artifact(
            f"agent.graph.{criterion.key}",
            summary=(
                f"The evaluation graph ran {len(raw.get('graph') or [])} node(s) "
                f"with {raw.get('reflections', 0)} reflection(s); checkpointing "
                f"was {raw.get('checkpointer', {}).get('kind', 'unknown')}."
            ),
            artifacts={
                "nodes": raw.get("graph", []),
                "checkpointer": raw.get("checkpointer", {}),
                "critique_accepted": raw.get("critique_accepted"),
                "notes": raw.get("notes", []),
            },
        )

        for note in raw.get("notes") or []:
            evidence.observation(
                "agent.note",
                {"judge": judge.name, "note": note},
                summary=note,
                modality=Modality.DERIVED,
            )

    def _facts(self, ctx: WorkerContext) -> list[dict]:
        from gradellm.evidence.models import Evidence

        rows = (
            Evidence.objects.filter(run_id=ctx.run_id)
            .with_suite_facts(ctx.criterion.key)
            .exclude(kind__in=(EvidenceKind.JUDGMENT, EvidenceKind.ERROR))
            .exclude(modality=Modality.JUDGE)
            .order_by("-weight")[:60]
        )
        return [
            {
                "key": row.key,
                "kind": row.kind,
                "summary": row.summary,
                "value": (row.value or {}).get("value"),
                "normalized": row.normalized_value,
            }
            for row in rows
        ]


__all__ = ["EXCERPT_BUDGET", "LangGraphAgentWorker"]
