from __future__ import annotations

import io
import json
import random
import time
from decimal import Decimal

import pytest
from django.core.cache import cache
from django.core.management import call_command
from prometheus_client import REGISTRY

from gradellm.core.exceptions import ConfigurationError, JudgeError
from gradellm.gateway import Gateway
from gradellm.gateway.completion import CompletionRequest, CompletionResult
from gradellm.gateway.config import Deployment, build_config, load_config
from gradellm.gateway.errors import (
    ContentFiltered,
    DeploymentFailure,
    FailureClass,
    GatewayExhausted,
    NoDeploymentAvailable,
)
from gradellm.gateway.state import DeploymentState, HealthStore, reset_local_state
from gradellm.gateway.strategies import RoutingContext, strategy_registry
from gradellm.gateway.transports.base import BaseTransport, transport_registry

KEY_ENV = "GATEWAY_TEST_KEY"


class FakeClock:
    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class ScriptedTransport(BaseTransport):
    name = "scripted"

    def __init__(self, script: dict | None = None, *, clock=None, latency_s: float = 0.0):
        self.script = {name: list(items) for name, items in (script or {}).items()}
        self.calls: list[str] = []
        self.clock = clock
        self.latency_s = latency_s

    def complete(self, deployment: Deployment, request: CompletionRequest):
        self.calls.append(deployment.name)
        if self.clock is not None and self.latency_s:
            self.clock.advance(self.latency_s)
        queue = self.script.get(deployment.name) or []
        outcome = queue.pop(0) if queue else served_by(deployment)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def served_by(deployment: Deployment) -> CompletionResult:
    return CompletionResult(
        text=f'{{"served_by": "{deployment.name}"}}',
        model=deployment.model,
        input_tokens=100,
        output_tokens=20,
        tokens_used=120,
        cost_usd=Decimal("0.001"),
        raw={"finish_reason": "stop"},
    )


def fails(failure: str, message: str = "scripted failure", **kwargs) -> DeploymentFailure:
    return DeploymentFailure(failure, message, **kwargs)


def spec(name: str, **overrides) -> dict:
    return {
        "name": name,
        "provider": "scripted",
        "model": f"test/{name}",
        "api_key_env": KEY_ENV,
        **overrides,
    }


def group(*deployments: dict, strategy: str = "first-available", **policy) -> dict:
    return {"strategy": strategy, "deployments": list(deployments), "policy": policy}


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.setenv(KEY_ENV, "test-credential")
    cache.clear()
    reset_local_state()
    yield
    cache.clear()
    reset_local_state()


@pytest.fixture(autouse=True)
def fresh_default_gateway():
    from gradellm import gateway

    gateway.reset_default_gateway()
    yield
    gateway.reset_default_gateway()


@pytest.fixture
def no_waiting(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(time, "sleep", waits.append)
    return waits


@pytest.fixture
def clock():
    return FakeClock()


@pytest.fixture
def slept(clock):
    waits: list[float] = []

    def sleep(seconds: float) -> None:
        waits.append(seconds)
        clock.advance(seconds)

    sleep.waits = waits  # type: ignore[attr-defined]
    return sleep


@pytest.fixture
def transport():
    holder = ScriptedTransport()
    transport_registry.register(holder.name, holder, override=True)
    yield holder
    transport_registry.unregister(holder.name)


def build_gateway(groups, *, clock, transport, sleep=None, seed=7, aliases=None, policy=None):
    store = HealthStore(clock=clock)
    return Gateway(
        config=build_config(groups, aliases or {}, policy or {}),
        store=store,
        clock=clock,
        sleep=sleep if sleep is not None else (lambda seconds: None),
        rng=random.Random(seed),
    )


def ask(gateway: Gateway, target: str = "panel", **kwargs) -> CompletionResult:
    return gateway.complete(
        CompletionRequest(system="grade this", user="a submission"), target=target, **kwargs
    )


def context_for(deployments, *, states=None, rng=None, clock=None):
    return RoutingContext(
        group="panel",
        states=states or {},
        rng=rng or random.Random(1),
        store=HealthStore(clock=clock or FakeClock()),
    )


def deployments_for(config, name: str = "panel") -> list[Deployment]:
    return list(config.groups[name].deployments)


def test_first_available_keeps_the_declared_order():
    config = build_config({"panel": group(spec("a"), spec("b"), spec("c"))}, {}, {})
    order = strategy_registry.get("first-available").order(
        deployments_for(config), context_for(None)
    )

    assert [d.name for d in order] == ["a", "b", "c"]


def test_weighted_routing_follows_the_weights_and_repeats_exactly():
    config = build_config(
        {"panel": group(spec("heavy", weight=9), spec("light", weight=1))}, {}, {}
    )
    strategy = strategy_registry.get("weighted")

    rng = random.Random(11)
    firsts = [
        strategy.order(deployments_for(config), context_for(None, rng=rng))[0].name
        for _ in range(400)
    ]
    share = firsts.count("heavy") / len(firsts)
    assert 0.84 <= share <= 0.96, share

    first = strategy.order(deployments_for(config), context_for(None, rng=random.Random(3)))
    again = strategy.order(deployments_for(config), context_for(None, rng=random.Random(3)))
    assert [d.name for d in first] == [d.name for d in again]


def test_weight_zero_is_only_used_when_nothing_else_is_left():
    config = build_config(
        {"panel": group(spec("spare", weight=0), spec("main", weight=1))}, {}, {}
    )
    strategy = strategy_registry.get("weighted")

    for _ in range(50):
        order = strategy.order(deployments_for(config), context_for(None))
        assert [d.name for d in order] == ["main", "spare"]


def test_round_robin_rotates_across_calls(clock):
    config = build_config({"panel": group(spec("a"), spec("b"), spec("c"))}, {}, {})
    strategy = strategy_registry.get("round-robin")
    store = HealthStore(clock=clock)

    picks = [
        strategy.order(
            deployments_for(config),
            RoutingContext(group="panel", states={}, rng=random.Random(), store=store),
        )[0].name
        for _ in range(4)
    ]

    assert picks == ["a", "b", "c", "a"]


def test_least_latency_prefers_the_deployment_with_the_lower_p95(clock):
    config = build_config({"panel": group(spec("slow"), spec("quick"))}, {}, {})
    store = HealthStore(clock=clock)
    policy = config.groups["panel"].policy
    for latency in (4.0, 5.0, 6.0):
        store.record_success("panel/slow", latency, policy=policy)
    for latency in (0.5, 0.6, 0.7):
        store.record_success("panel/quick", latency, policy=policy)

    states = {d.label: store.snapshot(d.label) for d in deployments_for(config)}
    order = strategy_registry.get("least-latency").order(
        deployments_for(config), context_for(None, states=states, clock=clock)
    )

    assert [d.name for d in order] == ["quick", "slow"]


def test_a_deployment_with_no_history_is_tried_before_a_slow_one(clock):
    config = build_config({"panel": group(spec("slow"), spec("unknown"))}, {}, {})
    store = HealthStore(clock=clock)
    store.record_success("panel/slow", 9.0, policy=config.groups["panel"].policy)

    states = {d.label: store.snapshot(d.label) for d in deployments_for(config)}
    order = strategy_registry.get("least-latency").order(
        deployments_for(config), context_for(None, states=states, clock=clock)
    )

    assert [d.name for d in order] == ["unknown", "slow"]


def test_least_cost_orders_by_input_price_then_output_price():
    config = build_config(
        {
            "panel": group(
                spec("dear", price_per_mtok_in=5.0, price_per_mtok_out=25.0),
                spec("cheap", price_per_mtok_in=0.5, price_per_mtok_out=2.0),
                spec("middling", price_per_mtok_in=3.0, price_per_mtok_out=15.0),
            )
        },
        {},
        {},
    )
    order = strategy_registry.get("least-cost").order(
        deployments_for(config), context_for(None)
    )

    assert [d.name for d in order] == ["cheap", "middling", "dear"]


def test_least_cost_skips_the_cheapest_when_it_is_in_cooldown(clock, transport):
    groups = {
        "panel": group(
            spec("cheap", price_per_mtok_in=0.5),
            spec("dear", price_per_mtok_in=5.0),
            strategy="least-cost",
        )
    }
    gateway = build_gateway(groups, clock=clock, transport=transport)
    policy = gateway.config().groups["panel"].policy
    for _ in range(policy.cooldown_failures):
        gateway.store.record_failure(
            "panel/cheap", failure=FailureClass.TRANSPORT, detail="down", policy=policy
        )

    result = ask(gateway)

    assert result.deployment == "dear"
    assert transport.calls == ["dear"]


def test_a_failure_moves_to_the_next_deployment_and_records_who_served(clock, transport):
    transport.script["first"] = [fails(FailureClass.BAD_RESPONSE, "nothing usable")]
    gateway = build_gateway(
        {"panel": group(spec("first"), spec("second"))}, clock=clock, transport=transport
    )

    result = ask(gateway)

    assert result.deployment == "second"
    assert result.failed_over
    assert [(a.deployment, a.outcome) for a in result.attempts] == [
        ("first", FailureClass.BAD_RESPONSE),
        ("second", "success"),
    ]


def test_a_rate_limit_waits_out_the_providers_delay_on_the_same_deployment(
    clock, transport, slept
):
    transport.script["first"] = [fails(FailureClass.RATE_LIMIT, "429", retry_after=7.0)]
    gateway = build_gateway(
        {"panel": group(spec("first"), spec("second"))},
        clock=clock,
        transport=transport,
        sleep=slept,
    )

    result = ask(gateway)

    assert result.deployment == "first"
    assert transport.calls == ["first", "first"]
    assert slept.waits == [7.0]


def test_a_rate_limit_fails_over_once_the_deployments_attempts_are_spent(
    clock, transport, slept
):
    limited = [fails(FailureClass.RATE_LIMIT, "429", retry_after=1.0) for _ in range(2)]
    transport.script["first"] = limited
    gateway = build_gateway(
        {"panel": group(spec("first"), spec("second"), attempts_per_deployment=2)},
        clock=clock,
        transport=transport,
        sleep=slept,
    )

    result = ask(gateway)

    assert transport.calls == ["first", "first", "second"]
    assert result.deployment == "second"


def test_a_retry_that_would_not_fit_the_budget_fails_over_instead(clock, transport, slept):
    transport.script["first"] = [fails(FailureClass.RATE_LIMIT, "429", retry_after=25.0)]
    gateway = build_gateway(
        {"panel": group(spec("first"), spec("second"), budget_s=10.0)},
        clock=clock,
        transport=transport,
        sleep=slept,
    )

    result = ask(gateway)

    assert slept.waits == [], "waiting 25s inside a 10s budget helps nobody"
    assert result.deployment == "second"


def test_a_context_length_error_fails_over_to_a_larger_context_deployment(clock, transport):
    transport.script["small"] = [fails(FailureClass.CONTEXT_LENGTH, "prompt is too long")]
    gateway = build_gateway(
        {
            "panel": group(
                spec("small", context_window=8_000),
                spec("same-size", context_window=8_000),
                spec("roomy", context_window=200_000),
            )
        },
        clock=clock,
        transport=transport,
    )

    result = ask(gateway)

    assert transport.calls == ["small", "roomy"]
    assert result.deployment == "roomy"


def test_a_context_length_error_with_nowhere_larger_to_go_gives_up(clock, transport):
    transport.script["small"] = [fails(FailureClass.CONTEXT_LENGTH, "prompt is too long")]
    gateway = build_gateway(
        {
            "panel": group(
                spec("small", context_window=8_000), spec("also-small", context_window=8_000)
            )
        },
        clock=clock,
        transport=transport,
    )

    with pytest.raises(GatewayExhausted) as excinfo:
        ask(gateway)

    assert excinfo.value.failure == FailureClass.CONTEXT_LENGTH
    assert transport.calls == ["small"]


def test_an_auth_failure_takes_the_deployment_out_immediately(clock, transport):
    transport.script["broken"] = [fails(FailureClass.AUTH, "401 invalid key")]
    gateway = build_gateway(
        {"panel": group(spec("broken"), spec("working"), attempts_per_deployment=3)},
        clock=clock,
        transport=transport,
    )

    first = ask(gateway)
    second = ask(gateway)

    assert transport.calls == ["broken", "working", "working"]
    assert first.deployment == "working" and second.deployment == "working"

    state = gateway.store.snapshot("panel/broken")
    assert state.quarantined(clock()) and state.quarantine_reason == FailureClass.AUTH


def test_a_content_refusal_is_not_retried_and_is_not_held_against_the_deployment(
    clock, transport
):
    transport.script["first"] = [fails(FailureClass.CONTENT_FILTER, "I cannot help with that")]
    gateway = build_gateway(
        {"panel": group(spec("first"), spec("second"), attempts_per_deployment=3)},
        clock=clock,
        transport=transport,
    )

    with pytest.raises(ContentFiltered):
        ask(gateway)

    assert transport.calls == ["first"]
    state = gateway.store.snapshot("panel/first")
    assert state.outcomes == () and not state.in_cooldown(clock())
    assert state.last_error["class"] == FailureClass.CONTENT_FILTER


class _ScriptedJudge:
    name = "test-judge"
    model = "test/scripted"
    model_target = ""

    def gateway_deployment(self) -> Deployment:
        return Deployment(
            name="scripted",
            provider="scripted",
            model=self.model,
            api_key_env=KEY_ENV,
            group=self.name,
        )


def route(judge=None) -> CompletionResult:
    from gradellm.judges.routing import route_completion

    return route_completion(
        judge or _ScriptedJudge(), CompletionRequest(system="grade this", user="work")
    )


def test_a_refusal_reaches_a_judge_as_an_error_rather_than_a_score(transport):
    transport.script["scripted"] = [fails(FailureClass.CONTENT_FILTER, "I cannot help")]

    with pytest.raises(JudgeError, match="declined"):
        route()

    assert transport.calls == ["scripted"]


def test_an_outage_reaches_a_judge_as_a_transient_error(transport, no_waiting):
    from gradellm.core.exceptions import ProviderUnavailable

    transport.script["scripted"] = [fails(FailureClass.TRANSPORT, "reset") for _ in range(4)]

    with pytest.raises(ProviderUnavailable):
        route()


def test_a_rate_limit_reaches_a_judge_with_the_providers_own_delay(transport, no_waiting):
    from gradellm.core.exceptions import ProviderRateLimited

    transport.script["scripted"] = [
        fails(FailureClass.RATE_LIMIT, "429", retry_after=9.0) for _ in range(4)
    ]

    with pytest.raises(ProviderRateLimited) as excinfo:
        route()

    assert excinfo.value.retry_after == 9.0
    assert no_waiting == [9.0], "the provider's delay is honoured once, then it fails over"


def test_repeated_failures_take_a_deployment_out_and_a_probe_puts_it_back(clock, transport):
    groups = {
        "panel": group(
            spec("flaky"),
            spec("standby"),
            cooldown_failures=2,
            cooldown_s=60.0,
            attempts_per_deployment=1,
        )
    }
    gateway = build_gateway(groups, clock=clock, transport=transport)
    transport.script["flaky"] = [
        fails(FailureClass.TRANSPORT, "connection reset") for _ in range(2)
    ]

    assert ask(gateway).deployment == "standby"
    assert ask(gateway).deployment == "standby"

    transport.calls.clear()
    assert ask(gateway).deployment == "standby"
    assert transport.calls == ["standby"]

    clock.advance(61.0)
    transport.calls.clear()
    assert ask(gateway).deployment == "flaky"
    assert transport.calls == ["flaky"]


def test_a_failed_probe_doubles_the_cooldown(clock, transport):
    groups = {
        "panel": group(
            spec("dead"),
            spec("standby"),
            cooldown_failures=1,
            cooldown_s=30.0,
            attempts_per_deployment=1,
        )
    }
    gateway = build_gateway(groups, clock=clock, transport=transport)
    transport.script["dead"] = [fails(FailureClass.TRANSPORT, "down") for _ in range(4)]

    ask(gateway)
    first = gateway.store.snapshot("panel/dead").cooldown_s

    clock.advance(31.0)
    ask(gateway)
    second = gateway.store.snapshot("panel/dead").cooldown_s

    assert first == 30.0
    assert second == 60.0


def test_only_one_caller_probes_a_recovering_deployment(clock, transport):
    groups = {
        "panel": group(
            spec("recovering"),
            spec("standby"),
            cooldown_failures=1,
            cooldown_s=30.0,
            attempts_per_deployment=1,
        )
    }
    gateway = build_gateway(groups, clock=clock, transport=transport)
    transport.script["recovering"] = [fails(FailureClass.TRANSPORT, "down")]

    ask(gateway)
    clock.advance(31.0)

    assert gateway.store.claim_probe("panel/recovering", ttl_s=30.0)
    transport.calls.clear()

    assert ask(gateway).deployment == "standby"
    assert transport.calls == ["standby"]


def test_every_deployment_in_cooldown_fails_fast_rather_than_calling_anything(clock, transport):
    groups = {"panel": group(spec("one"), spec("two"), cooldown_failures=1)}
    gateway = build_gateway(groups, clock=clock, transport=transport)
    policy = gateway.config().groups["panel"].policy
    for label in ("panel/one", "panel/two"):
        gateway.store.record_failure(
            label, failure=FailureClass.TRANSPORT, detail="down", policy=policy
        )

    transport.calls.clear()
    with pytest.raises(GatewayExhausted, match="out of rotation"):
        ask(gateway)

    assert transport.calls == []


def test_cooldowns_survive_a_cache_outage_in_process(clock, transport, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("redis is not answering")

    monkeypatch.setattr(cache, "get", unavailable)
    monkeypatch.setattr(cache, "set", unavailable)

    groups = {
        "panel": group(
            spec("flaky"), spec("standby"), cooldown_failures=1, attempts_per_deployment=1
        )
    }
    gateway = build_gateway(groups, clock=clock, transport=transport)
    transport.script["flaky"] = [fails(FailureClass.TRANSPORT, "down")]

    assert ask(gateway).deployment == "standby"
    transport.calls.clear()
    assert ask(gateway).deployment == "standby"

    assert transport.calls == ["standby"], "the cooldown must hold without a shared cache"


def test_the_wall_clock_budget_stops_the_search(clock, transport):
    transport.clock = clock
    transport.latency_s = 40.0
    for name in ("one", "two", "three"):
        transport.script[name] = [fails(FailureClass.TRANSPORT, "timed out")]
    gateway = build_gateway(
        {
            "panel": group(
                spec("one"),
                spec("two"),
                spec("three"),
                budget_s=60.0,
                attempts_per_deployment=1,
            )
        },
        clock=clock,
        transport=transport,
    )

    with pytest.raises(GatewayExhausted, match="retry budget ran out"):
        ask(gateway)

    assert transport.calls == ["one", "two"]


def test_the_group_can_bound_how_many_deployments_are_tried(clock, transport):
    for name in ("one", "two", "three"):
        transport.script[name] = [fails(FailureClass.TRANSPORT, "down")]
    gateway = build_gateway(
        {
            "panel": group(
                spec("one"),
                spec("two"),
                spec("three"),
                max_deployments=2,
                attempts_per_deployment=1,
            )
        },
        clock=clock,
        transport=transport,
    )

    with pytest.raises(GatewayExhausted):
        ask(gateway)

    assert transport.calls == ["one", "two"]


def test_backoff_is_jittered_across_the_whole_window(clock, transport, slept):
    transport.script["only"] = [fails(FailureClass.TRANSPORT, "reset") for _ in range(3)]
    gateway = build_gateway(
        {"panel": group(spec("only"), attempts_per_deployment=3, base_delay_s=2.0)},
        clock=clock,
        transport=transport,
        sleep=slept,
    )

    with pytest.raises(GatewayExhausted):
        ask(gateway)

    assert len(slept.waits) == 2
    assert 0 < slept.waits[0] <= 2.0
    assert 0 < slept.waits[1] <= 4.0


def test_an_alias_resolves_to_a_deployment_at_call_time(clock, transport):
    gateway = build_gateway(
        {"panel": group(spec("old"), spec("new"))},
        aliases={"latest": "panel/new"},
        clock=clock,
        transport=transport,
    )

    result = ask(gateway, target="latest")

    assert result.deployment == "new", "an alias outranks the group's own order"


def test_an_alias_pins_a_preference_not_a_prison(clock, transport):
    transport.script["new"] = [fails(FailureClass.TRANSPORT, "down")]
    gateway = build_gateway(
        {"panel": group(spec("old"), spec("new"), attempts_per_deployment=1)},
        aliases={"latest": "panel/new"},
        clock=clock,
        transport=transport,
    )

    assert ask(gateway, target="latest").deployment == "old"


def test_an_alias_pointing_at_nothing_is_a_configuration_error(clock, transport):
    gateway = build_gateway(
        {"panel": group(spec("only"))},
        aliases={"latest": "panel/retired"},
        clock=clock,
        transport=transport,
    )

    with pytest.raises(ConfigurationError, match="no deployment 'retired'"):
        ask(gateway, target="latest")


def test_a_misspelled_deployment_key_is_refused_rather_than_ignored():
    with pytest.raises(ConfigurationError, match="unknown deployment key"):
        build_config({"panel": {"deployments": [dict(spec("a"), wieght=9)]}}, {}, {})


def test_an_unknown_routing_strategy_names_itself(clock, transport):
    gateway = build_gateway(
        {"panel": group(spec("a"), strategy="follow-the-sun")}, clock=clock, transport=transport
    )

    with pytest.raises(ConfigurationError, match="follow-the-sun"):
        ask(gateway)


def test_an_entry_that_is_not_a_routing_group_is_ignored():
    config = build_config({"panel": group(spec("a")), "claude": "anthropic"}, {}, {})

    assert sorted(config.groups) == ["panel"]


@pytest.mark.django_db
def test_a_tenant_overrides_a_group_whole(tenant):
    tenant.settings = {
        "model_groups": {
            "panel-fast": {"strategy": "weighted", "deployments": [spec("tenant-model")]}
        }
    }
    tenant.save(update_fields=["settings"])

    deployment_wide = load_config()
    for_tenant = load_config(tenant)

    assert [d.name for d in deployment_wide.groups["panel-fast"].deployments] != [
        "tenant-model"
    ]
    assert [d.name for d in for_tenant.groups["panel-fast"].deployments] == ["tenant-model"]
    assert "panel-careful" in for_tenant.groups


def test_a_group_with_no_credential_anywhere_is_a_configuration_error(
    clock, transport, monkeypatch
):
    monkeypatch.delenv(KEY_ENV, raising=False)
    gateway = build_gateway(
        {"panel": group(spec("a"), spec("b"))}, clock=clock, transport=transport
    )

    with pytest.raises(NoDeploymentAvailable, match=KEY_ENV):
        ask(gateway)

    assert transport.calls == [], "a 401 is a slow way to learn what the environment knows"


def test_health_reports_a_missing_credential_honestly(clock, transport):
    gateway = build_gateway(
        {
            "panel": group(
                spec("configured"), spec("unconfigured", api_key_env="NOT_SET_ANYWHERE")
            )
        },
        clock=clock,
        transport=transport,
    )

    rows = {row["deployment"]: row for row in gateway.health()["deployments"]}

    assert rows["configured"]["credential_present"] is True
    assert rows["unconfigured"]["credential_present"] is False
    assert rows["unconfigured"]["healthy"] is False
    assert rows["unconfigured"]["credential_env"] == "NOT_SET_ANYWHERE"


def test_health_reports_recent_success_rate_latency_and_the_last_error(clock, transport):
    transport.script["watched"] = [fails(FailureClass.TRANSPORT, "connection reset by peer")]
    gateway = build_gateway(
        {"panel": group(spec("watched"), spec("standby"), attempts_per_deployment=1)},
        clock=clock,
        transport=transport,
    )
    transport.clock = clock
    transport.latency_s = 2.0

    ask(gateway)
    ask(gateway)

    rows = {row["deployment"]: row for row in gateway.health()["deployments"]}
    watched = rows["watched"]

    assert watched["samples"] == 2
    assert watched["success_rate"] == 0.5
    assert watched["p95_latency_s"] == pytest.approx(2.0)
    assert rows["standby"]["last_error"] is None


def test_health_shows_a_cooldown_and_how_long_is_left(clock, transport):
    gateway = build_gateway(
        {"panel": group(spec("down"), cooldown_failures=1, cooldown_s=90.0)},
        clock=clock,
        transport=transport,
    )
    gateway.store.record_failure(
        "panel/down",
        failure=FailureClass.TRANSPORT,
        detail="upstream returned 503",
        policy=gateway.config().groups["panel"].policy,
    )

    clock.advance(30.0)
    row = gateway.health()["deployments"][0]

    assert row["in_cooldown"] is True
    assert row["cooldown_remaining_s"] == pytest.approx(60.0)
    assert row["last_error"]["message"] == "upstream returned 503"
    assert row["last_error"]["at"].endswith("+00:00")


def test_health_lists_the_deployments_judges_pin_for_themselves():
    from gradellm import gateway

    rows = {row["deployment"] for row in gateway.health()["deployments"]}

    assert "lfm-3-1.7b:free" in rows
    assert "opus" in rows, "the configured groups are reported too"


def test_health_resolves_the_aliases_it_reports():
    from gradellm import gateway

    aliases = {row["alias"]: row for row in gateway.health()["aliases"]}

    assert aliases["claude-latest"]["points_at"] == "panel-deep/fable"
    assert aliases["claude-latest"]["model"] == "claude-fable-5"
    assert not aliases["claude-latest"]["error"]


def test_p95_is_the_tail_not_the_mean():
    state = DeploymentState(latencies_s=tuple([1.0] * 18 + [30.0, 30.0]))

    assert state.p95_latency_s() == 30.0
    assert state.success_rate() is None


def _counter(name: str, **labels) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_attempts_fallbacks_cooldowns_and_retries_are_counted(clock, transport, slept):
    labels = {"group": "metrics-panel", "deployment": "first"}
    before = {
        "attempt": _counter("gradellm_gateway_attempts_total", **labels, outcome="transport"),
        "fallback": _counter("gradellm_gateway_fallbacks_total", group="metrics-panel"),
        "cooldown": _counter("gradellm_gateway_cooldowns_total", deployment="first"),
        "retry": _counter(
            "gradellm_gateway_retries_total", deployment="first", reason="transport"
        ),
        "latency": _counter("gradellm_gateway_latency_seconds_count", deployment="second"),
    }
    transport.script["first"] = [fails(FailureClass.TRANSPORT, "reset") for _ in range(2)]
    gateway = build_gateway(
        {
            "metrics-panel": group(
                spec("first"), spec("second"), attempts_per_deployment=2, cooldown_failures=2
            )
        },
        clock=clock,
        transport=transport,
        sleep=slept,
    )

    ask(gateway, target="metrics-panel")

    assert (
        _counter("gradellm_gateway_attempts_total", **labels, outcome="transport")
        - before["attempt"]
        == 2
    )
    assert (
        _counter("gradellm_gateway_fallbacks_total", group="metrics-panel") - before["fallback"]
        == 1
    )
    assert (
        _counter("gradellm_gateway_cooldowns_total", deployment="first") - before["cooldown"]
        == 1
    )
    assert (
        _counter("gradellm_gateway_retries_total", deployment="first", reason="transport")
        - before["retry"]
        == 1
    )


VERDICT_JSON = json.dumps(
    {
        "score": 18,
        "confidence": 0.8,
        "reasoning": "Install and usage are covered; no licence.",
        "strengths": ["Install section is present"],
        "weaknesses": ["No licence file"],
        "suggestions": ["Add a LICENSE"],
        "citations": ["README.md"],
    }
)


class _FakeResponse:
    def __init__(self, status_code: int, payload: dict, headers: dict | None = None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


def test_the_openrouter_judge_still_returns_a_verdict_through_the_gateway(monkeypatch):
    import requests

    from gradellm.gateway.transports.openrouter import _reset_capability_cache
    from gradellm.judges.base import JudgeRequest
    from gradellm.judges.providers.openrouter import LiquidFreeJudge

    _reset_capability_cache()
    sent: list[dict] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append(json)
        return _FakeResponse(
            200,
            {
                "id": "gen-abc",
                "provider": "Novita",
                "choices": [{"message": {"content": VERDICT_JSON}, "finish_reason": "stop"}],
                "usage": {
                    "prompt_tokens": 900,
                    "completion_tokens": 308,
                    "total_tokens": 1208,
                    "cost": 0.00042,
                },
            },
        )

    monkeypatch.setattr(requests, "post", fake_post)

    verdict = LiquidFreeJudge(api_key="sk-or-test").judge(
        JudgeRequest(
            criterion_key="documentation",
            criterion_title="Documentation",
            criterion_description="Is this documented well enough to hand over?",
            max_score=25.0,
            excerpts=[{"path": "README.md", "content": "# Cache\n\n## Install\n"}],
            seed=7,
        )
    )

    assert verdict.score == 18
    assert verdict.max_score == 25.0
    assert verdict.citations == ["README.md"]
    assert verdict.model == "liquid/lfm-3-1.7b:free"
    assert verdict.tokens_used == 1208
    assert verdict.prompt_tokens == 900 and verdict.completion_tokens == 308
    assert verdict.cost_usd == Decimal("0.00042")
    assert verdict.raw["provider"] == "Novita"
    assert verdict.raw["generation_id"] == "gen-abc"
    assert verdict.raw["deployment"] == "lfm-3-1.7b:free"
    assert sent[0]["model"] == "liquid/lfm-3-1.7b:free"


def test_a_judge_falls_back_to_its_own_model_when_its_group_is_not_configured(settings):
    from gradellm.judges.providers.anthropic_judge import AnthropicJudge

    settings.GRADELLM = {**settings.GRADELLM, "MODEL_GROUPS": {}, "MODEL_ALIASES": {}}
    judge = AnthropicJudge()

    assert judge.model_target == "panel-careful"
    assert judge.gateway_deployment().model == "claude-opus-5"


def test_a_judge_constructed_with_a_model_pins_it(settings):
    from gradellm.judges.providers.anthropic_judge import AnthropicJudge

    judge = AnthropicJudge(model="claude-haiku-4-5")

    assert judge.model_target == ""
    assert judge.gateway_deployment().model == "claude-haiku-4-5"


@pytest.fixture
def instructor(db, tenant):
    from django.contrib.auth import get_user_model

    from gradellm.tenancy.models import Membership, Role

    user = get_user_model().objects.create_user(username="ops", password="test-password")
    Membership.objects.create(tenant=tenant, user=user, role=Role.INSTRUCTOR)
    return user


@pytest.mark.django_db
def test_the_health_endpoint_is_tenant_scoped_and_reports_deployments(instructor, tenant):
    from rest_framework.test import APIClient

    client = APIClient()
    client.force_authenticate(user=instructor)
    response = client.get("/api/v1/gateway/health/", HTTP_X_TENANT=tenant.slug)

    assert response.status_code == 200
    payload = response.json()
    assert {row["deployment"] for row in payload["deployments"]} >= {"opus", "sonnet"}
    assert payload["aliases"][0]["alias"] == "claude-latest"


@pytest.mark.django_db
def test_the_health_endpoint_needs_a_tenant(tenant):
    from rest_framework.test import APIClient

    assert APIClient().get("/api/v1/gateway/health/").status_code in (401, 403)


@pytest.mark.django_db
def test_a_grader_cannot_read_the_gateways_health(tenant):
    from django.contrib.auth import get_user_model
    from rest_framework.test import APIClient

    from gradellm.tenancy.models import Membership, Role

    user = get_user_model().objects.create_user(username="grader", password="test-password")
    Membership.objects.create(tenant=tenant, user=user, role=Role.GRADER)
    client = APIClient()
    client.force_authenticate(user=user)

    response = client.get("/api/v1/gateway/health/", HTTP_X_TENANT=tenant.slug)

    assert response.status_code == 403


def test_the_management_command_prints_the_same_deployments():
    out = io.StringIO()
    call_command("gateway_health", stdout=out)
    printed = out.getvalue()

    assert "panel-careful" in printed
    assert "claude-opus-5" in printed
    assert "claude-latest -> panel-deep/fable" in printed


def test_the_management_command_puts_a_deployment_back_in_rotation():
    from gradellm import gateway

    store = gateway.default_gateway().store
    store.quarantine("panel-careful/opus", reason="auth", seconds=3600, detail="401")
    assert store.snapshot("panel-careful/opus").quarantine_reason == "auth"

    out = io.StringIO()
    call_command("gateway_health", "--clear", "panel-careful/opus", stdout=out)

    assert "back in rotation" in out.getvalue()
    assert store.snapshot("panel-careful/opus").quarantine_reason == ""


def test_clearing_a_deployment_that_does_not_exist_says_so():
    from django.core.management.base import CommandError

    with pytest.raises(CommandError, match="no deployment"):
        call_command("gateway_health", "--clear", "panel-careful/nonexistent")


def test_the_management_command_can_emit_json_for_a_script():
    out = io.StringIO()
    call_command("gateway_health", "--group", "panel-fast", "--json", stdout=out)
    payload = json.loads(out.getvalue())

    assert {row["deployment"] for row in payload["deployments"]} == {"sonnet", "haiku"}
