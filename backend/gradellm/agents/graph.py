from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

import structlog
from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.graph import END, START, StateGraph

from gradellm.agents.harness import (
    MEDIA_INSTRUCTIONS,
    AgentHarness,
    media_content,
    reject_media_echo,
)
from gradellm.agents.state import EvaluationState
from gradellm.agents.subagents import SPECIALISTS, select_specialists
from gradellm.judges.base import VERDICT_SCHEMA, extract_json
from gradellm.media.attachments import MediaAttachment

logger = structlog.get_logger(__name__)

TEST_MARKERS = (
    "pytest.ini",
    "pyproject.toml",
    "setup.cfg",
    "tox.ini",
    "package.json",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "build.gradle",
    "Gemfile",
)

DOC_MARKERS = ("README.md", "README.rst", "README.txt", "README", "docs")

VERDICT_TRANSCRIPT_ENTRIES = 20


@dataclass(slots=True)
class GraphRuntime:
    llm: BaseChatModel
    harness: AgentHarness | None = None
    max_reflections: int = 1
    thread_id: str = "gradellm-agent"
    tenant: Any = None
    roster: list | None = None
    use_structured_output: bool = False
    media: tuple[MediaAttachment, ...] = field(default=(), repr=False)


def _available_specialists(runtime: GraphRuntime) -> list:
    from gradellm.agents.subagents import tenant_specialists

    if runtime.roster is not None:
        return runtime.roster
    available = list(SPECIALISTS)
    for specialist in tenant_specialists(getattr(runtime, "tenant", None)):
        available = [s for s in available if s.name != specialist.name] + [specialist]
    return available


def plan_node(state: EvaluationState, runtime: GraphRuntime) -> dict:
    available = _available_specialists(runtime)
    catalogue = "\n".join(f"- {s.name}: {s.description}" for s in available)
    system = (
        "You plan investigations for an academic grading system. You do not "
        "grade anything and you do not have tools; another step does the work. "
        "Reply with a single JSON object and nothing else:\n"
        '{"questions": ["..."], "specialists": ["..."]}\n'
        "questions: between two and five specific, checkable questions whose "
        "answers would settle this criterion. Prefer questions that running the "
        "submission can answer over questions that only reading can.\n"
        "specialists: the reviewers worth spending budget on, from the list "
        "given. Choosing fewer is better than choosing all of them."
    )
    user = (
        f"{_criterion_block(state)}\n\n"
        f"## AVAILABLE REVIEWERS\n{catalogue}\n"
        f"{_facts_block(state)}"
    )

    text, usage = _ask(runtime.llm, system, user)
    parsed = extract_json(text, required_key="questions") or {}

    questions = [
        str(item).strip() for item in parsed.get("questions") or [] if str(item).strip()
    ]
    requested = [str(item).strip() for item in parsed.get("specialists") or []]
    notes: list[str] = []

    if not questions:
        questions = _default_questions(state)
        notes.append("The planner returned no usable questions; a default plan was used.")

    if runtime.roster is not None:
        chosen = [s for s in available if s.name in requested]
        if not chosen:
            text = _criterion_text(state).lower()
            chosen = [s for s in available if any(t in text for t in s.triggers)] or available[
                :1
            ]
    else:
        chosen = select_specialists(
            _criterion_text(state), requested, tenant=getattr(runtime, "tenant", None)
        )
    specialists = [s.name for s in available if s in chosen]

    logger.info(
        "agents.graph.planned",
        criterion=state.get("criterion_key"),
        questions=len(questions),
        specialists=specialists,
    )
    return {
        "plan": questions,
        "specialists": specialists,
        "usage": [usage],
        "notes": notes,
    }


def gather_node(state: EvaluationState, runtime: GraphRuntime) -> dict:
    if runtime.harness is None:
        return {
            "sandbox_available": False,
            "recon": {},
            "notes": [
                "No sandbox was available, so this criterion was assessed by "
                "reading the submission rather than by running it."
            ],
        }

    backend = runtime.harness.backend
    lead = getattr(runtime.harness, "lead", None)
    if lead and "ls" not in lead.tool_names():
        return {
            "sandbox_available": True,
            "recon": {"provider": backend.provider, "entries": []},
            "notes": ["The lead reviewer has no directory listing grant."],
        }
    before = len(backend.transcript)
    listing = backend.ls("/")
    entries = [str(entry.get("path", "")).strip("/") for entry in listing.entries or []]
    names = {entry.rsplit("/", 1)[-1] for entry in entries}

    recon = {
        "provider": backend.provider,
        "isolated": bool(getattr(backend.session._backend, "is_isolated", False)),
        "entries": sorted(entries)[:200],
        "entry_count": len(entries),
        "test_markers": sorted(names & set(TEST_MARKERS)),
        "doc_markers": sorted(names & set(DOC_MARKERS)),
        "error": listing.error,
    }

    notes: list[str] = []
    if listing.error:
        notes.append(f"The sandbox workspace could not be listed: {listing.error}")
    if not recon["isolated"]:
        notes.append(
            f"Executed via the '{backend.provider}' sandbox provider, which does "
            "not isolate untrusted code."
        )

    logger.info(
        "agents.graph.gathered",
        criterion=state.get("criterion_key"),
        entries=recon["entry_count"],
        test_markers=recon["test_markers"],
    )
    return {
        "sandbox_available": listing.error is None,
        "recon": recon,
        "transcript": backend.transcript[before:],
        "notes": notes,
    }


def investigate_node(state: EvaluationState, runtime: GraphRuntime) -> dict:
    if runtime.harness is None:  # pragma: no cover
        return {"notes": ["Investigation was skipped: no sandbox."]}

    by_name = {s.name: s for s in _available_specialists(runtime)}
    runtime.harness.set_specialists(
        [by_name[name] for name in state.get("specialists") or [] if name in by_name]
    )

    result = runtime.harness.investigate(
        _investigation_brief(state),
        thread_id=f"{runtime.thread_id}:{state.get('reflections', 0)}",
    )

    findings = [
        {"source": report["specialist"], "report": report["report"]}
        for report in result.findings
    ]
    findings.append({"source": "orchestrator", "report": result.summary})

    return {
        "findings": findings,
        "transcript": result.transcript,
        "usage": [result.usage],
        "notes": result.notes,
    }


def critique_node(state: EvaluationState, runtime: GraphRuntime) -> dict:
    system = (
        "You review an investigation before it is turned into a grade. You are "
        "not the grader and you must not suggest a score. Judge only whether "
        "what was found is enough, and honest, for this criterion.\n\n"
        "Reject when a claim is asserted without the output that would show it, "
        "when a question in the plan went unanswered, or when a failure was "
        "described in language softer than the evidence supports. Accept when "
        "the findings would let a reviewer reach the same conclusion, including "
        "when the honest conclusion is that something could not be checked.\n\n"
        "Reply with a single JSON object and nothing else:\n"
        '{"accepted": true|false, "gaps": ["..."], "reasoning": "..."}\n'
        "gaps: what a further pass should establish. Empty when accepted."
    )
    user = (
        f"{_criterion_block(state)}\n\n"
        f"## THE PLAN\n{_bullets(state.get('plan') or [])}\n\n"
        f"## WHAT WAS FOUND\n{_findings_block(state)}\n\n"
        f"## WHAT WAS RUN\n{_transcript_block(state)}"
    )

    text, usage = _ask(runtime.llm, system, user)
    parsed = extract_json(text, required_key="accepted") or {}
    notes: list[str] = []

    if "accepted" not in parsed:
        parsed = {
            "accepted": False,
            "gaps": ["Critique output could not be parsed; re-verify findings."],
            "reasoning": text[:1000],
        }
        notes.append(
            "The critique step returned no usable judgement; failed closed for re-verification."
        )

    critique = {
        "accepted": bool(parsed.get("accepted")),
        "gaps": [str(gap) for gap in parsed.get("gaps") or []][:6],
        "reasoning": str(parsed.get("reasoning", ""))[:2000],
    }
    logger.info(
        "agents.graph.critiqued",
        criterion=state.get("criterion_key"),
        accepted=critique["accepted"],
        gaps=len(critique["gaps"]),
    )
    return {"critique": critique, "usage": [usage], "notes": notes}


def reflect_node(state: EvaluationState, runtime: GraphRuntime) -> dict:
    gaps = (state.get("critique") or {}).get("gaps") or []
    plan = list(state.get("plan") or [])
    plan.extend(gap for gap in gaps if gap not in plan)
    return {
        "plan": plan,
        "reflections": int(state.get("reflections", 0)) + 1,
        "notes": [f"The critique rejected the first pass; investigating {len(gaps)} gap(s)."],
    }


def verdict_node(state: EvaluationState, runtime: GraphRuntime) -> dict:
    system = (
        "You are grading one rubric criterion for an academic system, from an "
        "investigation someone else carried out.\n\n"
        "Score what was observed, not what the code appears to intend. Do not "
        "contradict the established facts or the tool output. Where something "
        "could not be checked, say so in the reasoning and let it lower your "
        "confidence rather than the score - a student must not be marked down "
        "for our sandbox failing.\n\n"
        "Cite tool calls by their [index] so a reviewer can re-run exactly what "
        "was run.\n\n"
        "Reply with a single JSON object and nothing else, matching this JSON "
        f"Schema exactly:\n{_schema_text()}"
    )
    user = (
        f"{_criterion_block(state)}\n"
        f"{_facts_block(state)}\n\n"
        f"## RECONNAISSANCE\n{_recon_block(state)}\n\n"
        f"## FINDINGS\n{_findings_block(state)}\n\n"
        f"## TOOL CALL RECORD (most recent last)\n{_transcript_block(state)}\n\n"
        f"## CRITIQUE OF THE INVESTIGATION\n"
        f"{(state.get('critique') or {}).get('reasoning') or '(none)'}\n\n"
        f"{_excerpts_block(state)}\n"
        f"## TASK\nScore this criterion out of {state.get('max_score')}."
    )

    payload, usage, notes = _verdict_payload(runtime, system, user)
    if payload is None:
        return {"verdict": {}, "usage": usage, "notes": notes}

    reject_media_echo(payload, runtime.media)
    logger.info(
        "agents.graph.verdict",
        criterion=state.get("criterion_key"),
        score=payload.get("score"),
        reflections=state.get("reflections", 0),
    )
    return {"verdict": payload, "usage": usage, "notes": notes}


def after_gather(state: EvaluationState) -> Literal["investigate", "verdict"]:
    return "investigate" if state.get("sandbox_available") else "verdict"


def after_critique(state: EvaluationState) -> Literal["reflect", "verdict"]:
    critique = state.get("critique") or {}
    reflections = int(state.get("reflections", 0))
    budget = int(state.get("max_reflections", 1))
    if not critique.get("accepted", True) and reflections < budget:
        return "reflect"
    return "verdict"


def build_evaluation_graph(
    runtime: GraphRuntime,
    *,
    checkpointer: object | None = None,
    interrupt_before: list[str] | None = None,
):
    graph: StateGraph = StateGraph(EvaluationState)

    graph.add_node("plan", lambda state: plan_node(state, runtime))
    graph.add_node("gather", lambda state: gather_node(state, runtime))
    graph.add_node("investigate", lambda state: investigate_node(state, runtime))
    graph.add_node("critique", lambda state: critique_node(state, runtime))
    graph.add_node("reflect", lambda state: reflect_node(state, runtime))
    graph.add_node("verdict", lambda state: verdict_node(state, runtime))

    graph.add_edge(START, "plan")
    graph.add_edge("plan", "gather")
    graph.add_conditional_edges(
        "gather", after_gather, {"investigate": "investigate", "verdict": "verdict"}
    )
    graph.add_edge("investigate", "critique")
    graph.add_conditional_edges(
        "critique", after_critique, {"reflect": "reflect", "verdict": "verdict"}
    )
    graph.add_edge("reflect", "investigate")
    graph.add_edge("verdict", END)

    return graph.compile(checkpointer=checkpointer, interrupt_before=interrupt_before)


def graph_structure(compiled: Any) -> dict:
    drawn = compiled.get_graph()
    return {
        "nodes": sorted(node for node in drawn.nodes if not node.startswith("__")),
        "edges": sorted(
            f"{edge.source}->{edge.target}" + (f"[{edge.data}]" if edge.data else "")
            for edge in drawn.edges
        ),
        "mermaid": drawn.draw_mermaid(),
    }


def _ask(llm: BaseChatModel, system: str, user: str | list[dict]) -> tuple[str, dict]:
    response = llm.invoke([("system", system), ("human", user)])
    return _message_text(response), _message_usage(response)


def _verdict_payload(
    runtime: GraphRuntime, system: str, user: str
) -> tuple[dict | None, list[dict], list[str]]:
    notes: list[str] = []
    usage: list[dict] = []
    if runtime.media:
        system = f"{MEDIA_INSTRUCTIONS}\n\n{system}"
    content = media_content(user, runtime.media)

    if runtime.use_structured_output:
        payload, structured_usage, reason = _structured_verdict(runtime.llm, system, content)
        usage.extend(structured_usage)
        if payload is not None:
            return payload, usage, notes
        notes.append(
            f"The model could not enforce the verdict schema ({reason}); "
            "the prompt-instructed path was used instead."
        )

    text, first_usage = _ask(runtime.llm, system, content)
    usage.append(first_usage)
    payload = extract_json(text, required_key="score")
    if isinstance(payload, dict) and "score" in payload:
        return payload, usage, notes

    repair = (
        f"{user}\n\n## REPAIR\nYour previous reply could not be parsed as the "
        "required JSON object. Reply again with the JSON object alone - no "
        "prose, no markdown fence, no trailing commentary."
    )
    text, second_usage = _ask(runtime.llm, system, media_content(repair, runtime.media))
    usage.append(second_usage)
    payload = extract_json(text, required_key="score")
    if isinstance(payload, dict) and "score" in payload:
        notes.append("The verdict needed one repair round before it parsed.")
        return payload, usage, notes

    notes.append("The model produced no parseable verdict after one repair attempt.")
    return None, usage, notes


def _structured_verdict(
    llm: BaseChatModel, system: str, user: str | list[dict]
) -> tuple[dict | None, list[dict], str]:
    schema = (
        {"title": "GradeVerdict", **VERDICT_SCHEMA}
        if isinstance(user, list)
        else VERDICT_SCHEMA
    )
    try:
        try:
            bound = llm.with_structured_output(schema, method="json_schema", include_raw=True)
            result = bound.invoke([("system", system), ("human", user)])
            if isinstance(result, dict) and "parsed" in result:
                payload = result.get("parsed")
                raw = result.get("raw")
                usage = [_message_usage(raw)] if raw is not None else []
            else:
                payload = result
                usage = []
        except TypeError:
            bound = llm.with_structured_output(schema, method="json_schema")
            payload = bound.invoke([("system", system), ("human", user)])
            usage = []
    except Exception as exc:
        if isinstance(user, list):
            return None, [], "native structured response unavailable"
        return None, [], f"{type(exc).__name__}: {exc}"[:300]

    if isinstance(payload, dict) and "score" in payload:
        return payload, usage, ""
    return None, usage, "the structured reply had no score"


def _message_text(message: object) -> str:
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            block.get("text", "")
            for block in content
            if isinstance(block, dict) and block.get("type") == "text"
        )
    return str(content)


def _message_usage(message: object) -> dict:
    usage = getattr(message, "usage_metadata", None) or {}
    return {
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "total_tokens": int(usage.get("total_tokens") or 0),
    }


def _criterion_text(state: EvaluationState) -> str:
    return " ".join(
        str(state.get(key) or "")
        for key in ("criterion_key", "criterion_title", "criterion_description", "guidance")
    )


def _criterion_block(state: EvaluationState) -> str:
    guidance = state.get("guidance")
    anchors = state.get("anchors") or []
    block = (
        f"## CRITERION\n"
        f"Key: {state.get('criterion_key')}\n"
        f"Title: {state.get('criterion_title')}\n"
        f"Maximum score: {state.get('max_score')}\n"
        f"Grading persona: {state.get('mode')}\n\n"
        f"{state.get('criterion_description')}"
    )
    if guidance:
        block += f"\n\n## INSTRUCTOR GUIDANCE\n{guidance}"
    if anchors:
        rendered = "\n".join(
            f"- {anchor.get('score')}/{state.get('max_score')}: {anchor.get('rationale', '')}"
            for anchor in anchors
        )
        block += f"\n\n## SCORING ANCHORS\n{rendered}"
    if state.get("instructions"):
        block += f"\n\n## ASSIGNMENT BRIEF\n{state['instructions']}"
    return block


def _facts_block(state: EvaluationState) -> str:
    facts = state.get("facts") or []
    if not facts:
        return ""
    rendered = "\n".join(f"- [{fact.get('key')}] {fact.get('summary')}" for fact in facts[:30])
    return "\n\n## ESTABLISHED BY AUTOMATED ANALYSIS (treat as true)\n" + rendered


def _excerpts_block(state: EvaluationState) -> str:
    excerpts = state.get("excerpts") or []
    if not excerpts:
        return ""
    rendered = "\n\n".join(
        f"### {excerpt.get('path')}\n```{excerpt.get('language', '')}\n"
        f"{excerpt.get('content', '')}\n```"
        for excerpt in excerpts[:10]
    )
    return f"## SUBMISSION EXCERPTS\n{rendered}\n"


def _recon_block(state: EvaluationState) -> str:
    recon = state.get("recon") or {}
    if not recon:
        return "(the submission was not executed)"
    return (
        f"Sandbox provider: {recon.get('provider')} "
        f"(isolated: {recon.get('isolated')})\n"
        f"Top-level entries ({recon.get('entry_count')}): "
        f"{', '.join(recon.get('entries') or []) or '(none)'}\n"
        f"Test configuration present: {', '.join(recon.get('test_markers') or []) or 'none'}\n"
        f"Documentation present: {', '.join(recon.get('doc_markers') or []) or 'none'}"
    )


def _findings_block(state: EvaluationState) -> str:
    findings = state.get("findings") or []
    if not findings:
        return "(nothing was investigated)"
    return "\n\n".join(
        f"### {finding.get('source')}\n{finding.get('report', '')}" for finding in findings
    )


def _transcript_block(state: EvaluationState) -> str:
    entries = state.get("transcript") or []
    if not entries:
        return "(no tools were used)"
    return "\n\n".join(
        f"[{entry.get('index')}] {entry.get('tool')}({_short_args(entry.get('arguments') or {})})\n"
        f"{str(entry.get('result', ''))[:1500]}"
        for entry in entries[-VERDICT_TRANSCRIPT_ENTRIES:]
    )


def _investigation_brief(state: EvaluationState) -> str:
    reviewers = ", ".join(state.get("specialists") or []) or "no specialists"
    reflections = int(state.get("reflections", 0))
    header = (
        "This is a follow-up pass: the previous investigation was judged "
        "insufficient. Concentrate on the questions added to the plan."
        if reflections
        else "Investigate this criterion in the sandbox."
    )
    return (
        f"{header}\n\n"
        f"{_criterion_block(state)}\n"
        f"{_facts_block(state)}\n\n"
        f"## WHAT IS IN THE SANDBOX\n{_recon_block(state)}\n\n"
        f"## QUESTIONS TO ANSWER\n{_bullets(state.get('plan') or [])}\n\n"
        f"## REVIEWERS TO DELEGATE TO\n{reviewers}"
    )


def _default_questions(state: EvaluationState) -> list[str]:
    title = state.get("criterion_title") or state.get("criterion_key")
    return [
        f"Does the submission satisfy '{title}' when it is actually run?",
        "Do the submission's own tests exist, run, and assert anything meaningful?",
        "What does the submission do on the edge cases the brief implies?",
    ]


def _bullets(items: list[str]) -> str:
    return "\n".join(f"- {item}" for item in items) or "(empty)"


def _short_args(arguments: dict) -> str:
    parts = []
    for key, value in arguments.items():
        text = str(value)
        parts.append(f"{key}={text[:80]}" + ("..." if len(text) > 80 else ""))
    return ", ".join(parts)


def _schema_text() -> str:
    import json

    return json.dumps(VERDICT_SCHEMA, ensure_ascii=False)


__all__ = [
    "GraphRuntime",
    "after_critique",
    "after_gather",
    "build_evaluation_graph",
    "critique_node",
    "gather_node",
    "graph_structure",
    "investigate_node",
    "plan_node",
    "reflect_node",
    "verdict_node",
]
