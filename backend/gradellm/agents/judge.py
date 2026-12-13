from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass, replace
from uuid import uuid4

import structlog
from langchain_core.exceptions import ModelRateLimitError
from langchain_core.language_models.chat_models import BaseChatModel

from gradellm.agents.backend import SandboxSessionBackend
from gradellm.agents.checkpoints import open_checkpointer
from gradellm.agents.graph import GraphRuntime, build_evaluation_graph, graph_structure
from gradellm.agents.harness import DEFAULT_RECURSION_LIMIT, AgentHarness
from gradellm.agents.models import (
    DEFAULT_MODEL_SPEC,
    ModelSpec,
    ModelUnavailable,
    backend_available,
    default_model_spec,
    resolve_chat_model,
)
from gradellm.agents.state import (
    EvaluationState,
    commands_run,
    initial_state,
    token_split,
    total_tokens,
)
from gradellm.agents.subagents import SPECIALISTS
from gradellm.agents.workspaces import AgentWorkspaces
from gradellm.core.exceptions import JudgeError, ProviderRateLimited
from gradellm.core.hashing import stable_hash
from gradellm.judges.base import BaseJudge, JudgeRequest, JudgeVerdict
from gradellm.media.attachments import MAX_MEDIA_BYTES, MEDIA_TYPES, MediaAttachment
from gradellm.sandbox.base import SandboxLimits, SandboxSession
from gradellm.tools.actions import ToolContext

logger = structlog.get_logger(__name__)

MAX_NATIVE_FILES = 8


def _validated_media(
    attachments: list[MediaAttachment], supported: tuple[str, ...]
) -> tuple[MediaAttachment, ...]:
    if len(attachments) > MAX_NATIVE_FILES:
        raise JudgeError(f"Submit at most {MAX_NATIVE_FILES} native media files together.")
    total = 0
    for item in attachments:
        if (
            not isinstance(item, MediaAttachment)
            or not isinstance(item.mime_type, str)
            or MEDIA_TYPES.get(item.mime_type) not in {"image_url", "input_audio"}
        ):
            raise JudgeError("Native agent review accepts supported images and audio only.")
        kind = item.mime_type.partition("/")[0]
        if kind not in supported:
            raise JudgeError(f"This agent model does not support native {kind} input.")
        if (
            not isinstance(item.path, str)
            or not item.path.strip()
            or len(item.path) > 512
            or any(ord(c) < 32 for c in item.path)
            or not isinstance(item.data, bytes)
            or not item.data
        ):
            raise JudgeError("Native media needs a valid file name and nonempty file content.")
        total += len(item.data)
        if total > MAX_MEDIA_BYTES:
            raise JudgeError("Native media files together exceed the 8 MiB limit.")
    return tuple(attachments)


LANGGRAPH_LIMITS = SandboxLimits(
    timeout_s=90,
    memory_mb=1024,
    cpus=1.0,
    network=False,
    max_commands=40,
)


@dataclass(slots=True)
class GraphRun:
    state: EvaluationState
    structure: dict
    checkpointer: dict


class LangGraphJudge(BaseJudge):
    name = "langgraph-agentic"
    version = "0.1.0"
    model = ""
    price_per_mtok_in = 0.0
    price_per_mtok_out = 0.0
    supports_vision = False

    max_reflections = 1
    recursion_limit = DEFAULT_RECURSION_LIMIT
    use_structured_output = False

    def __init__(
        self,
        *,
        model_spec: str | None = None,
        llm: BaseChatModel | None = None,
        max_reflections: int | None = None,
        checkpointer: str | None = None,
    ) -> None:
        self._spec = model_spec
        self._llm = llm
        self._checkpointer_kind = checkpointer
        if max_reflections is not None:
            self.max_reflections = max_reflections
        self.model = model_spec or (self.model or default_model_spec())

    @property
    def model_spec(self) -> str:
        return self._spec or default_model_spec()

    @property
    def native_media_kinds(self) -> tuple[str, ...]:
        from django.conf import settings

        configured = settings.GRADELLM.get("AGENT_MODEL")
        if self.name != "langgraph-agentic" or not configured or self.model_spec != configured:
            return ()
        try:
            if ModelSpec.parse(configured).backend not in {"openrouter", "litellm"}:
                return ()
        except ModelUnavailable:
            return ()
        declared = {
            kind.strip() for kind in settings.GRADELLM.get("AGENT_MEDIA_KINDS", "").split(",")
        }
        return tuple(sorted(declared)) if declared <= {"audio", "image"} else ()

    @property
    def accepts_native_media(self) -> bool:
        return bool(self.native_media_kinds)

    def is_available(self) -> bool:
        if self._llm is not None:
            return True
        return backend_available(self.model_spec)[0]

    def unavailable_reason(self) -> str:
        return backend_available(self.model_spec)[1]

    def _chat_model(self, seed: int) -> BaseChatModel:
        if self._llm is not None:
            return self._llm
        return resolve_chat_model(self.model_spec, seed=seed)

    def resolved_model_name(self) -> str:
        if self._llm is not None:
            return getattr(self._llm, "model_name", "") or type(self._llm).__name__
        return _resolved_model_name(self.model_spec)

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        from gradellm.judges.pipeline import guard_judge_request, guard_judge_verdict

        model = self.resolved_model_name()
        guard_judge_request(request, judge=self.name, model=model)
        run = self.run_graph(request, session=None)
        verdict = self.verdict_from(run, request)
        verdict.reasoning = (
            "[No sandbox was available, so this criterion was assessed by "
            "reading the submission rather than running it.]\n\n" + verdict.reasoning
        )
        verdict.confidence = min(verdict.confidence, 0.6)
        guard_judge_verdict(verdict, request, judge=self.name, model=model)
        return verdict

    def judge_with_sandbox(
        self,
        request: JudgeRequest,
        session: SandboxSession,
        context=None,
    ) -> tuple[JudgeVerdict, list[dict]]:
        from gradellm.judges.pipeline import guard_judge_request, guard_judge_verdict

        model = self.resolved_model_name()
        guard_judge_request(request, judge=self.name, model=model)
        run = self.run_graph(request, session=session, context=context)
        verdict = self.verdict_from(run, request)
        guard_judge_verdict(verdict, request, judge=self.name, model=model)
        return verdict, list(run.state.get("transcript") or [])

    def run_graph(
        self,
        request: JudgeRequest,
        *,
        session: SandboxSession | None,
        interrupt_before: list[str] | None = None,
        thread_id: str | None = None,
        context=None,
    ) -> GraphRun:
        media = (
            _validated_media(request.media, getattr(self, "native_media_kinds", ()))
            if request.media
            else ()
        )
        try:
            llm = self._chat_model(request.seed)
        except ModelUnavailable as exc:
            raise JudgeError(f"{self.name}: {exc}") from exc

        with ExitStack() as stack:
            if media:
                from langsmith import tracing_context

                stack.enter_context(tracing_context(enabled=False))
                llm = llm.model_copy(
                    update={"cache": False, "callbacks": None, "verbose": False}
                )
            checkpointer, status = stack.enter_context(
                open_checkpointer("memory" if media else self._checkpointer_kind)
            )
            tenant = _tenant_for(request.tenant_slug)
            team = getattr(context, "extra", {}).get("team", {})
            roster = None
            lead = None
            if team:
                from gradellm.agents.subagents import tenant_specialists

                profiles = {p.name: p for p in tenant_specialists(tenant)}
                available = {s.name: s for s in SPECIALISTS} | profiles
                lead_name = team.get("lead_profile")
                lead = profiles.get(lead_name)
                selected = team.get("subagents") or [
                    name for name in available if name != lead_name
                ]
                if (lead_name and not lead) or any(
                    name not in available or name == lead_name for name in selected
                ):
                    raise JudgeError("A configured agent profile is no longer active.")
                roster = (
                    []
                    if lead and lead.harness == "focused"
                    else [available[name] for name in selected]
                )
            harness = None
            if session is not None:
                context = context or ToolContext(session=session)
                workspaces = AgentWorkspaces(SandboxSessionBackend(session), context, stack)
                backend = (
                    workspaces.for_reviewer(
                        lead.name, lead.sandbox_mode, lead.sandbox_profile_id
                    )
                    if lead
                    else workspaces.shared
                )
                harness = AgentHarness(
                    model=llm,
                    backend=backend,
                    specialists=list(SPECIALISTS) if roster is None else roster,
                    checkpointer=checkpointer,
                    recursion_limit=min(
                        self.recursion_limit,
                        team.get("max_steps", self.recursion_limit),
                        lead.max_steps if lead else self.recursion_limit,
                    ),
                    context=replace(context, session=backend.session),
                    workspaces=workspaces,
                    media=media,
                )
                harness.lead = lead

            thread = stable_hash(
                [
                    request.tenant_slug,
                    request.run_id,
                    self.name,
                    request.criterion_key,
                    thread_id or uuid4().hex,
                ],
                prefix="agent:",
            )
            runtime = GraphRuntime(
                llm=llm,
                harness=harness,
                max_reflections=min(
                    self.max_reflections, team.get("max_reflections", self.max_reflections)
                ),
                thread_id=thread,
                use_structured_output=self.use_structured_output,
                tenant=tenant,
                roster=roster,
                media=media,
            )
            compiled = build_evaluation_graph(
                runtime,
                checkpointer=checkpointer,
                interrupt_before=interrupt_before,
            )

            try:
                state = compiled.invoke(
                    initial_state(
                        request,
                        max_reflections=runtime.max_reflections,
                        sandbox_available=session is not None,
                    ),
                    {"configurable": {"thread_id": thread}},
                )
            except ModelRateLimitError as exc:
                if media:
                    raise ProviderRateLimited(self.name) from None
                raise ProviderRateLimited(self.name) from exc
            except Exception:
                if not media:
                    raise
                raise JudgeError(
                    "Native media review failed. Check the model's input support and file "
                    "formats. No text-only grade was substituted."
                ) from None

            return GraphRun(
                state=state,
                structure=graph_structure(compiled),
                checkpointer=status,
            )

    def verdict_from(self, run: GraphRun, request: JudgeRequest) -> JudgeVerdict:
        state = run.state
        payload = state.get("verdict") or {}
        if not payload:
            notes = "; ".join(state.get("notes") or []) or "no reason was recorded"
            raise JudgeError(f"{self.name}: the graph produced no verdict ({notes})")

        verdict = self.parse_verdict(payload, request)
        verdict.model = self.resolved_model_name()
        verdict.tokens_used = total_tokens(state)
        spent = token_split(state)
        verdict.cost_usd = self.estimate_cost(spent["input_tokens"], spent["output_tokens"])

        commands = commands_run(state)
        verdict.raw = {
            **verdict.raw,
            "graph": run.structure["nodes"],
            "reflections": int(state.get("reflections", 0)),
            "specialists": state.get("specialists") or [],
            "commands_run": commands,
            "transcript_length": len(state.get("transcript") or []),
            "notes": state.get("notes") or [],
            "critique_accepted": (state.get("critique") or {}).get("accepted"),
            "checkpointer": run.checkpointer,
        }

        transcript = state.get("transcript") or []
        succeeded_commands = sum(1 for entry in transcript if entry.get("ok"))
        if commands and succeeded_commands > 0:
            verdict.confidence = min(1.0, verdict.confidence * 1.15)
        if state.get("notes"):
            verdict.reasoning = (
                f"{verdict.reasoning}\n\n[Run notes: " + "; ".join(state["notes"]) + "]"
            )

        logger.info(
            "judge.langgraph.completed",
            criterion=request.criterion_key,
            score=verdict.score,
            commands=commands,
            reflections=verdict.raw["reflections"],
        )
        return verdict


class LangGraphFreeJudge(LangGraphJudge):
    name = "langgraph-free"
    model = DEFAULT_MODEL_SPEC

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("model_spec", self.model)
        super().__init__(**kwargs)


class LangGraphAnthropicJudge(LangGraphJudge):
    name = "langgraph-claude"
    model = "anthropic:claude-sonnet-5"
    price_per_mtok_in = 3.0
    price_per_mtok_out = 15.0
    supports_vision = True
    max_reflections = 2

    def __init__(self, **kwargs) -> None:
        kwargs.setdefault("model_spec", "anthropic:claude-sonnet-5")
        super().__init__(**kwargs)


def _resolved_model_name(spec: str) -> str:
    try:
        return ModelSpec.parse(spec).model
    except ModelUnavailable:
        return spec


def _tenant_for(slug: str):
    if not slug:
        return None
    try:
        from gradellm.tenancy.models import Tenant

        return Tenant.objects.filter(slug=slug).first()
    except Exception:  # pragma: no cover
        return None


__all__ = [
    "LANGGRAPH_LIMITS",
    "GraphRun",
    "LangGraphAnthropicJudge",
    "LangGraphFreeJudge",
    "LangGraphJudge",
]
