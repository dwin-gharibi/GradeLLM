from __future__ import annotations

import socket
import subprocess
import sys
import urllib.request

import pytest
from django.conf import settings

from gradellm.observability import metrics, worker


@pytest.fixture(autouse=True)
def _stop_exporter():
    yield
    worker.stop()


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_exporter_serves_the_pipeline_metrics():
    port = worker.start(_free_port())
    assert port is not None

    metrics.runs_total.labels(status="succeeded").inc()
    body = urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5).read()
    text = body.decode()

    assert "gradellm_runs_total" in text
    assert "gradellm_judge_cost_usd_total" in text
    assert "gradellm_evidence_written_total" in text


def test_queue_depth_is_sampled_on_scrape(monkeypatch):
    seen: list[int] = []

    def _sample():
        seen.append(1)
        return {"evaluation": 7}

    monkeypatch.setattr(metrics, "observe_queue_depths", _sample)
    port = worker.start(_free_port())
    assert port is not None

    urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5).read()
    urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5).read()

    assert len(seen) == 2, "queue depth was not resampled on the second scrape"


def test_worker_listener_counts_calls_from_child_processes(tmp_path, monkeypatch):
    monkeypatch.setenv("PROMETHEUS_MULTIPROC_DIR", str(tmp_path))
    subprocess.run(
        [
            sys.executable,
            "-c",
            "from prometheus_client import Counter; Counter('child_calls', 'calls').inc(3)",
        ],
        check=True,
    )
    port = worker.start(_free_port())
    body = urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5).read()
    assert b"child_calls_total 3.0" in body


def test_a_taken_port_disables_metrics_rather_than_the_worker(caplog):
    port = _free_port()
    with socket.socket() as taken:
        taken.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        taken.bind(("127.0.0.1", port))
        taken.listen(1)
        assert worker.start(port) is None


def test_it_can_be_switched_off(monkeypatch):
    monkeypatch.setenv("GRADELLM_WORKER_METRICS", "0")
    assert worker.start(_free_port()) is None


def test_queue_names_come_from_settings():
    routed = {route["queue"] for route in settings.CELERY_TASK_ROUTES.values()}
    routed.add(settings.CELERY_TASK_DEFAULT_QUEUE)
    assert routed <= set(settings.CELERY_QUEUES_IN_USE)
