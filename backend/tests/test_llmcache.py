from __future__ import annotations

import dataclasses
import json
from decimal import Decimal

import pytest
import redis
import requests
from django.conf import settings
from django.core.cache import cache as django_cache
from django.test import override_settings

from gradellm.core.enums import EvidenceKind
from gradellm.evaluation.orchestrator import run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.gateway.transports.openrouter import _reset_capability_cache
from gradellm.judges.base import VERDICT_SCHEMA, JudgeRequest
from gradellm.judges.pipeline import complete
from gradellm.judges.providers.openrouter import LiquidFreeJudge
from gradellm.llmcache import ModelCall, ModelCompletion, ResponseCache, cache_key, key_fields
from gradellm.llmcache.base import tenant_namespace
from gradellm.observability import callbacks as cb
from gradellm.observability.builtin import WebhookCallback

VERDICT = {
    "score": 18,
    "confidence": 0.8,
    "reasoning": "Install and usage are covered; no licence.",
    "strengths": ["Install section is present"],
    "weaknesses": ["No licence file"],
    "suggestions": ["Add a LICENSE"],
    "citations": ["README.md"],
}
VERDICT_JSON = json.dumps(VERDICT)


@pytest.fixture(autouse=True)
def clean_state():
    django_cache.clear()
    _reset_capability_cache()
    yield
    django_cache.clear()
    _reset_capability_cache()


def make_call(**overrides) -> ModelCall:
    fields: dict = {
        "tenant_slug": "test-uni",
        "provider": "or-liquid-free",
        "model": "liquid/lfm-2.5-2.6b:free",
        "system_prompt": "You are grading a criterion.",
        "user_prompt": "### README.md\nA tiny inventory tracker.\n",
        "temperature": 0.0,
        "max_tokens": 4096,
        "seed": 7,
        "response_format": "json_schema",
        "response_schema": VERDICT_SCHEMA,
        "reasoning_max_tokens": 2048,
    }
    fields.update(overrides)
    return ModelCall(**fields)


def make_completion(**overrides) -> ModelCompletion:
    fields: dict = {
        "text": VERDICT_JSON,
        "parsed": dict(VERDICT),
        "tokens_used": 1208,
        "cost_usd": Decimal("0.00042"),
        "raw": {"provider": "Novita", "finish_reason": "stop"},
        "original_cost_usd": Decimal("0.00042"),
        "original_tokens": 1208,
    }
    fields.update(overrides)
    return ModelCompletion(**fields)


class _DeadRedis:
    def get(self, key):
        raise redis.exceptions.ConnectionError("Error 111 connecting to redis:6379")

    def set(self, key, value, timeout=None):
        raise redis.exceptions.ConnectionError("Error 111 connecting to redis:6379")


class _RecordingCache:
    def __init__(self) -> None:
        self.entries: dict = {}
        self.timeouts: dict = {}

    def get(self, key):
        return self.entries.get(key)

    def set(self, key, value, timeout=None):
        self.entries[key] = value
        self.timeouts[key] = timeout


FIELD_MUTATIONS = [
    ("tenant_slug", "other-uni"),
    ("provider", "or-ling-free"),
    ("model", "google/gemini-2.5-flash"),
    ("system_prompt", "You are grading strictly."),
    ("user_prompt", "### README.md\nA tiny inventory tracker!\n"),
    ("temperature", 0.7),
    ("top_p", 0.9),
    ("max_tokens", 8192),
    ("seed", 8),
    ("stop", ("###",)),
    ("response_format", "prompt_json"),
    ("response_schema", {"type": "object", "properties": {"score": {"type": "number"}}}),
    ("reasoning_max_tokens", 4096),
    ("extra", {"effort": "xhigh"}),
]

BOOKKEEPING_FIELDS = {"run_id", "criterion_key"}


def test_two_identical_requests_share_a_key():
    assert cache_key(make_call()) == cache_key(make_call())


@pytest.mark.parametrize("field,value", FIELD_MUTATIONS, ids=[f for f, _ in FIELD_MUTATIONS])
def test_changing_any_keyed_field_changes_the_key(field, value):
    original = make_call()
    changed = dataclasses.replace(original, **{field: value})

    assert cache_key(original) != cache_key(changed), (
        f"{field} does not affect the cache key, so a request that changes it "
        "would be served the previous answer"
    )


def test_every_field_is_either_keyed_or_deliberately_not():
    declared = {f.name for f in dataclasses.fields(ModelCall)}
    accounted = {name for name, _ in FIELD_MUTATIONS} | BOOKKEEPING_FIELDS

    assert declared == accounted, (
        "ModelCall gained or lost a field: add it to FIELD_MUTATIONS if it "
        f"changes the answer, or to BOOKKEEPING_FIELDS if it does not. "
        f"Unaccounted: {sorted(declared - accounted)}"
    )
    keyed = set(key_fields(make_call())) - {"v"}
    assert not keyed & BOOKKEEPING_FIELDS


def test_bookkeeping_does_not_change_the_key():
    plain = make_call()
    annotated = dataclasses.replace(plain, run_id="run-1", criterion_key="documentation")

    assert cache_key(plain) == cache_key(annotated)


def test_a_call_with_no_tenant_is_never_keyed():
    assert cache_key(make_call(tenant_slug="")) is None


def test_two_tenants_with_the_same_prompt_do_not_share_an_entry():
    one = make_call(tenant_slug="alpha-uni")
    two = make_call(tenant_slug="beta-college")
    assert one.user_prompt == two.user_prompt

    ResponseCache().set(one, make_completion())

    assert ResponseCache().get(one) is not None
    assert ResponseCache().get(two) is None, "a tenant read another tenant's completion"


def test_the_tenant_namespace_is_in_the_key_as_well_as_the_digest():
    key = cache_key(make_call(tenant_slug="alpha-uni"))

    assert tenant_namespace("alpha-uni") in key
    assert tenant_namespace("beta-college") not in key


def test_an_untenanted_call_is_neither_stored_nor_served():
    call = make_call(tenant_slug="")
    cache = ResponseCache()

    assert cache.set(call, make_completion()) is False
    assert cache.get(call) is None


def test_a_stored_completion_comes_back_intact():
    call = make_call()
    ResponseCache().set(call, make_completion())

    replayed = ResponseCache().get(call)

    assert replayed is not None
    assert replayed.text == VERDICT_JSON
    assert replayed.parsed == VERDICT
    assert replayed.raw["provider"] == "Novita"


def test_a_replay_costs_nothing_and_says_what_it_originally_cost():
    call = make_call()
    ResponseCache().set(call, make_completion())

    replayed = ResponseCache().get(call)

    assert replayed.from_cache is True
    assert replayed.cost_usd == Decimal("0")
    assert replayed.tokens_used == 0
    assert replayed.original_cost_usd == Decimal("0.00042")
    assert replayed.original_tokens == 1208
    assert replayed.produced_at


def test_a_replay_is_not_written_back():
    call = make_call()
    ResponseCache().set(call, make_completion())
    replayed = ResponseCache().get(call)

    assert ResponseCache().set(call, replayed) is False


def test_an_empty_completion_is_not_stored():
    assert ResponseCache().set(make_call(), ModelCompletion(text="", parsed=None)) is False


def test_a_completion_larger_than_the_limit_is_not_stored():
    cache = ResponseCache(max_entry_bytes=256)

    assert cache.set(make_call(), make_completion(text="x" * 5000)) is False
    assert ResponseCache().get(make_call()) is None


def test_the_configured_ttl_reaches_the_backend():
    backend = _RecordingCache()
    ResponseCache(cache=backend, ttl_s=1234).set(make_call(), make_completion())

    assert set(backend.timeouts.values()) == {1234}


def test_with_caching_off_a_stored_entry_is_not_read():
    call = make_call()
    ResponseCache(enabled=True).set(call, make_completion())

    assert ResponseCache(enabled=False).get(call) is None
    assert ResponseCache(enabled=True).get(call) is not None


def test_with_caching_off_nothing_is_written():
    call = make_call()

    assert ResponseCache(enabled=False).set(call, make_completion()) is False
    assert ResponseCache(enabled=True).get(call) is None


def test_the_switch_is_read_from_settings():
    call = make_call()
    with override_settings(GRADELLM={"ENABLE_MODEL_CACHE": False}):
        assert ResponseCache().set(call, make_completion()) is False
        assert ResponseCache().get(call) is None
    with override_settings(GRADELLM={"ENABLE_MODEL_CACHE": True}):
        assert ResponseCache().set(call, make_completion()) is True


def test_redis_being_down_reads_as_a_miss_not_an_error():
    cache = ResponseCache(cache=_DeadRedis())

    assert cache.get(make_call()) is None


def test_redis_being_down_makes_a_write_a_no_op():
    cache = ResponseCache(cache=_DeadRedis())

    assert cache.set(make_call(), make_completion()) is False


@pytest.mark.django_db
def test_redis_being_down_degrades_to_no_cache_not_to_a_wrong_answer(monkeypatch):
    monkeypatch.setattr("gradellm.llmcache.store.default_cache", _DeadRedis())
    sent = _patch_post(monkeypatch, [_ok_response(), _ok_response()])
    judge = LiquidFreeJudge(api_key="sk-or-test")

    first = judge.judge(_request())
    second = judge.judge(_request())

    assert len(sent) == 2, "with the cache unavailable both calls must reach the provider"
    assert first.score == second.score == 18
    assert first.from_cache is second.from_cache is False


def _request(**overrides) -> JudgeRequest:
    fields: dict = {
        "criterion_key": "documentation",
        "criterion_title": "Documentation",
        "criterion_description": "Is this documented well enough to hand over?",
        "max_score": 25.0,
        "excerpts": [
            {"path": "README.md", "content": "# Cache\n\n## Install\npip install .\n"}
        ],
        "facts": [{"key": "doc.word_count", "summary": "24 words", "value": 24}],
        "seed": 7,
        "tenant_slug": "test-uni",
        "run_id": "run-1",
    }
    fields.update(overrides)
    return JudgeRequest(**fields)


class _Response:
    def __init__(self, status_code: int, payload: dict, headers: dict | None = None):
        self.status_code = status_code
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        return self._payload


def _ok_response(content: str = VERDICT_JSON, cost: float = 0.00042) -> _Response:
    return _Response(
        200,
        {
            "id": "gen-test",
            "provider": "TestProvider",
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
            "usage": {"total_tokens": 1208, "cost": cost},
        },
    )


def _patch_post(monkeypatch, responses):
    sent: list[dict] = []
    queue = list(responses)

    def fake_post(url, headers=None, json=None, timeout=None):
        sent.append(json)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    monkeypatch.setattr(requests, "post", fake_post)
    return sent


@pytest.mark.django_db
def test_a_hit_skips_the_provider_entirely(monkeypatch):
    sent = _patch_post(monkeypatch, [_ok_response()])
    judge = LiquidFreeJudge(api_key="sk-or-test")

    first = judge.judge(_request())
    second = judge.judge(_request())

    assert len(sent) == 1
    assert second.score == first.score
    assert second.reasoning == first.reasoning


@pytest.mark.django_db
def test_a_replayed_verdict_is_marked_and_free(monkeypatch):
    _patch_post(monkeypatch, [_ok_response()])
    judge = LiquidFreeJudge(api_key="sk-or-test")

    first = judge.judge(_request())
    second = judge.judge(_request())

    assert first.from_cache is False
    assert first.cost_usd == Decimal("0.00042")
    assert second.from_cache is True
    assert second.cost_usd == Decimal("0")
    assert second.tokens_used == 0
    assert second.raw["cached_original_cost_usd"] == "0.00042"


@pytest.mark.django_db
def test_a_different_criterion_is_a_different_call(monkeypatch):
    sent = _patch_post(monkeypatch, [_ok_response(), _ok_response()])
    judge = LiquidFreeJudge(api_key="sk-or-test")

    judge.judge(_request())
    judge.judge(_request(criterion_key="quality", criterion_title="Code quality"))

    assert len(sent) == 2, "a different prompt must not be served the first answer"


@pytest.mark.django_db
def test_a_different_tenant_asking_the_same_question_pays(monkeypatch):
    sent = _patch_post(monkeypatch, [_ok_response(), _ok_response()])
    judge = LiquidFreeJudge(api_key="sk-or-test")

    judge.judge(_request(tenant_slug="alpha-uni"))
    judge.judge(_request(tenant_slug="beta-college"))

    assert len(sent) == 2


@pytest.mark.django_db
def test_a_cache_bypass_actually_asks_the_model_again(monkeypatch):
    sent = _patch_post(monkeypatch, [_ok_response(), _ok_response()])
    judge = LiquidFreeJudge(api_key="sk-or-test")

    judge.judge(_request())
    judge.judge(_request(cache_salt="9f2c1a"))

    assert len(sent) == 2


@pytest.mark.django_db
def test_a_judge_request_with_no_tenant_is_never_cached(monkeypatch):
    sent = _patch_post(monkeypatch, [_ok_response(), _ok_response()])
    judge = LiquidFreeJudge(api_key="sk-or-test")

    judge.judge(_request(tenant_slug=""))
    judge.judge(_request(tenant_slug=""))

    assert len(sent) == 2


@pytest.mark.django_db
def test_a_response_that_does_not_decode_is_not_memoised(monkeypatch):
    sent = _patch_post(
        monkeypatch, [_ok_response("not json at all"), _ok_response("still not json")]
    )
    judge = LiquidFreeJudge(api_key="sk-or-test")

    for _ in range(2):
        with pytest.raises(Exception, match="parse"):
            judge.judge(_request())

    assert len(sent) == 2


@pytest.mark.django_db(transaction=True)
def test_a_cached_completion_is_marked_on_the_evidence_and_costs_nothing(
    monkeypatch, submission, rubric
):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")
    posts: list[dict] = []

    def fake_post(url, headers=None, json=None, timeout=None):
        posts.append(json)
        return _ok_response()

    monkeypatch.setattr(requests, "post", fake_post)

    options = {"no_cache": True}
    panel = {**settings.GRADELLM, "DEFAULT_JUDGES": ["or-liquid-free"]}
    with override_settings(GRADELLM=panel):
        first = run_evaluation(
            create_run(submission=submission, rubric=rubric, options=options)
        )
        calls_after_first = len(posts)
        second = run_evaluation(
            create_run(submission=submission, rubric=rubric, options=options)
        )

    fresh = Evidence.objects.filter(run=first, kind=EvidenceKind.JUDGMENT)
    replayed = Evidence.objects.filter(run=second, kind=EvidenceKind.JUDGMENT)

    assert fresh.count() == rubric.criteria.count()
    assert replayed.count() == fresh.count()
    assert calls_after_first > 0
    assert len(posts) == calls_after_first, "the second run must not call the provider"

    assert not fresh.filter(cache_hit=True).exists()
    assert all(row.cost_usd > 0 for row in fresh)

    assert replayed.filter(cache_hit=True).count() == replayed.count()
    assert all(row.cost_usd == Decimal("0") for row in replayed)
    assert all(row.artifacts.get("cached_produced_at") for row in replayed)

    assert sorted(r.value["score"] for r in fresh) == sorted(r.value["score"] for r in replayed)
    assert second.total_cost_usd == Decimal("0")
    assert first.total_cost_usd > 0


class _ExplodingCallback(cb.BaseCallback):
    name = "test-exploding"
    description = "Raises on every call, to prove that a failing sink is contained."

    def on_model_call(self, event: cb.ModelCallEvent) -> None:
        raise RuntimeError("the observability vendor is having an outage")


class _CountingCallback(cb.BaseCallback):
    name = "test-counting"

    def __init__(self) -> None:
        self.events: list[cb.ModelCallEvent] = []

    def on_model_call(self, event: cb.ModelCallEvent) -> None:
        self.events.append(event)


@pytest.fixture
def broken_and_working_callbacks():
    counter = _CountingCallback()
    cb.callback_registry.register(_ExplodingCallback.name, _ExplodingCallback())
    cb.callback_registry.register(counter.name, counter)
    try:
        with override_settings(
            GRADELLM={"MODEL_CALL_CALLBACKS": [_ExplodingCallback.name, counter.name]}
        ):
            yield counter
    finally:
        cb.callback_registry.unregister(_ExplodingCallback.name)
        cb.callback_registry.unregister(counter.name)


def test_a_callback_that_raises_does_not_stop_the_others(broken_and_working_callbacks):
    cb.emit(cb.ModelCallEvent(call=make_call(), outcome=cb.OK, completion=make_completion()))

    assert len(broken_and_working_callbacks.events) == 1


@pytest.mark.django_db
def test_a_callback_that_raises_does_not_fail_the_run(
    monkeypatch, broken_and_working_callbacks
):
    _patch_post(monkeypatch, [_ok_response()])

    verdict = LiquidFreeJudge(api_key="sk-or-test").judge(_request())

    assert verdict.score == 18
    assert broken_and_working_callbacks.events, "the working callback still ran"


def test_every_outcome_reaches_the_callbacks(broken_and_working_callbacks):
    from gradellm.core.exceptions import ProviderUnavailable

    call = make_call()
    complete(call, lambda: make_completion())
    complete(call, lambda: make_completion())

    def unavailable():
        raise ProviderUnavailable("openrouter 503")

    with pytest.raises(ProviderUnavailable):
        complete(make_call(criterion_key="quality", user_prompt="another"), unavailable)

    outcomes = [event.outcome for event in broken_and_working_callbacks.events]
    assert outcomes == [cb.OK, cb.CACHE_HIT, cb.UNAVAILABLE]


def test_the_webhook_payload_omits_prompt_text_by_default():
    event = cb.ModelCallEvent(
        call=make_call(user_prompt="MY SECRET SUBMISSION TEXT"),
        outcome=cb.OK,
        completion=make_completion(text="THE JUDGE SAID THIS"),
    )

    body = json.dumps(WebhookCallback().build_payload(event))

    assert "MY SECRET SUBMISSION TEXT" not in body
    assert "THE JUDGE SAID THIS" not in body
    assert "or-liquid-free" in body
    assert "user_prompt_sha" in body


def test_the_webhook_payload_includes_prompt_text_when_asked():
    event = cb.ModelCallEvent(
        call=make_call(user_prompt="MY SECRET SUBMISSION TEXT"),
        outcome=cb.OK,
        completion=make_completion(text="THE JUDGE SAID THIS"),
    )

    with override_settings(GRADELLM={"CALLBACK_INCLUDE_PROMPTS": True}):
        body = json.dumps(WebhookCallback().build_payload(event))

    assert "MY SECRET SUBMISSION TEXT" in body
    assert "THE JUDGE SAID THIS" in body


def test_the_webhook_is_inert_without_a_url():
    with override_settings(GRADELLM={"CALLBACK_WEBHOOK_URL": ""}):
        assert WebhookCallback().is_available() is False
    with override_settings(GRADELLM={"CALLBACK_WEBHOOK_URL": "https://example.invalid/hook"}):
        assert WebhookCallback().is_available() is True


def test_an_unreachable_webhook_does_not_propagate(monkeypatch):
    import httpx

    def refuse(self, url, **kwargs):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(httpx.Client, "post", refuse)
    event = cb.ModelCallEvent(call=make_call(), outcome=cb.OK, completion=make_completion())

    with override_settings(
        GRADELLM={
            "CALLBACK_WEBHOOK_URL": "https://example.invalid/hook",
            "CALLBACK_WEBHOOK_TIMEOUT_S": 0.1,
        }
    ):
        WebhookCallback().on_model_call(event)


def test_the_shipped_callbacks_are_registered():
    assert {"structlog", "prometheus", "webhook"} <= set(cb.callback_registry.names())


def test_the_model_call_metrics_are_separate_from_the_judgment_ones():
    from gradellm.observability.builtin import PrometheusCallback

    event = cb.ModelCallEvent(call=make_call(), outcome=cb.OK, completion=make_completion())
    before = _counter("gradellm_judge_cost_usd_total")

    PrometheusCallback().on_model_call(event)

    assert _counter("gradellm_judge_cost_usd_total") == before
    assert _counter("gradellm_model_call_cost_usd_total") > before


def _counter(name: str, judge: str = "or-liquid-free") -> float:
    from prometheus_client import REGISTRY

    return REGISTRY.get_sample_value(name, {"judge": judge}) or 0.0


def test_a_cache_hit_adds_nothing_to_the_cost_counter():
    from gradellm.observability.builtin import PrometheusCallback

    replayed = make_completion(from_cache=True, cost_usd=Decimal("0"), tokens_used=0)
    event = cb.ModelCallEvent(call=make_call(), outcome=cb.CACHE_HIT, completion=replayed)
    before = _counter("gradellm_model_call_cost_usd_total")

    PrometheusCallback().on_model_call(event)

    assert _counter("gradellm_model_call_cost_usd_total") == before


def test_an_unknown_callback_name_is_skipped_rather_than_raising():
    with override_settings(GRADELLM={"MODEL_CALL_CALLBACKS": ["structlog", "nope"]}):
        names = [callback.name for callback in cb.active_callbacks()]

    assert names == ["structlog"]


def test_the_pipeline_returns_the_completion_the_invoker_produced():
    produced = make_completion()

    result = complete(make_call(tenant_slug=""), lambda: produced)

    assert result is produced
    assert result.from_cache is False
