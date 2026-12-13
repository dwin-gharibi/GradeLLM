from __future__ import annotations

import json
import time
from urllib.parse import quote

from gradellm.integrations.catalogue import (
    ApiSink,
    FormSink,
    WebhookSink,
    detail_lines,
    headline,
)


def _message(event, payload):
    return "\n".join([headline(event, payload), *detail_lines(payload)])[:900]


def _event(event, payload):
    return {"source": "gradellm", "event": event, "data": payload}


def _bearer(connection):
    return {"Authorization": f"Bearer {connection.credentials['token']}"}


def _endpoint(connection):
    return connection.config["endpoint_url"]


def _loki(event, payload, connection):
    return {
        "streams": [
            {
                "stream": {"service_name": "gradellm", "event": event},
                "values": [[str(time.time_ns()), json.dumps(payload, ensure_ascii=False)]],
            }
        ]
    }


def _logs(event, payload, connection):
    return [
        {
            "timestamp": time.time_ns() // 1_000_000,
            "message": headline(event, payload),
            "attributes": {
                "service.name": "gradellm",
                "event": event,
                "payload": json.dumps(payload, ensure_ascii=False),
            },
        }
    ]


def _axiom_url(connection):
    dataset = quote(str(connection.config["dataset"]), safe="")
    return f"https://api.axiom.co/v1/datasets/{dataset}/ingest"


EXTENSION_SPECS = [
    WebhookSink(
        "lark",
        "Lark",
        lambda e, p: {"msg_type": "text", "content": {"text": _message(e, p)}},
        receipt=("code", 0),
    ),
    WebhookSink(
        "dingtalk",
        "DingTalk",
        lambda e, p: {"msgtype": "text", "text": {"content": _message(e, p)}},
        receipt=("errcode", 0),
    ),
    WebhookSink(
        "wecom",
        "WeCom",
        lambda e, p: {"msgtype": "text", "text": {"content": _message(e, p)[:600]}},
        receipt=("errcode", 0),
    ),
    WebhookSink("zoho_cliq", "Zoho Cliq", lambda e, p: {"text": _message(e, p)}),
    FormSink(
        "pushover",
        "Pushover",
        endpoint=lambda c: "https://api.pushover.net/1/messages.json",
        form=lambda e, p, c: {
            "token": c.credentials["app_token"],
            "user": c.credentials["user_key"],
            "title": "GradeLLM",
            "message": _message(e, p),
        },
        secret_config=("app_token", "user_key"),
        receipt=("status", 1),
    ),
    ApiSink(
        "pushbullet",
        "Pushbullet",
        endpoint=lambda c: "https://api.pushbullet.com/v2/pushes",
        body=lambda e, p, c: {"type": "note", "title": "GradeLLM", "body": _message(e, p)},
        auth=lambda c: {"Access-Token": c.credentials["token"]},
        secret_config=("token",),
    ),
    ApiSink(
        "todoist",
        "Todoist",
        endpoint=lambda c: "https://api.todoist.com/api/v1/tasks",
        body=lambda e, p, c: {
            "content": headline(e, p)[:240],
            "description": _message(e, p),
            "project_id": str(c.config["project_id"]),
            "priority": 4 if e == "run.needs_review" else 1,
        },
        auth=_bearer,
        required_config=("project_id",),
        secret_config=("token",),
    ),
    ApiSink(
        "loki",
        "Grafana Loki",
        endpoint=_endpoint,
        body=_loki,
        auth=_bearer,
        required_config=("endpoint_url",),
        secret_config=("token",),
    ),
    ApiSink(
        "splunk_hec",
        "Splunk HEC",
        endpoint=_endpoint,
        body=lambda e, p, c: {
            "source": "gradellm",
            "sourcetype": "_json",
            "event": _event(e, p),
        },
        auth=lambda c: {"Authorization": f"Splunk {c.credentials['token']}"},
        required_config=("endpoint_url",),
        secret_config=("token",),
        receipt=("code", 0),
    ),
    ApiSink(
        "new_relic_logs",
        "New Relic Logs",
        endpoint=_endpoint,
        body=_logs,
        auth=lambda c: {"Api-Key": c.credentials["license_key"]},
        required_config=("endpoint_url",),
        secret_config=("license_key",),
    ),
    ApiSink(
        "axiom",
        "Axiom",
        endpoint=_axiom_url,
        body=lambda e, p, c: [_event(e, p)],
        auth=_bearer,
        required_config=("dataset",),
        secret_config=("token",),
        receipt=("failed", 0),
    ),
    ApiSink(
        "windmill",
        "Windmill",
        endpoint=_endpoint,
        body=lambda e, p, c: _event(e, p),
        auth=_bearer,
        required_config=("endpoint_url",),
        secret_config=("token",),
    ),
    WebhookSink("activepieces", "Activepieces", _event),
    WebhookSink("node_red", "Node-RED", _event),
    WebhookSink("pabbly", "Pabbly Connect", _event),
    WebhookSink("tines", "Tines", _event),
]
