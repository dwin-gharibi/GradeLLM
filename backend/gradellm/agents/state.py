from __future__ import annotations

import operator
from typing import Annotated, Any, TypedDict


class EvaluationState(TypedDict, total=False):
    criterion_key: str
    criterion_title: str
    criterion_description: str
    guidance: str
    max_score: float
    instructions: str
    mode: str
    anchors: list[dict]
    facts: list[dict]
    excerpts: list[dict]
    seed: int
    max_reflections: int

    plan: list[str]
    specialists: list[str]
    recon: dict
    sandbox_available: bool
    findings: Annotated[list[dict], operator.add]
    transcript: Annotated[list[dict], operator.add]
    notes: Annotated[list[str], operator.add]
    usage: Annotated[list[dict], operator.add]
    critique: dict
    reflections: int
    verdict: dict


def initial_state(
    request: Any,
    *,
    max_reflections: int = 1,
    sandbox_available: bool = False,
) -> EvaluationState:
    return EvaluationState(
        criterion_key=request.criterion_key,
        criterion_title=request.criterion_title,
        criterion_description=request.criterion_description,
        guidance=request.guidance,
        max_score=float(request.max_score),
        instructions=request.instructions,
        mode=request.mode,
        anchors=list(request.anchors or []),
        facts=list(request.facts or []),
        excerpts=list(getattr(request, "excerpts", []) or []),
        seed=int(request.seed or 0),
        max_reflections=max_reflections,
        plan=[],
        specialists=[],
        recon={},
        sandbox_available=sandbox_available,
        findings=[],
        transcript=[],
        notes=[],
        usage=[],
        critique={},
        reflections=0,
        verdict={},
    )


def total_tokens(state: EvaluationState) -> int:
    return sum(int(entry.get("total_tokens") or 0) for entry in state.get("usage") or [])


def token_split(state: EvaluationState) -> dict[str, int]:
    split = {"input_tokens": 0, "output_tokens": 0}
    for entry in state.get("usage") or []:
        for key in split:
            split[key] += int(entry.get(key) or 0)
    return split


def commands_run(state: EvaluationState) -> int:
    return sum(
        1 for entry in state.get("transcript") or [] if entry.get("tool") == "run_command"
    )


__all__ = [
    "EvaluationState",
    "commands_run",
    "initial_state",
    "token_split",
    "total_tokens",
]
