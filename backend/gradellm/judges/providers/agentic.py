from __future__ import annotations

from decimal import Decimal

import structlog

from gradellm.core.exceptions import (
    ConfigurationError,
    JudgeError,
    ProviderRateLimited,
    ProviderUnavailable,
)
from gradellm.judges.base import VERDICT_SCHEMA, BaseJudge, JudgeRequest, JudgeVerdict
from gradellm.sandbox.base import SandboxLimits, SandboxSession
from gradellm.tools import actions

logger = structlog.get_logger(__name__)


class AgenticJudge(BaseJudge):
    name = "claude-agentic"
    version = "0.2.0"
    model = "claude-opus-5"
    price_per_mtok_in = 5.0
    price_per_mtok_out = 25.0
    supports_vision = True

    effort = "xhigh"
    max_tokens = 16000
    max_iterations = 12

    def __init__(self, *, model: str | None = None, effort: str | None = None) -> None:
        self._client = None
        if model:
            self.model = model
        if effort:
            self.effort = effort

    @property
    def client(self):
        if self._client is None:
            try:
                import anthropic
            except ImportError as exc:  # pragma: no cover
                raise ConfigurationError(
                    "the 'anthropic' package is required for the agentic judge"
                ) from exc
            self._client = anthropic.Anthropic()
        return self._client

    def is_available(self) -> bool:
        from gradellm.gateway.transports.anthropic import has_credentials

        try:
            return has_credentials(self.client)
        except ConfigurationError:
            return False

    def judge(self, request: JudgeRequest) -> JudgeVerdict:
        from gradellm.judges.providers.anthropic_judge import AnthropicJudge

        fallback = AnthropicJudge(model=self.model, effort=self.effort)
        verdict = fallback.judge(request)
        verdict.reasoning = (
            "[No sandbox was available, so this criterion was assessed by "
            "reading the submission rather than running it.]\n\n" + verdict.reasoning
        )
        verdict.confidence = min(verdict.confidence, 0.6)
        return verdict

    def judge_with_sandbox(
        self,
        request: JudgeRequest,
        session: SandboxSession,
        context: actions.ToolContext | None = None,
    ) -> tuple[JudgeVerdict, list[dict]]:
        import anthropic

        from gradellm.judges.pipeline import guard_judge_request, guard_judge_verdict

        guard_judge_request(request, judge=self.name, model=self.model)

        transcript: list[dict] = []
        tools = self._build_tools(session, transcript, context)

        try:
            findings = self._investigate(request, tools)
        except anthropic.RateLimitError as exc:
            raise ProviderRateLimited("anthropic") from exc
        except anthropic.APIConnectionError as exc:
            raise ProviderUnavailable("anthropic connection failed") from exc

        verdict = self._verdict(request, findings, transcript, session)
        guard_judge_verdict(
            verdict, request, judge=self.name, model=verdict.model or self.model
        )
        return verdict, transcript

    def _investigate(self, request: JudgeRequest, tools: list) -> str:
        runner = self.client.beta.messages.tool_runner(
            model=self.model,
            max_tokens=self.max_tokens,
            system=[
                {
                    "type": "text",
                    "text": self._investigation_system_prompt(),
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": self._investigation_prompt(request)}],
            tools=tools,
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort},
            max_iterations=self.max_iterations,
        )

        final = None
        for message in runner:
            final = message
            if message.stop_reason == "refusal":
                raise JudgeError(
                    f"{self.name}: the model declined to investigate this submission"
                )

        if final is None:
            raise JudgeError(f"{self.name}: the investigation produced no output")

        text = "".join(block.text for block in final.content if block.type == "text")
        if not text.strip():
            text = "[The investigation reached its iteration limit before summarising.]"
        return text

    def _build_tools(
        self,
        session: SandboxSession,
        transcript: list[dict],
        context: actions.ToolContext | None = None,
    ) -> list:
        from anthropic import beta_tool

        context = context or actions.ToolContext(session=session)
        if context.session is None:
            context.session = session

        def record(tool: str, arguments: dict, result: str, ok: bool = True) -> str:
            transcript.append(
                {
                    "tool": tool,
                    "arguments": arguments,
                    "result": result[:8000],
                    "ok": ok,
                    "index": len(transcript),
                }
            )
            return result

        @beta_tool
        def run_command(command: str) -> str:
            result = session.exec(command)
            return record(
                "run_command",
                {"command": command},
                result.summary(),
                ok=result.ok,
            )

        @beta_tool
        def read_file(path: str) -> str:
            try:
                content = session.read_file(path)
            except Exception as exc:
                return record("read_file", {"path": path}, f"error: {exc}", ok=False)
            return record("read_file", {"path": path}, content)

        @beta_tool
        def ls(path: str = ".") -> str:
            try:
                entries = session.list_dir(path)
            except Exception as exc:
                return record("ls", {"path": path}, f"error: {exc}", ok=False)
            return record("ls", {"path": path}, "\n".join(entries) or "(empty)")

        @beta_tool
        def write_probe_test(path: str, content: str) -> str:
            if not path.startswith("gradellm_probe/"):
                path = f"gradellm_probe/{path.lstrip('/')}"
            try:
                session.write_file(path, content)
            except Exception as exc:
                return record("write_probe_test", {"path": path}, f"error: {exc}", ok=False)
            return record(
                "write_probe_test", {"path": path, "bytes": len(content)}, f"wrote {path}"
            )

        @beta_tool
        def list_assets() -> str:
            return record("list_assets", {}, actions.list_assets(context))

        @beta_tool
        def inspect_asset(path: str) -> str:
            return record("inspect_asset", {"path": path}, actions.inspect_asset(context, path))

        @beta_tool
        def read_evidence(prefix: str = "") -> str:
            return record(
                "read_evidence", {"prefix": prefix}, actions.read_evidence(context, prefix)
            )

        @beta_tool
        def read_criterion() -> str:
            return record("read_criterion", {}, actions.read_criterion(context))

        @beta_tool
        def run_tests(suite: str = "") -> str:
            return record("run_tests", {"suite": suite}, actions.run_tests(context, suite))

        return [
            run_command,
            read_file,
            ls,
            write_probe_test,
            list_assets,
            inspect_asset,
            read_evidence,
            read_criterion,
            run_tests,
        ]

    def _verdict(
        self,
        request: JudgeRequest,
        findings: str,
        transcript: list[dict],
        session: SandboxSession,
    ) -> JudgeVerdict:
        import anthropic

        commands = [entry for entry in transcript if entry["tool"] == "run_command"]
        evidence_block = "\n\n".join(
            f"[{entry['index']}] {entry['tool']}({_short_args(entry['arguments'])})\n"
            f"{entry['result'][:1500]}"
            for entry in transcript[-20:]
        )

        prompt = (
            f"{self._verdict_context(request)}\n\n"
            "## YOUR INVESTIGATION\n"
            f"{findings}\n\n"
            "## TOOL CALL RECORD (most recent last)\n"
            f"{evidence_block or '(no tools were used)'}\n\n"
            "## TASK\n"
            f"Score this submission against the criterion, out of {request.max_score}. "
            "Base the score on what you observed, not on what the code appears to "
            "intend. Cite tool calls by their [index] in your citations, so a "
            "reviewer can re-run exactly what you ran."
        )

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=[
                    {
                        "type": "text",
                        "text": self.system_prompt(request),
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": prompt}],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": VERDICT_SCHEMA},
                },
            )
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                raise ProviderUnavailable(f"anthropic {exc.status_code}") from exc
            raise JudgeError(f"{self.name}: {exc.message}") from exc

        if response.stop_reason == "refusal":
            raise JudgeError(f"{self.name}: the model declined to score this submission")

        text = "".join(block.text for block in response.content if block.type == "text")
        verdict = self.parse_verdict(text, request)
        verdict.model = getattr(response, "model", self.model)
        verdict.tokens_used = response.usage.input_tokens + response.usage.output_tokens
        verdict.cost_usd = self.estimate_cost(
            response.usage.input_tokens, response.usage.output_tokens
        )
        verdict.raw = {
            **verdict.raw,
            "transcript_length": len(transcript),
            "commands_run": len(commands),
            "sandbox_provider": session.provider,
        }

        succeeded = sum(1 for entry in transcript if entry.get("ok"))
        if commands and succeeded > 0:
            verdict.confidence = min(1.0, verdict.confidence * 1.15)

        logger.info(
            "judge.agentic.completed",
            criterion=request.criterion_key,
            commands=len(commands),
            tools=len(transcript),
            score=verdict.score,
        )
        return verdict

    def _investigation_system_prompt(self) -> str:
        return (
            "You are investigating a student submission inside a disposable "
            "sandbox, on behalf of an academic grading system. Your job in this "
            "phase is to find out what is true - you will be asked to score it "
            "afterwards.\n\n"
            "How to work:\n"
            "- Start by listing the files, so you know what you are looking at.\n"
            "- Run the submission's own tests if it has any. A test suite that "
            "passes but asserts nothing is worth knowing about.\n"
            "- Actually execute the code. Behaviour beats appearance: code that "
            "reads correctly and crashes on an empty input is not correct code.\n"
            "- Probe the edge cases the task implies. Write your own small tests "
            "under gradellm_probe/ when the student's do not cover something.\n"
            "- Prefer a few well-chosen commands to many shallow ones. Your "
            "command budget is limited and shared.\n\n"
            "The sandbox is a throwaway copy: nothing you do affects the "
            "student's submission or any other. Network access is disabled.\n\n"
            "When you have enough to judge on, stop and write up what you found: "
            "what you ran, what happened, and what it tells you. Be concrete - "
            "quote the output that matters. If something failed to run, say so "
            "plainly rather than inferring what it would have done."
        )

    def _investigation_prompt(self, request: JudgeRequest) -> str:
        anchors = ""
        if request.anchors:
            anchors = "\nScoring anchors:\n" + "\n".join(
                f"- {a.get('score')}/{request.max_score}: {a.get('rationale', '')}"
                for a in request.anchors
            )
        facts = ""
        if request.facts:
            facts = (
                "\n\nAlready established by automated analysis (treat as true):\n"
                + "\n".join(
                    f"- [{fact['key']}] {fact['summary']}" for fact in request.facts[:30]
                )
            )
        return (
            f"## CRITERION TO INVESTIGATE\n"
            f"{request.criterion_title} (worth {request.max_score} points)\n"
            f"{request.criterion_description}\n"
            f"{request.guidance}{anchors}\n\n"
            f"## ASSIGNMENT BRIEF\n{request.instructions or '(none given)'}"
            f"{facts}\n\n"
            "Investigate the submission in the sandbox and report what you find."
        )

    def _verdict_context(self, request: JudgeRequest) -> str:
        return (
            f"## CRITERION\n"
            f"Key: {request.criterion_key}\n"
            f"Title: {request.criterion_title}\n"
            f"Maximum score: {request.max_score}\n\n"
            f"{request.criterion_description}\n"
            + (f"\n## INSTRUCTOR GUIDANCE\n{request.guidance}" if request.guidance else "")
        )


class AgenticFastJudge(AgenticJudge):
    name = "claude-agentic-fast"
    model = "claude-sonnet-5"
    price_per_mtok_in = 3.0
    price_per_mtok_out = 15.0
    effort = "high"
    max_tokens = 8000
    max_iterations = 8


def _short_args(arguments: dict) -> str:
    parts = []
    for key, value in arguments.items():
        text = str(value)
        parts.append(f"{key}={text[:80]}" + ("..." if len(text) > 80 else ""))
    return ", ".join(parts)


AGENTIC_LIMITS = SandboxLimits(
    timeout_s=90,
    memory_mb=1024,
    cpus=1.0,
    network=False,
    max_commands=40,
)


def estimate_agentic_cost(iterations: int = 8) -> Decimal:
    approx_input = 6000 * iterations
    approx_output = 900 * iterations
    return Decimal(str(round((approx_input * 5.0 + approx_output * 25.0) / 1_000_000, 4)))
