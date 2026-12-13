from __future__ import annotations

import random
import time
from datetime import UTC, datetime

import structlog

from gradellm.core.exceptions import ConfigurationError
from gradellm.core.registry import RegistryError
from gradellm.gateway.completion import Attempt, CompletionRequest, CompletionResult
from gradellm.gateway.config import (
    Deployment,
    GatewayConfig,
    ModelGroup,
    RoutePolicy,
    ad_hoc_group,
    load_config,
    tenant_from_slug,
)
from gradellm.gateway.errors import (
    RETRY_SAME_DEPLOYMENT,
    ContentFiltered,
    DeploymentFailure,
    FailureClass,
    GatewayExhausted,
    NoDeploymentAvailable,
)
from gradellm.gateway.state import HealthStore
from gradellm.gateway.strategies import RoutingContext, strategy_registry
from gradellm.gateway.transports.base import BaseTransport, transport_registry
from gradellm.observability import metrics

logger = structlog.get_logger(__name__)

PROBE_CLAIM_TTL_S = 60.0


class Gateway:
    def __init__(
        self,
        *,
        config: GatewayConfig | None = None,
        store: HealthStore | None = None,
        clock=time.time,
        sleep=None,
        rng=None,
    ) -> None:
        self._pinned_config = config
        self._clock = clock
        self._sleep = sleep
        self._rng = rng if rng is not None else random.Random()
        self.store = store if store is not None else HealthStore(clock=clock)

    def config(self, *, tenant=None, tenant_slug: str = "") -> GatewayConfig:
        if self._pinned_config is not None:
            return self._pinned_config
        if tenant is None and tenant_slug:
            tenant = tenant_from_slug(tenant_slug)
        return load_config(tenant)

    def transport(self, deployment: Deployment) -> BaseTransport:
        try:
            return transport_registry.get(deployment.provider)
        except RegistryError as exc:
            raise ConfigurationError(
                f"deployment {deployment.label!r} names unknown provider "
                f"{deployment.provider!r}"
            ) from exc

    def strategy(self, group: ModelGroup):
        try:
            return strategy_registry.get(group.strategy)
        except RegistryError as exc:
            raise ConfigurationError(
                f"model group {group.name!r} names unknown routing strategy "
                f"{group.strategy!r}"
            ) from exc

    def complete(
        self,
        request: CompletionRequest,
        *,
        target: str = "",
        deployment: Deployment | None = None,
        tenant=None,
        tenant_slug: str = "",
    ) -> CompletionResult:
        config = self.config(tenant=tenant, tenant_slug=tenant_slug)
        pinned: Deployment | None = None
        if deployment is not None:
            group = ad_hoc_group(deployment, policy=config.policy)
        else:
            route = config.resolve(target)
            group, pinned = route.group, route.pinned

        policy = group.policy
        candidates, probing = self._candidates(group, policy)
        ordered = self._order(group, candidates, pinned=pinned)

        deadline = self._clock() + policy.budget_s
        attempts: list[Attempt] = []
        queue = list(ordered)
        tried = 0
        last: DeploymentFailure | None = None

        while queue and tried < policy.max_deployments:
            if self._clock() >= deadline:
                break
            current = queue.pop(0)
            if current.label in probing and not self._claim_probe(current, probing):
                continue
            tried += 1

            result, failure = self._attempt(current, request, policy, deadline, attempts)
            if result is not None:
                result.group = group.name
                result.deployment = current.name
                result.attempts = tuple(attempts)
                if len(attempts) > 1:
                    logger.info(
                        "gateway.served_after_fallback",
                        group=group.name,
                        deployment=current.label,
                        attempts=len(attempts),
                    )
                return result

            last = failure
            if failure.failure == FailureClass.CONTENT_FILTER:
                raise ContentFiltered(
                    f"{current.label} declined the request: {failure.message}",
                    deployment=current.name,
                    group=group.name,
                )
            if failure.failure == FailureClass.CONTEXT_LENGTH:
                queue = [d for d in queue if d.context_window > current.context_window]
                if not queue:
                    break
            if queue and tried < policy.max_deployments:
                metrics.gateway_fallbacks.labels(group=group.name).inc()

        raise self._exhausted(group, attempts, last, deadline)

    def _candidates(
        self, group: ModelGroup, policy: RoutePolicy
    ) -> tuple[list[Deployment], dict[str, float]]:
        credentialled = [
            deployment
            for deployment in group.deployments
            if self.transport(deployment).has_credential(deployment)
        ]
        if not credentialled:
            checked = ", ".join(
                sorted({d.api_key_env for d in group.deployments if d.api_key_env})
            )
            raise NoDeploymentAvailable(
                f"no deployment in model group {group.name!r} has a credential"
                + (f" (checked {checked})" if checked else "")
            )

        now = self._clock()
        available: list[Deployment] = []
        probing: dict[str, float] = {}
        blocked: list[str] = []
        for deployment in credentialled:
            state = self.store.snapshot(deployment.label)
            if state.quarantined(now):
                blocked.append(f"{deployment.label} ({state.quarantine_reason})")
                continue
            if state.in_cooldown(now):
                blocked.append(f"{deployment.label} (cooldown)")
                continue
            if state.cooldown_s:
                probing[deployment.label] = state.cooldown_s
            available.append(deployment)

        if not available:
            raise GatewayExhausted(
                f"every deployment in model group {group.name!r} is out of rotation: "
                + ", ".join(blocked),
                failure=FailureClass.TRANSPORT,
                group=group.name,
            )
        return available, probing

    def _claim_probe(self, deployment: Deployment, probing: dict[str, float]) -> bool:
        ttl = min(PROBE_CLAIM_TTL_S, max(1.0, probing.get(deployment.label, 0.0)))
        return self.store.claim_probe(deployment.label, ttl_s=ttl)

    def _order(
        self, group: ModelGroup, candidates: list[Deployment], *, pinned: Deployment | None
    ) -> list[Deployment]:
        context = RoutingContext(
            group=group.name,
            states={d.label: self.store.snapshot(d.label) for d in candidates},
            rng=self._rng,
            store=self.store,
        )
        ordered = list(self.strategy(group).order(list(candidates), context))
        if pinned is not None and pinned in ordered:
            ordered.remove(pinned)
            ordered.insert(0, pinned)
        return ordered

    def _attempt(
        self,
        deployment: Deployment,
        request: CompletionRequest,
        policy: RoutePolicy,
        deadline: float,
        attempts: list[Attempt],
    ) -> tuple[CompletionResult | None, DeploymentFailure | None]:
        transport = self.transport(deployment)
        failure: DeploymentFailure | None = None

        for attempt in range(1, max(1, policy.attempts_per_deployment) + 1):
            if self._clock() >= deadline:
                return None, failure or _budget_failure(policy)

            started = self._clock()
            try:
                result = transport.complete(deployment, request)
            except DeploymentFailure as exc:
                failure = exc
                latency = max(0.0, self._clock() - started)
                attempts.append(
                    Attempt(
                        group=deployment.group,
                        deployment=deployment.name,
                        model=deployment.model,
                        outcome=exc.failure,
                        latency_s=latency,
                        failure=exc.failure,
                        detail=exc.message,
                    )
                )
                metrics.gateway_attempts.labels(
                    group=deployment.group, deployment=deployment.name, outcome=exc.failure
                ).inc()
                self._record_failure(deployment, exc, latency=latency, policy=policy)

                if exc.failure == FailureClass.CONTENT_FILTER:
                    return None, exc
                if exc.failure not in RETRY_SAME_DEPLOYMENT or attempt >= max(
                    1, policy.attempts_per_deployment
                ):
                    return None, exc

                delay = self._delay(exc, attempt, policy)
                if self._clock() + delay >= deadline:
                    return None, exc
                metrics.gateway_retries.labels(
                    deployment=deployment.name, reason=exc.failure
                ).inc()
                logger.info(
                    "gateway.retrying",
                    deployment=deployment.label,
                    failure=exc.failure,
                    attempt=attempt,
                    delay=round(delay, 3),
                )
                if delay > 0:
                    self._pause(delay)
            else:
                latency = max(0.0, self._clock() - started)
                attempts.append(
                    Attempt(
                        group=deployment.group,
                        deployment=deployment.name,
                        model=result.model or deployment.model,
                        outcome="success",
                        latency_s=latency,
                    )
                )
                metrics.gateway_attempts.labels(
                    group=deployment.group, deployment=deployment.name, outcome="success"
                ).inc()
                metrics.gateway_latency.labels(deployment=deployment.name).observe(latency)
                self.store.record_success(deployment.label, latency, policy=policy)
                return result, None

        return None, failure

    def _pause(self, seconds: float) -> None:
        (self._sleep or time.sleep)(seconds)

    def _record_failure(
        self,
        deployment: Deployment,
        exc: DeploymentFailure,
        *,
        latency: float,
        policy: RoutePolicy,
    ) -> None:
        if exc.failure == FailureClass.AUTH:
            self.store.quarantine(
                deployment.label,
                reason=FailureClass.AUTH,
                seconds=policy.auth_quarantine_s,
                detail=exc.message,
            )
            metrics.gateway_cooldowns.labels(deployment=deployment.name).inc()
            return

        cooldown = self.store.record_failure(
            deployment.label,
            failure=exc.failure,
            detail=exc.message,
            latency_s=latency,
            policy=policy,
        )
        if cooldown:
            metrics.gateway_cooldowns.labels(deployment=deployment.name).inc()

    def _delay(self, exc: DeploymentFailure, attempt: int, policy: RoutePolicy) -> float:
        if exc.retry_after is not None:
            return min(float(exc.retry_after), policy.retry_after_ceiling_s)
        return policy.backoff(attempt, self._rng)

    def _exhausted(
        self,
        group: ModelGroup,
        attempts: list[Attempt],
        last: DeploymentFailure | None,
        deadline: float,
    ) -> GatewayExhausted:
        summary = ", ".join(
            f"{attempt.deployment}: {attempt.failure or attempt.outcome}"
            for attempt in attempts
        )
        out_of_time = self._clock() >= deadline
        detail = last.message if last is not None else "no deployment was attempted"
        reason = "the retry budget ran out" if out_of_time else "every deployment failed"
        return GatewayExhausted(
            f"model group {group.name!r}: {reason} after {len(attempts)} attempt(s)"
            + (f" [{summary}]" if summary else "")
            + f"; last error: {detail}",
            failure=last.failure if last is not None else FailureClass.TRANSPORT,
            attempts=tuple(attempts),
            retry_after=last.retry_after if last is not None else None,
            group=group.name,
        )

    def health(self, *, tenant=None, tenant_slug: str = "") -> dict:
        config = self.config(tenant=tenant, tenant_slug=tenant_slug)
        now = self._clock()

        rows: list[dict] = []
        seen: set[str] = set()
        for group in config.groups.values():
            for deployment in group.deployments:
                seen.add(deployment.label)
                rows.append(self._health_row(deployment, group.strategy, now))

        for deployment in _judge_pinned_deployments(config):
            if deployment.label in seen:
                continue
            seen.add(deployment.label)
            rows.append(self._health_row(deployment, "pinned", now))

        return {
            "generated_at": datetime.fromtimestamp(now, tz=UTC).isoformat(),
            "deployments": rows,
            "aliases": self._alias_rows(config),
        }

    def _health_row(self, deployment: Deployment, strategy: str, now: float) -> dict:
        state = self.store.snapshot(deployment.label)
        credential = False
        credential_error = ""
        try:
            credential = self.transport(deployment).has_credential(deployment)
        except ConfigurationError as exc:
            credential_error = str(exc)

        in_cooldown = state.in_cooldown(now)
        quarantined = state.quarantined(now)
        last_error = dict(state.last_error)
        if last_error.get("at"):
            last_error["at"] = datetime.fromtimestamp(
                float(last_error["at"]), tz=UTC
            ).isoformat()

        return {
            "group": deployment.group,
            "deployment": deployment.name,
            "provider": deployment.provider,
            "model": deployment.model,
            "strategy": strategy,
            "credential_env": deployment.api_key_env,
            "credential_present": credential,
            "healthy": credential and not in_cooldown and not quarantined,
            "in_cooldown": in_cooldown,
            "cooldown_remaining_s": round(max(0.0, state.cooldown_until - now), 1),
            "quarantined": quarantined,
            "quarantine_reason": state.quarantine_reason if quarantined else "",
            "success_rate": state.success_rate(),
            "p95_latency_s": state.p95_latency_s(),
            "samples": len(state.outcomes),
            "last_error": last_error or None,
            "weight": deployment.weight,
            "rpm": deployment.rpm,
            "tpm": deployment.tpm,
            "context_window": deployment.context_window,
            "configuration_error": credential_error,
        }

    def _alias_rows(self, config: GatewayConfig) -> list[dict]:
        rows = []
        for alias in sorted(config.aliases):
            row = {"alias": alias, "points_at": config.aliases[alias], "model": "", "error": ""}
            try:
                route = config.resolve(alias)
            except ConfigurationError as exc:
                row["error"] = str(exc)
            else:
                target = route.pinned or route.group.deployments[0]
                row["model"] = target.model
            rows.append(row)
        return rows


def _judge_pinned_deployments(config: GatewayConfig) -> list[Deployment]:
    from gradellm.judges.base import judge_registry

    found: list[Deployment] = []
    for judge in judge_registry.all():
        describe = getattr(judge, "gateway_deployment", None)
        if not callable(describe):
            continue
        target = getattr(judge, "model_target", "") or ""
        if target and (target in config.groups or target in config.aliases):
            continue
        try:
            deployment = describe()
        except Exception:
            logger.warning("gateway.judge_deployment_failed", judge=getattr(judge, "name", "?"))
            continue
        if isinstance(deployment, Deployment):
            found.append(deployment)
    return found


def _budget_failure(policy: RoutePolicy) -> DeploymentFailure:
    return DeploymentFailure(
        FailureClass.TRANSPORT,
        f"the {policy.budget_s:.0f}s gateway budget was spent before this attempt",
    )


__all__ = ["Gateway"]
