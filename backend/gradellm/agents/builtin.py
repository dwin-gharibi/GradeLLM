from __future__ import annotations

from gradellm.agents.judge import (
    LangGraphAnthropicJudge,
    LangGraphFreeJudge,
    LangGraphJudge,
)
from gradellm.agents.worker import LangGraphAgentWorker
from gradellm.judges.base import register_judge
from gradellm.workers.base import register_worker

register_judge(LangGraphJudge)
register_judge(LangGraphFreeJudge)
register_judge(LangGraphAnthropicJudge)

register_worker(LangGraphAgentWorker)

REGISTERED_JUDGES = ("langgraph-agentic", "langgraph-free", "langgraph-claude")
REGISTERED_WORKERS = ("agent.langgraph",)

__all__ = [
    "REGISTERED_JUDGES",
    "REGISTERED_WORKERS",
    "LangGraphAgentWorker",
    "LangGraphAnthropicJudge",
    "LangGraphFreeJudge",
    "LangGraphJudge",
]
