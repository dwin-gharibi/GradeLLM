from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable
from uuid import UUID

import structlog

from gradellm.core.enums import AssetKind
from gradellm.core.exceptions import WorkerError
from gradellm.core.hashing import stable_hash
from gradellm.core.registry import Registry
from gradellm.evidence.builder import EvidenceBuilder

logger = structlog.get_logger(__name__)


@dataclass(frozen=True, slots=True)
class AssetView:
    id: str
    path: str
    kind: str
    mime_type: str
    language: str
    size_bytes: int
    content_hash: str
    detected: dict
    metadata: dict
    text: str = ""
    storage_key: str = ""
    tenant_slug: str = ""

    def line(self, number: int) -> str:
        lines = self.text.splitlines()
        return lines[number - 1] if 0 < number <= len(lines) else ""

    @property
    def line_count(self) -> int:
        return len(self.text.splitlines())


@dataclass(frozen=True, slots=True)
class CriterionView:
    key: str
    title: str
    description: str
    weight: float
    judge_prompt: str
    score_anchors: list
    is_critical: bool
    checks: list[dict] = field(default_factory=list)
    applies_to_kinds: list[str] = field(default_factory=list)

    @property
    def fingerprint(self) -> str:
        return stable_hash(
            {
                "key": self.key,
                "title": self.title,
                "description": self.description,
                "judge_prompt": self.judge_prompt,
                "score_anchors": self.score_anchors,
                "is_critical": self.is_critical,
                "checks": self.checks,
                "applies_to_kinds": sorted(self.applies_to_kinds),
            }
        )


@dataclass(slots=True)
class WorkerContext:
    run_id: str
    tenant_slug: str
    assets: Sequence[AssetView]
    criteria: Sequence[CriterionView]
    asset: AssetView | None = None
    criterion: CriterionView | None = None
    config: dict = field(default_factory=dict)
    upstream: dict[str, Any] = field(default_factory=dict)
    instructions: str = ""
    judge_mode: str = "balanced"
    timeout_s: int = 120
    budget_usd: float | None = None
    seed: int = 0
    cache_salt: str = ""
    sandbox: dict = field(default_factory=dict)

    def assets_of_kind(self, *kinds: str) -> list[AssetView]:
        wanted = set(kinds)
        return [a for a in self.assets if a.kind in wanted]

    def option(self, name: str, default: Any = None) -> Any:
        return self.config.get(name, default)


@dataclass(frozen=True, slots=True)
class WorkerResult:
    output: dict = field(default_factory=dict)
    cost_usd: float = 0.0
    tokens_used: int = 0
    cacheable: bool = True
    error: str = ""


@runtime_checkable
class Worker(Protocol):
    name: str
    version: str
    accepts: tuple[str, ...]
    produces: tuple[str, ...]
    depends_on: tuple[str, ...]
    scope: str

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult: ...


POOLS: tuple[str, ...] = ("cpu", "runner", "grader", "agent")

POOL_WEIGHT: dict[str, int] = {"cpu": 0, "grader": 1, "runner": 2, "agent": 3}


class BaseWorker:
    name: str = ""
    version: str = "0.1.0"
    accepts: tuple[str, ...] = ()
    produces: tuple[str, ...] = ()
    depends_on: tuple[str, ...] = ()
    scope: str = "asset"
    pool: str = "cpu"
    estimated_duration_s: int = 5
    costs_money: bool = False
    reuse_step_output: bool = True
    requires_binaries: tuple[str, ...] = ()

    def matches(self, asset: AssetView) -> bool:
        if not self.accepts:
            return True
        return asset.kind in self.accepts

    def cache_fields(self, ctx: WorkerContext) -> dict:
        return {
            "worker": self.name,
            "version": self.version,
            "asset": ctx.asset.content_hash if ctx.asset else None,
            "asset_path": ctx.asset.path if ctx.asset else None,
            "assets": sorted((view.path, view.kind, view.content_hash) for view in ctx.assets)
            if ctx.asset is None
            else None,
            "criterion": ctx.criterion.key if ctx.criterion else None,
            "criterion_fingerprint": ctx.criterion.fingerprint if ctx.criterion else None,
            "instructions_hash": stable_hash(ctx.instructions),
            "seed": ctx.seed,
            "config": ctx.config,
            **({"sandbox_policy": ctx.sandbox} if self.pool in {"runner", "agent"} else {}),
            "upstream": ctx.upstream,
            **(
                {"instructions": ctx.instructions, "seed": ctx.seed} if self.costs_money else {}
            ),
            **({"cache_salt": ctx.cache_salt} if ctx.cache_salt else {}),
        }

    def cache_key(self, ctx: WorkerContext) -> str:
        return stable_hash(self.cache_fields(ctx))

    def builder(self, ctx: WorkerContext) -> EvidenceBuilder:
        return EvidenceBuilder(
            producer=self.name,
            producer_version=self.version,
            asset_path=ctx.asset.path if ctx.asset else None,
            criterion_key=ctx.criterion.key if ctx.criterion else None,
        )

    def run(
        self, ctx: WorkerContext, evidence: EvidenceBuilder
    ) -> WorkerResult:  # pragma: no cover
        raise NotImplementedError

    def __repr__(self) -> str:  # pragma: no cover
        return f"<{type(self).__name__} {self.name}@{self.version}>"


worker_registry: Registry[BaseWorker] = Registry("worker")


def register_worker(worker_cls: type[BaseWorker]) -> type[BaseWorker]:
    instance = worker_cls()
    if not instance.name:
        raise ValueError(f"{worker_cls.__name__} must define a name")
    if instance.pool not in POOLS:
        raise ValueError(
            f"{worker_cls.__name__} declares pool {instance.pool!r}; "
            f"the pools are {', '.join(POOLS)}"
        )
    worker_registry.register(
        instance.name,
        instance,
        version=instance.version,
        accepts=instance.accepts,
        scope=instance.scope,
        pool=instance.pool,
    )
    return worker_cls


def workers_for_kind(kind: str) -> list[BaseWorker]:
    return [w for w in worker_registry.all() if not w.accepts or kind in w.accepts]


def asset_bytes(asset: AssetView | None) -> bytes:
    if asset is None:
        return b""

    persisted = bool(asset.tenant_slug or asset.storage_key.startswith("assets/"))
    if not persisted:
        try:
            UUID(str(asset.id))
            persisted = True
        except ValueError:
            pass
    if persisted:
        from gradellm.submissions.storage import read_asset_bytes

        try:
            return read_asset_bytes(asset)
        except Exception:
            logger.warning("asset.unreadable", asset_id=asset.id)
            raise WorkerError(
                "asset",
                "The submitted file could not be read or verified. Check submission storage.",
            ) from None

    encoded = (asset.metadata or {}).get("content_b64")
    if encoded is not None:
        import base64
        import binascii

        try:
            return base64.b64decode(encoded, validate=True)
        except (binascii.Error, TypeError, ValueError):
            raise WorkerError("asset", "The inline file could not be read.") from None

    if asset.text:
        return asset.text.encode("utf-8")

    if asset.storage_key or asset.size_bytes:
        raise WorkerError("asset", "The original file could not be read.")

    return b""


__all__ = [
    "POOLS",
    "POOL_WEIGHT",
    "AssetKind",
    "AssetView",
    "BaseWorker",
    "CriterionView",
    "Worker",
    "WorkerContext",
    "WorkerResult",
    "asset_bytes",
    "register_worker",
    "worker_registry",
    "workers_for_kind",
]
