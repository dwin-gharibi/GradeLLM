from __future__ import annotations

import pytest
from django.core.cache import cache

from gradellm.configuration import resolution
from gradellm.configuration.models import ConfigurationVersion
from gradellm.configuration.resolution import invalidate, resolve_config

pytestmark = pytest.mark.django_db


def _set_runs_per_minute(tenant, value: int) -> None:
    ConfigurationVersion.objects.filter(tenant=tenant).update(is_active=False)
    ConfigurationVersion.objects.create(
        tenant=tenant,
        version=ConfigurationVersion.objects.filter(tenant=tenant).count() + 1,
        payload={"quotas": {"runs_per_minute": value}},
        is_active=True,
    )
    invalidate(tenant)


def test_a_saved_change_is_visible_immediately(tenant):
    _set_runs_per_minute(tenant, 11)
    assert resolve_config(tenant).quotas.runs_per_minute == 11

    _set_runs_per_minute(tenant, 22)
    assert resolve_config(tenant).quotas.runs_per_minute == 22


def test_the_generation_counter_does_not_expire(tenant):
    _set_runs_per_minute(tenant, 33)
    resolve_config(tenant)

    key = f"{resolution._GENERATION_PREFIX}:{tenant.id}"
    assert cache.get(key) is not None

    _set_runs_per_minute(tenant, 44)
    assert resolve_config(tenant).quotas.runs_per_minute == 44


def test_losing_the_counter_does_not_resurrect_an_old_payload(tenant):
    _set_runs_per_minute(tenant, 5)
    cache.delete(f"{resolution._GENERATION_PREFIX}:{tenant.id}")
    assert resolve_config(tenant).quotas.runs_per_minute == 5

    for value in (6, 7, 8):
        _set_runs_per_minute(tenant, value)
        resolve_config(tenant)

    cache.delete(f"{resolution._GENERATION_PREFIX}:{tenant.id}")

    assert resolve_config(tenant).quotas.runs_per_minute == 8


def test_a_missing_cache_is_slower_rather_than_wrong(tenant, monkeypatch):
    _set_runs_per_minute(tenant, 19)

    def explode(*args, **kwargs):
        raise RuntimeError("redis is down")

    monkeypatch.setattr(resolution.cache, "get", explode)
    monkeypatch.setattr(resolution.cache, "set", explode)
    monkeypatch.setattr(resolution.cache, "add", explode)

    assert resolve_config(tenant).quotas.runs_per_minute == 19


def test_shared_redis_cache_respects_different_worker_pool_defaults(tenant, settings):
    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "none",
        "DEFAULT_JUDGES": ["heuristic"],
    }
    assert resolve_config(tenant).sandbox.provider == "none"
    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "docker",
        "DEFAULT_JUDGES": ["litellm"],
    }
    worker = resolve_config(tenant)
    assert worker.sandbox.provider == "docker"
    assert worker.judges.panel == ["litellm"]


def test_losing_flag_generation_cannot_restore_a_previous_choice(tenant):
    from gradellm.configuration import flags

    key = "governance.auto-release"
    cache.set(flags._GENERATION_KEY, 1)
    previous = flags.is_enabled(key, tenant)
    flags.set_tenant_override(key, tenant, enabled=not previous)
    assert flags.is_enabled(key, tenant) is not previous
    cache.delete(flags._GENERATION_KEY)
    assert flags.is_enabled(key, tenant) is not previous
    flags.set_tenant_override(key, tenant, enabled=previous)
    assert flags.is_enabled(key, tenant) is previous
