from __future__ import annotations

from typing import Any

__all__ = [
    "AgentHarness",
    "EvaluationState",
    "GraphRuntime",
    "LangGraphAgentWorker",
    "LangGraphJudge",
    "SandboxSessionBackend",
    "build_evaluation_graph",
    "register_all",
]

_LAZY: dict[str, str] = {
    "AgentHarness": "gradellm.agents.harness",
    "EvaluationState": "gradellm.agents.state",
    "GraphRuntime": "gradellm.agents.graph",
    "LangGraphAgentWorker": "gradellm.agents.worker",
    "LangGraphJudge": "gradellm.agents.judge",
    "SandboxSessionBackend": "gradellm.agents.backend",
    "build_evaluation_graph": "gradellm.agents.graph",
}


def __getattr__(name: str) -> Any:
    module_path = _LAZY.get(name)
    if module_path is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib

    return getattr(importlib.import_module(module_path), name)


def register_all() -> dict[str, tuple[str, ...]]:
    import importlib

    builtin = importlib.import_module("gradellm.agents.builtin")
    return {
        "judges": builtin.REGISTERED_JUDGES,
        "workers": builtin.REGISTERED_WORKERS,
    }
