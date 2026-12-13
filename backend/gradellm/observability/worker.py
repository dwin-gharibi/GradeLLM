from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

from prometheus_client import REGISTRY, CollectorRegistry, multiprocess, start_http_server
from prometheus_client.registry import Collector

log = logging.getLogger(__name__)

DEFAULT_PORT = 9100

_started = threading.Event()
_server = None
_collector = None
_registry = None


class QueueDepthCollector(Collector):
    def describe(self):
        return iter(())

    def collect(self):
        from gradellm.observability import metrics

        try:
            metrics.observe_queue_depths()
        except Exception:  # pragma: no cover
            log.debug("queue depth sampling failed", exc_info=True)
        return iter(())


def start(port: int | None = None, *, quiet: bool = False) -> int | None:
    if _started.is_set():
        return None

    if os.environ.get("GRADELLM_WORKER_METRICS", "1") in {"0", "false", "no"}:
        return None

    port = port or int(os.environ.get("GRADELLM_WORKER_METRICS_PORT", DEFAULT_PORT))

    global _server, _collector, _registry
    shared_dir = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    registry = CollectorRegistry() if shared_dir else REGISTRY
    collector = QueueDepthCollector()
    registry.register(collector)
    if shared_dir:
        multiprocess.MultiProcessCollector(registry)
    try:
        _server, _ = start_http_server(port, registry=registry)
    except OSError as exc:
        registry.unregister(collector)
        log.log(
            logging.DEBUG if quiet else logging.WARNING,
            "worker metrics not started on port %s: %s",
            port,
            exc,
        )
        return None

    _registry, _collector = registry, collector

    _started.set()
    log.info("worker metrics on :%s/metrics", port)
    return port


def stop() -> None:
    global _server, _collector, _registry
    if _server is not None:
        _server.shutdown()
        _server = None
    if _registry is not None:
        _registry.unregister(_collector)
        _registry, _collector = None, None
    _started.clear()


def _install_heartbeat(path: Path) -> None:
    from celery.signals import heartbeat_sent, worker_init, worker_ready, worker_shutdown

    ready = threading.Event()

    @worker_init.connect(weak=False)
    @worker_shutdown.connect(weak=False)
    def clear(**_kwargs):
        ready.clear()
        path.unlink(missing_ok=True)

    @worker_ready.connect(weak=False)
    def mark_ready(**_kwargs):
        ready.set()
        path.touch()

    @heartbeat_sent.connect(weak=False)
    def heartbeat(**_kwargs):
        if ready.is_set():
            path.touch()


def install() -> None:
    from celery.signals import (
        worker_process_init,
        worker_process_shutdown,
        worker_ready,
        worker_shutdown,
    )

    if path := os.environ.get("GRADELLM_WORKER_HEARTBEAT_FILE"):
        _install_heartbeat(Path(path))

    @worker_ready.connect(weak=False)
    def _on_ready(**_kwargs):  # pragma: no cover
        start()

    @worker_process_init.connect(weak=False)
    def _on_child(**_kwargs):  # pragma: no cover
        if os.environ.get("PROMETHEUS_MULTIPROC_DIR") or os.environ.get(
            "GRADELLM_WORKER_METRICS", "1"
        ) in {"0", "false", "no"}:
            return
        base = int(os.environ.get("GRADELLM_WORKER_METRICS_PORT", DEFAULT_PORT))
        for offset in range(1, 33):
            if start(base + offset, quiet=True) is not None:
                return
        log.warning("worker metrics disabled: no free port near %s", base)

    @worker_process_shutdown.connect(weak=False)
    def _child_stopped(pid=None, **_kwargs):  # pragma: no cover
        if pid and os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
            multiprocess.mark_process_dead(pid)

    @worker_shutdown.connect(weak=False)
    def _on_shutdown(**_kwargs):  # pragma: no cover
        stop()
