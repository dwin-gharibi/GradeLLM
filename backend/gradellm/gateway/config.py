from __future__ import annotations

import os
from dataclasses import dataclass, field, fields, replace
from typing import Any

from django.conf import settings

from gradellm.core.exceptions import ConfigurationError

DEPLOYMENT_KEYS = frozenset(
    {
        "name",
        "provider",
        "model",
        "api_key_env",
        "weight",
        "rpm",
        "tpm",
        "price_per_mtok_in",
        "price_per_mtok_out",
        "context_window",
    }
)

GROUP_KEYS = frozenset({"strategy", "deployments", "policy"})

DEFAULT_STRATEGY = "first-available"


@dataclass(frozen=True, slots=True)
class Deployment:
    name: str
    provider: str
    model: str
    api_key_env: str = ""
    weight: float = 1.0
    rpm: int | None = None
    tpm: int | None = None
    price_per_mtok_in: float = 0.0
    price_per_mtok_out: float = 0.0
    context_window: int = 0
    group: str = ""
    api_key: str = ""

    @property
    def label(self) -> str:
        return f"{self.group}/{self.name}" if self.group else self.name

    def credential(self) -> str:
        return self.api_key or os.environ.get(self.api_key_env, "")

    def has_credential(self) -> bool:
        return bool(self.credential())

    def cost_key(self) -> tuple[float, float]:
        return (self.price_per_mtok_in, self.price_per_mtok_out)


@dataclass(frozen=True, slots=True)
class RoutePolicy:
    max_deployments: int = 3
    attempts_per_deployment: int = 2
    base_delay_s: float = 0.5
    max_delay_s: float = 8.0
    budget_s: float = 90.0
    retry_after_ceiling_s: float = 30.0
    cooldown_failures: int = 3
    cooldown_window_s: float = 120.0
    cooldown_s: float = 60.0
    max_cooldown_s: float = 900.0
    auth_quarantine_s: float = 3600.0
    sample_window: int = 32

    @classmethod
    def from_mapping(
        cls, mapping: dict | None, *, base: RoutePolicy | None = None
    ) -> RoutePolicy:
        policy = base or cls()
        if not mapping:
            return policy
        current = {entry.name: getattr(policy, entry.name) for entry in fields(cls)}
        unknown = set(mapping) - set(current)
        if unknown:
            raise ConfigurationError(
                f"unknown gateway policy key(s): {', '.join(sorted(unknown))}"
            )
        for key, value in mapping.items():
            current[key] = type(current[key])(value)
        return cls(**current)

    def backoff(self, attempt: int, rng) -> float:
        window = min(self.max_delay_s, self.base_delay_s * (2 ** max(0, attempt - 1)))
        return rng.uniform(0.0, window)


@dataclass(frozen=True, slots=True)
class ModelGroup:
    name: str
    strategy: str
    deployments: tuple[Deployment, ...]
    policy: RoutePolicy = field(default_factory=RoutePolicy)

    def deployment(self, name: str) -> Deployment | None:
        for deployment in self.deployments:
            if deployment.name == name:
                return deployment
        return None


@dataclass(frozen=True, slots=True)
class Route:
    group: ModelGroup
    pinned: Deployment | None = None


@dataclass(frozen=True, slots=True)
class GatewayConfig:
    groups: dict[str, ModelGroup] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)
    policy: RoutePolicy = field(default_factory=RoutePolicy)

    def resolve(self, target: str) -> Route:
        group = self.groups.get(target)
        if group is not None:
            return Route(group=group)

        pointer = self.aliases.get(target)
        if pointer is None:
            raise ConfigurationError(
                f"unknown model group or alias: {target!r}. "
                f"Groups: {sorted(self.groups)}; aliases: {sorted(self.aliases)}"
            )

        group_name, _, deployment_name = pointer.partition("/")
        group = self.groups.get(group_name)
        if group is None:
            raise ConfigurationError(f"alias {target!r} points at unknown group {group_name!r}")
        if not deployment_name:
            return Route(group=group)

        pinned = group.deployment(deployment_name)
        if pinned is None:
            raise ConfigurationError(
                f"alias {target!r} points at {pointer!r}, but group {group_name!r} "
                f"has no deployment {deployment_name!r}"
            )
        return Route(group=group, pinned=pinned)


def build_deployment(raw: dict, *, group: str) -> Deployment:
    unknown = set(raw) - DEPLOYMENT_KEYS
    if unknown:
        raise ConfigurationError(
            f"model group {group!r}: unknown deployment key(s) " f"{', '.join(sorted(unknown))}"
        )
    for required in ("name", "provider", "model"):
        if not raw.get(required):
            raise ConfigurationError(
                f"model group {group!r}: a deployment is missing {required!r}"
            )
    return Deployment(
        name=str(raw["name"]),
        provider=str(raw["provider"]),
        model=str(raw["model"]),
        api_key_env=str(raw.get("api_key_env", "")),
        weight=float(raw.get("weight", 1.0)),
        rpm=int(raw["rpm"]) if raw.get("rpm") else None,
        tpm=int(raw["tpm"]) if raw.get("tpm") else None,
        price_per_mtok_in=float(raw.get("price_per_mtok_in", 0.0)),
        price_per_mtok_out=float(raw.get("price_per_mtok_out", 0.0)),
        context_window=int(raw.get("context_window", 0)),
        group=group,
    )


def build_group(name: str, raw: dict, *, policy: RoutePolicy) -> ModelGroup:
    unknown = set(raw) - GROUP_KEYS
    if unknown:
        raise ConfigurationError(
            f"model group {name!r}: unknown key(s) {', '.join(sorted(unknown))}"
        )
    deployments = tuple(
        build_deployment(entry, group=name) for entry in raw.get("deployments") or ()
    )
    if not deployments:
        raise ConfigurationError(f"model group {name!r} has no deployments")

    names = [deployment.name for deployment in deployments]
    if len(set(names)) != len(names):
        raise ConfigurationError(f"model group {name!r} has duplicate deployment names")

    return ModelGroup(
        name=name,
        strategy=str(raw.get("strategy") or DEFAULT_STRATEGY),
        deployments=deployments,
        policy=RoutePolicy.from_mapping(raw.get("policy"), base=policy),
    )


def build_config(
    groups: dict[str, Any] | None,
    aliases: dict[str, str] | None,
    policy_mapping: dict | None,
) -> GatewayConfig:
    policy = RoutePolicy.from_mapping(policy_mapping)
    return GatewayConfig(
        groups={
            name: build_group(name, raw, policy=policy)
            for name, raw in (groups or {}).items()
            if isinstance(raw, dict)
        },
        aliases=dict(aliases or {}),
        policy=policy,
    )


def load_config(tenant=None) -> GatewayConfig:
    defaults = getattr(settings, "GRADELLM", {}) or {}
    groups = dict(defaults.get("MODEL_GROUPS") or {})
    aliases = dict(defaults.get("MODEL_ALIASES") or {})
    policy_mapping = dict(defaults.get("GATEWAY") or {})

    overrides = (getattr(tenant, "settings", None) or {}) if tenant is not None else {}
    groups.update(overrides.get("model_groups") or {})
    aliases.update(overrides.get("model_aliases") or {})
    policy_mapping.update(overrides.get("gateway") or {})

    return build_config(groups, aliases, policy_mapping)


def ad_hoc_group(deployment: Deployment, *, policy: RoutePolicy) -> ModelGroup:
    group = deployment.group or deployment.name
    return ModelGroup(
        name=group,
        strategy=DEFAULT_STRATEGY,
        deployments=(replace(deployment, group=group),),
        policy=policy,
    )


def tenant_from_slug(slug: str):
    if not slug:
        return None
    from gradellm.tenancy.models import Tenant

    return Tenant.objects.filter(slug=slug).only("id", "slug", "settings").first()


__all__ = [
    "Deployment",
    "GatewayConfig",
    "ModelGroup",
    "Route",
    "RoutePolicy",
    "ad_hoc_group",
    "build_config",
    "load_config",
    "tenant_from_slug",
]
