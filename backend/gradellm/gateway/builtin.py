from __future__ import annotations

from gradellm.gateway.strategies import (
    FirstAvailableStrategy,
    LeastCostStrategy,
    LeastLatencyStrategy,
    RoundRobinStrategy,
    WeightedStrategy,
    strategy_registry,
)
from gradellm.gateway.transports.anthropic import AnthropicTransport
from gradellm.gateway.transports.base import transport_registry
from gradellm.gateway.transports.litellm import LiteLLMTransport
from gradellm.gateway.transports.openrouter import OpenRouterTransport

for _strategy in (
    FirstAvailableStrategy(),
    WeightedStrategy(),
    RoundRobinStrategy(),
    LeastLatencyStrategy(),
    LeastCostStrategy(),
):
    strategy_registry.register(_strategy.name, _strategy, override=True)

for _transport in (AnthropicTransport(), OpenRouterTransport(), LiteLLMTransport()):
    transport_registry.register(_transport.name, _transport, override=True)


__all__ = ["strategy_registry", "transport_registry"]
