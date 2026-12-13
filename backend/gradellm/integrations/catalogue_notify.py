from __future__ import annotations

import base64
from uuid import uuid4

from gradellm.integrations.base import submission_delivery_id
from gradellm.integrations.catalogue import (
    ApiSink,
    FormSink,
    WebhookSink,
    detail_lines,
    headline,
    install,
)


def _plain_text(event: str, payload: dict) -> dict:
    return {"text": f"{headline(event, payload)}\n" + "\n".join(detail_lines(payload))}


def _slack_shaped(event: str, payload: dict) -> dict:
    return {
        "text": headline(event, payload),
        "attachments": [
            {
                "color": "#e01e5a" if event == "run.needs_review" else "#2eb67d",
                "fields": [
                    {"title": key, "value": str(value)[:200], "short": True}
                    for key, value in list(payload.items())[:8]
                    if not isinstance(value, list | dict)
                ],
            }
        ],
    }


def _discord_shaped(event: str, payload: dict) -> dict:
    return {
        "content": headline(event, payload),
        "embeds": [
            {
                "title": event,
                "color": 0xE01E5A if event == "run.needs_review" else 0x2EB67D,
                "fields": [
                    {"name": key, "value": str(value)[:1000], "inline": True}
                    for key, value in list(payload.items())[:10]
                    if not isinstance(value, list | dict)
                ],
            }
        ],
    }


def _teams_card(event: str, payload: dict) -> dict:
    return {
        "@type": "MessageCard",
        "@context": "https://schema.org/extensions",
        "themeColor": "E01E5A" if event == "run.needs_review" else "2EB67D",
        "summary": headline(event, payload),
        "sections": [
            {
                "activityTitle": headline(event, payload),
                "facts": [
                    {"name": key, "value": str(value)[:200]}
                    for key, value in list(payload.items())[:10]
                    if not isinstance(value, list | dict)
                ],
            }
        ],
    }


def _google_chat(event: str, payload: dict) -> dict:
    return {"text": f"*{headline(event, payload)}*\n" + "\n".join(detail_lines(payload))}


def _markdown_body(event: str, payload: dict) -> dict:
    return {
        "markdown": f"**{headline(event, payload)}**\n\n"
        + "\n".join(f"- {line}" for line in detail_lines(payload))
    }


def _pagerduty(event: str, payload: dict, connection) -> dict:
    return {
        "routing_key": connection.credentials["routing_key"],
        "event_action": "trigger",
        "dedup_key": str(payload.get("run_id", "")) or None,
        "payload": {
            "summary": headline(event, payload),
            "severity": "warning" if event == "run.needs_review" else "info",
            "source": connection.config.get("source", "gradellm"),
            "custom_details": payload,
        },
    }


def _opsgenie(event: str, payload: dict, connection) -> dict:
    return {
        "message": headline(event, payload),
        "alias": str(payload.get("run_id", "")),
        "priority": "P3" if event == "run.needs_review" else "P5",
        "details": {
            k: str(v)[:200] for k, v in payload.items() if not isinstance(v, list | dict)
        },
    }


NOTIFY_SPECS = [
    ApiSink(
        "ntfy",
        "ntfy",
        endpoint=lambda c: c.config["endpoint_url"],
        body=lambda event, payload, c: {
            "topic": c.config["topic"],
            "title": headline(event, payload),
            "message": "\n".join(detail_lines(payload)) or event,
            "priority": 4 if event == "run.needs_review" else 3,
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['token']}"},
        required_config=("endpoint_url", "topic"),
        secret_config=("token",),
    ),
    ApiSink(
        "gotify",
        "Gotify",
        endpoint=lambda c: c.config["endpoint_url"].rstrip("/") + "/message",
        body=lambda event, payload, c: {
            "title": headline(event, payload),
            "message": "\n".join(detail_lines(payload)) or event,
            "priority": 7 if event == "run.needs_review" else 4,
        },
        auth=lambda c: {"X-Gotify-Key": c.credentials["token"]},
        required_config=("endpoint_url",),
        secret_config=("token",),
    ),
    ApiSink(
        "cloudevents",
        "CloudEvents 1.0",
        endpoint=lambda c: c.config["endpoint_url"],
        body=lambda event, payload, c: {
            "specversion": "1.0",
            "id": str(submission_delivery_id(c, event, payload) or uuid4()),
            "type": f"org.gradellm.{event}",
            "source": f"/gradellm/tenants/{c.tenant_id}",
            "datacontenttype": "application/json",
            "data": payload,
        },
        auth=lambda c: {
            "Content-Type": "application/cloudevents+json",
            "Authorization": f"Bearer {c.credentials['token']}",
        },
        required_config=("endpoint_url",),
        secret_config=("token",),
    ),
    WebhookSink("mattermost", "Mattermost", _slack_shaped),
    WebhookSink("rocketchat", "Rocket.Chat", _slack_shaped),
    WebhookSink("zulip", "Zulip", _slack_shaped),
    WebhookSink("slack_webhook", "Slack (incoming webhook)", _slack_shaped),
    WebhookSink("discord_webhook", "Discord (channel webhook)", _discord_shaped),
    WebhookSink("teams_webhook", "Microsoft Teams (connector)", _teams_card),
    WebhookSink("google_chat", "Google Chat", _google_chat),
    WebhookSink("webex", "Webex", _markdown_body),
    WebhookSink("flock", "Flock", _plain_text),
    WebhookSink("chanty", "Chanty", _plain_text),
    WebhookSink("ryver", "Ryver", _plain_text),
    WebhookSink("twist", "Twist", _plain_text),
    WebhookSink("gitter", "Gitter", _plain_text),
    WebhookSink("basecamp_campfire", "Basecamp Campfire", _plain_text),
    WebhookSink("bale", "Bale", _plain_text),
    WebhookSink("eitaa", "Eitaa", _plain_text),
    WebhookSink("soroush", "Soroush", _plain_text),
    ApiSink(
        "pagerduty",
        "PagerDuty",
        endpoint=lambda c: "https://events.pagerduty.com/v2/enqueue",
        body=_pagerduty,
        auth=lambda c: {},
        secret_config=("routing_key",),
        events=("run.needs_review",),
    ),
    ApiSink(
        "opsgenie",
        "Opsgenie",
        endpoint=lambda c: "https://api.opsgenie.com/v2/alerts",
        body=_opsgenie,
        auth=lambda c: {"Authorization": f"GenieKey {c.credentials['api_key']}"},
        secret_config=("api_key",),
        events=("run.needs_review",),
    ),
    WebhookSink("squadcast", "Squadcast", _plain_text),
    WebhookSink("betterstack", "Better Stack", _plain_text),
    WebhookSink("victorops", "Splunk On-Call", _plain_text),
    ApiSink(
        "datadog",
        "Datadog events",
        endpoint=lambda c: (
            f"https://api.{c.config.get('site', 'datadoghq.com')}/api/v1/events"
        ),
        body=lambda event, payload, c: {
            "title": headline(event, payload),
            "text": "\n".join(detail_lines(payload)),
            "alert_type": "warning" if event == "run.needs_review" else "info",
            "tags": [f"gradellm:{event}"],
        },
        auth=lambda c: {"DD-API-KEY": c.credentials["api_key"]},
        secret_config=("api_key",),
    ),
    ApiSink(
        "sentry",
        "Sentry",
        endpoint=lambda c: c.config["dsn_ingest_url"],
        body=lambda event, payload, c: {
            "message": headline(event, payload),
            "level": "warning" if event == "run.needs_review" else "info",
            "extra": payload,
        },
        auth=lambda c: {"X-Sentry-Auth": f"Sentry sentry_key={c.credentials['public_key']}"},
        required_config=("dsn_ingest_url",),
        secret_config=("public_key",),
    ),
    ApiSink(
        "posthog",
        "PostHog",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/capture/",
        body=lambda event, payload, c: {
            "api_key": c.credentials["project_key"],
            "event": f"gradellm.{event}",
            "distinct_id": str(payload.get("learner_id") or "gradellm"),
            "properties": payload,
        },
        auth=lambda c: {},
        required_config=("base_url",),
        secret_config=("project_key",),
    ),
    ApiSink(
        "segment",
        "Segment",
        endpoint=lambda c: "https://api.segment.io/v1/track",
        body=lambda event, payload, c: {
            "event": f"gradellm.{event}",
            "userId": str(payload.get("learner_id") or "gradellm"),
            "properties": payload,
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['write_key']}"},
        secret_config=("write_key",),
    ),
    ApiSink(
        "mixpanel",
        "Mixpanel",
        endpoint=lambda c: "https://api.mixpanel.com/track",
        body=lambda event, payload, c: [
            {
                "event": f"gradellm.{event}",
                "properties": {
                    "token": c.credentials["project_token"],
                    "distinct_id": str(payload.get("learner_id") or "gradellm"),
                    **{k: v for k, v in payload.items() if not isinstance(v, list | dict)},
                },
            }
        ],
        auth=lambda c: {},
        secret_config=("project_token",),
    ),
    ApiSink(
        "amplitude",
        "Amplitude",
        endpoint=lambda c: "https://api2.amplitude.com/2/httpapi",
        body=lambda event, payload, c: {
            "api_key": c.credentials["api_key"],
            "events": [
                {
                    "user_id": str(payload.get("learner_id") or "gradellm"),
                    "event_type": f"gradellm.{event}",
                    "event_properties": payload,
                }
            ],
        },
        auth=lambda c: {},
        secret_config=("api_key",),
    ),
    WebhookSink("grafana", "Grafana webhook", _plain_text),
    WebhookSink("honeycomb", "Honeycomb marker", _plain_text),
    ApiSink(
        "sendgrid",
        "SendGrid",
        endpoint=lambda c: "https://api.sendgrid.com/v3/mail/send",
        body=lambda event, payload, c: {
            "personalizations": [{"to": [{"email": c.config["to"]}]}],
            "from": {"email": c.config["from"]},
            "subject": headline(event, payload),
            "content": [{"type": "text/plain", "value": "\n".join(detail_lines(payload))}],
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_key']}"},
        required_config=("to", "from"),
        secret_config=("api_key",),
    ),
    ApiSink(
        "postmark",
        "Postmark",
        endpoint=lambda c: "https://api.postmarkapp.com/email",
        body=lambda event, payload, c: {
            "From": c.config["from"],
            "To": c.config["to"],
            "Subject": headline(event, payload),
            "TextBody": "\n".join(detail_lines(payload)),
        },
        auth=lambda c: {"X-Postmark-Server-Token": c.credentials["server_token"]},
        required_config=("to", "from"),
        secret_config=("server_token",),
    ),
    ApiSink(
        "resend",
        "Resend",
        endpoint=lambda c: "https://api.resend.com/emails",
        body=lambda event, payload, c: {
            "from": c.config["from"],
            "to": [c.config["to"]],
            "subject": headline(event, payload),
            "text": "\n".join(detail_lines(payload)),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_key']}"},
        required_config=("to", "from"),
        secret_config=("api_key",),
    ),
    FormSink(
        "mailgun",
        "Mailgun",
        endpoint=lambda c: (f"https://api.mailgun.net/v3/{c.config['domain']}/messages"),
        form=lambda event, payload, c: {
            "from": c.config["from"],
            "to": c.config["to"],
            "subject": headline(event, payload),
            "text": "\n".join(detail_lines(payload)),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_key']}"},
        required_config=("domain", "to", "from"),
        secret_config=("api_key",),
    ),
    FormSink(
        "twilio",
        "Twilio SMS",
        endpoint=lambda c: (
            f"https://api.twilio.com/2010-04-01/Accounts/{c.config['account_sid']}/Messages.json"
        ),
        form=lambda event, payload, c: {
            "To": c.config["to"],
            "From": c.config["from"],
            "Body": headline(event, payload),
        },
        auth=lambda c: {
            "Authorization": "Basic "
            + base64.b64encode(
                f"{c.config['account_sid']}:{c.credentials['auth_token']}".encode()
            ).decode("ascii")
        },
        required_config=("account_sid", "to", "from"),
        secret_config=("auth_token",),
    ),
    FormSink(
        "vonage",
        "Vonage SMS",
        endpoint=lambda c: "https://rest.nexmo.com/sms/json",
        form=lambda event, payload, c: {
            "api_key": c.config["api_key"],
            "api_secret": c.credentials["api_secret"],
            "to": c.config["to"],
            "from": c.config.get("from", "GradeLLM"),
            "text": headline(event, payload),
        },
        required_config=("api_key", "to"),
        secret_config=("api_secret",),
    ),
    ApiSink(
        "kavenegar",
        "Kavenegar",
        endpoint=lambda c: (
            f"https://api.kavenegar.com/v1/{c.credentials['api_key']}/sms/send.json"
        ),
        body=lambda event, payload, c: {
            "receptor": c.config["to"],
            "message": headline(event, payload),
        },
        auth=lambda c: {},
        required_config=("to",),
        secret_config=("api_key",),
    ),
    ApiSink(
        "smsir",
        "SMS.ir",
        endpoint=lambda c: "https://api.sms.ir/v1/send/bulk",
        body=lambda event, payload, c: {
            "lineNumber": c.config["line_number"],
            "messageText": headline(event, payload),
            "mobiles": [c.config["to"]],
        },
        auth=lambda c: {"X-API-KEY": c.credentials["api_key"]},
        required_config=("line_number", "to"),
        secret_config=("api_key",),
    ),
    ApiSink(
        "ghasedak",
        "Ghasedak",
        endpoint=lambda c: "https://api.ghasedak.me/v2/sms/send/simple",
        body=lambda event, payload, c: {
            "receptor": c.config["to"],
            "linenumber": c.config.get("line_number", ""),
            "message": headline(event, payload),
        },
        auth=lambda c: {"apikey": c.credentials["api_key"]},
        required_config=("to",),
        secret_config=("api_key",),
    ),
]


def install_notify_connectors() -> list[str]:
    return install(NOTIFY_SPECS)


__all__ = ["NOTIFY_SPECS", "install_notify_connectors"]
