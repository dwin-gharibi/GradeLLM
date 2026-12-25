from __future__ import annotations

from gradellm.judges.base import register_judge
from gradellm.judges.providers.agentic import AgenticFastJudge, AgenticJudge
from gradellm.judges.providers.anthropic_judge import (
    AnthropicDeepJudge,
    AnthropicFastJudge,
    AnthropicJudge,
)
from gradellm.judges.providers.heuristic import HeuristicJudge
from gradellm.judges.providers.litellm import LiteLLMJudge, LiteLLMTextJudge
from gradellm.judges.providers.openrouter import (
    DeepSeekFlashJudge,
    FlintFreeJudge,
    GeminiJudge,
    GemmaFreeJudge,
    GlmFreeJudge,
    GptOssJudge,
    LingFreeJudge,
    LiquidFreeJudge,
    LlamaCheapJudge,
    MistralNemoJudge,
    NemotronFreeJudge,
    NemotronSuperFreeJudge,
    OpenRouterJudge,
    QwenFlashJudge,
    QwenJudge,
)

register_judge(AnthropicJudge)
register_judge(AnthropicFastJudge)
register_judge(AnthropicDeepJudge)

register_judge(OpenRouterJudge)
register_judge(LiquidFreeJudge)
register_judge(LingFreeJudge)
register_judge(NemotronFreeJudge)
register_judge(NemotronSuperFreeJudge)
register_judge(GemmaFreeJudge)
register_judge(FlintFreeJudge)
register_judge(GlmFreeJudge)
register_judge(QwenJudge)
register_judge(GeminiJudge)

register_judge(MistralNemoJudge)
register_judge(LlamaCheapJudge)
register_judge(QwenFlashJudge)
register_judge(GptOssJudge)
register_judge(DeepSeekFlashJudge)

register_judge(AgenticJudge)
register_judge(AgenticFastJudge)

register_judge(LiteLLMJudge)
register_judge(LiteLLMTextJudge)
register_judge(HeuristicJudge)

__all__ = [
    "AgenticFastJudge",
    "AgenticJudge",
    "AnthropicDeepJudge",
    "AnthropicFastJudge",
    "AnthropicJudge",
    "GeminiJudge",
    "HeuristicJudge",
    "LingFreeJudge",
    "LiquidFreeJudge",
    "NemotronFreeJudge",
    "OpenRouterJudge",
    "QwenJudge",
]
