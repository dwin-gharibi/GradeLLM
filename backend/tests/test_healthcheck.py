from __future__ import annotations

import pytest

from gradellm.core import healthcheck


class _Control:
    def __init__(self, replies=None, error=None):
        self._replies = replies
        self._error = error

    def ping(self, timeout=None):
        if self._error:
            raise self._error
        return self._replies


@pytest.fixture
def fake_app(monkeypatch):
    import config.celery

    def install(replies=None, error=None):
        monkeypatch.setattr(config.celery.app, "control", _Control(replies, error))

    return install


def test_a_responding_worker_is_healthy(monkeypatch, fake_app):
    monkeypatch.delenv("HOSTNAME", raising=False)
    fake_app(replies=[{"celery@worker-1": {"ok": "pong"}}])

    ok, detail = healthcheck.check_worker(timeout=0.1)

    assert ok
    assert "1 worker(s) answered" in detail


def test_silence_is_a_failure(monkeypatch, fake_app):
    monkeypatch.delenv("HOSTNAME", raising=False)
    fake_app(replies=[])

    ok, detail = healthcheck.check_worker(timeout=0.1)

    assert not ok
    assert "no worker answered" in detail


def test_a_sibling_answering_does_not_keep_this_pod_alive(monkeypatch, fake_app):
    monkeypatch.setenv("HOSTNAME", "worker-judge-7")
    fake_app(replies=[{"celery@worker-judge-2": {"ok": "pong"}}])

    ok, detail = healthcheck.check_worker(timeout=0.1)

    assert not ok
    assert "worker-judge-7 did not answer" in detail


def test_this_pod_answering_is_healthy(monkeypatch, fake_app):
    monkeypatch.setenv("HOSTNAME", "worker-judge-7")
    fake_app(replies=[{"celery@worker-judge-7": {"ok": "pong"}}])

    ok, _ = healthcheck.check_worker(timeout=0.1)

    assert ok


def test_an_unreachable_broker_is_reported_not_raised(monkeypatch, fake_app):
    monkeypatch.delenv("HOSTNAME", raising=False)
    fake_app(error=OSError("connection refused"))

    ok, detail = healthcheck.check_worker(timeout=0.1)

    assert not ok
    assert "control channel unreachable" in detail


def test_the_cli_exit_code_is_what_kubernetes_reads(monkeypatch, fake_app):
    monkeypatch.delenv("HOSTNAME", raising=False)
    fake_app(replies=[{"celery@w": {}}])
    assert healthcheck.main(["worker"]) == 0

    fake_app(replies=[])
    assert healthcheck.main(["worker"]) == 1

    assert healthcheck.main(["nonsense"]) == 2
