from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
import yaml
from prometheus_client import REGISTRY

from gradellm.observability import metrics  # noqa: F401

REPO = Path(__file__).resolve().parents[2]
ALERTS = REPO / "infra" / "observability" / "alerts.yaml"
DASHBOARD = REPO / "infra" / "observability" / "grafana" / "dashboards" / "gradellm.json"

_SUFFIXES = ("_bucket", "_sum", "_count", "_total", "_created")

_NAME = re.compile(r"\bgradellm_[a-z0-9_]+\b")


def exported_names() -> set[str]:
    names: set[str] = set()
    for metric in REGISTRY.collect():
        names.add(metric.name)
        for sample in metric.samples:
            names.add(sample.name)
    return names


def resolves(name: str, exported: set[str]) -> bool:
    if name in exported:
        return True
    for suffix in _SUFFIXES:
        if name.endswith(suffix) and name[: -len(suffix)] in exported:
            return True
    return False


def alert_expressions() -> list[tuple[str, str]]:
    rules = yaml.safe_load(ALERTS.read_text())
    return [
        (rule.get("alert", "?"), rule["expr"])
        for group in rules["groups"]
        for rule in group["rules"]
    ]


def dashboard_expressions() -> list[tuple[str, str]]:
    dashboard = json.loads(DASHBOARD.read_text())
    return [
        (panel.get("title", "?"), target["expr"])
        for panel in dashboard["panels"]
        for target in panel.get("targets", [])
        if target.get("expr")
    ]


@pytest.mark.parametrize("owner,expr", alert_expressions())
def test_every_alert_queries_a_metric_that_exists(owner, expr):
    exported = exported_names()
    missing = [name for name in _NAME.findall(expr) if not resolves(name, exported)]
    assert not missing, f"alert {owner!r} queries metrics nothing exports: {missing}"


@pytest.mark.parametrize("owner,expr", dashboard_expressions())
def test_every_panel_queries_a_metric_that_exists(owner, expr):
    exported = exported_names()
    missing = [name for name in _NAME.findall(expr) if not resolves(name, exported)]
    assert not missing, f"panel {owner!r} queries metrics nothing exports: {missing}"


def test_every_alert_carries_a_runbook():
    rules = yaml.safe_load(ALERTS.read_text())
    alerts = [rule for group in rules["groups"] for rule in group["rules"]]
    missing = [a["alert"] for a in alerts if not a.get("annotations", {}).get("runbook")]
    assert not missing, f"alerts with no runbook: {missing}"


def test_the_dashboard_panels_are_laid_out_without_overlapping():
    dashboard = json.loads(DASHBOARD.read_text())
    occupied: dict[tuple[int, int], str] = {}
    for panel in dashboard["panels"]:
        if panel["type"] == "row":
            continue
        pos = panel["gridPos"]
        for x in range(pos["x"], pos["x"] + pos["w"]):
            for y in range(pos["y"], pos["y"] + pos["h"]):
                clash = occupied.get((x, y))
                assert clash is None, f"{panel['title']!r} overlaps {clash!r} at ({x}, {y})"
                occupied[(x, y)] = panel["title"]
        assert pos["x"] + pos["w"] <= 24, f"{panel['title']!r} runs off the grid"


def test_prometheus_scrapes_the_api_where_the_api_answers():
    from django.urls import reverse

    served = reverse("metrics")
    scrape = yaml.safe_load((REPO / "infra/observability/prometheus.yml").read_text())
    jobs = {job["job_name"]: job for job in scrape["scrape_configs"]}

    assert jobs["gradellm-api"]["metrics_path"] == served, (
        f"prometheus scrapes {jobs['gradellm-api']['metrics_path']} and the api "
        f"serves {served}, so every api metric is a 404 and every panel and "
        "alert built on one is quietly empty"
    )


def test_the_chart_scrapes_the_api_and_workers_on_their_respective_routes():
    from django.urls import reverse

    from tests.test_deployment_contract import CHART, helm

    result = helm("template", "gradellm", str(CHART), "-f", str(CHART / "ci/full-values.yaml"))
    assert result.returncode == 0, result.stderr
    monitors = [
        doc["spec"]
        for doc in yaml.safe_load_all(result.stdout)
        if doc and doc["kind"] == "ServiceMonitor"
    ]
    routes = {
        m["selector"]["matchLabels"]["app.kubernetes.io/component"]: m["endpoints"][0]["path"]
        for m in monitors
    }
    assert routes == {"api": reverse("metrics"), "worker": "/metrics"}
