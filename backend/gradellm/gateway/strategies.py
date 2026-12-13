from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from gradellm.core.registry import Registry
from gradellm.gateway.config import Deployment
from gradellm.gateway.state import DeploymentState, HealthStore


@dataclass(frozen=True, slots=True)
class RoutingContext:
    group: str
    states: dict[str, DeploymentState]
    rng: object
    store: HealthStore

    def state(self, deployment: Deployment) -> DeploymentState:
        return self.states.get(deployment.label) or DeploymentState()


@runtime_checkable
class RoutingStrategy(Protocol):
    name: str

    def order(
        self, deployments: list[Deployment], context: RoutingContext
    ) -> list[Deployment]: ...


class FirstAvailableStrategy:
    name = "first-available"

    def order(self, deployments: list[Deployment], context: RoutingContext) -> list[Deployment]:
        return list(deployments)


class WeightedStrategy:
    name = "weighted"

    def order(self, deployments: list[Deployment], context: RoutingContext) -> list[Deployment]:
        def key(deployment: Deployment) -> float:
            weight = max(0.0, deployment.weight)
            if weight <= 0:
                return -1.0
            return context.rng.random() ** (1.0 / weight)

        return sorted(deployments, key=key, reverse=True)


class RoundRobinStrategy:
    name = "round-robin"

    def order(self, deployments: list[Deployment], context: RoutingContext) -> list[Deployment]:
        offset = context.store.next_index(context.group, len(deployments))
        return deployments[offset:] + deployments[:offset]


class LeastLatencyStrategy:
    name = "least-latency"

    def order(self, deployments: list[Deployment], context: RoutingContext) -> list[Deployment]:
        return sorted(deployments, key=lambda d: context.state(d).p95_latency_s() or 0.0)


class LeastCostStrategy:
    name = "least-cost"

    def order(self, deployments: list[Deployment], context: RoutingContext) -> list[Deployment]:
        return sorted(deployments, key=lambda d: d.cost_key())


strategy_registry: Registry[RoutingStrategy] = Registry("routing strategy")


__all__ = [
    "FirstAvailableStrategy",
    "LeastCostStrategy",
    "LeastLatencyStrategy",
    "RoundRobinStrategy",
    "RoutingContext",
    "RoutingStrategy",
    "WeightedStrategy",
    "strategy_registry",
]
