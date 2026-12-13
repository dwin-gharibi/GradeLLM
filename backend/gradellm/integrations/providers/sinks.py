from __future__ import annotations

from dataclasses import dataclass, field

import httpx
import structlog

from gradellm.integrations.base import (
    BaseConnector,
    DeliveryResult,
    register_connector,
)
from gradellm.integrations.providers.delivery import (
    CircuitBreaker,
    Outcome,
    RetryPolicy,
    deliver_with_retry,
    outcome_from_response,
)

logger = structlog.get_logger(__name__)

HTTP_TIMEOUT = httpx.Timeout(20.0, connect=8.0)

SLACK_API = "https://slack.com/api"
DISCORD_API = "https://discord.com/api/v10"

ACCENTS = ("good", "warn", "bad")

SLACK_RETRYABLE_ERRORS = frozenset(
    {"ratelimited", "rate_limited", "service_unavailable", "internal_error", "fatal_error"}
)


@dataclass(slots=True)
class Notification:
    event: str
    title: str
    accent: str = "good"
    facts: list[tuple[str, str]] = field(default_factory=list)
    body: str = ""
    url: str = ""
    run_id: str = ""

    @property
    def fallback(self) -> str:
        summary = ", ".join(f"{name} {value}" for name, value in self.facts[:3])
        return f"{self.title}{' — ' + summary if summary else ''}"


def build_notification(event: str, payload: dict) -> Notification:
    points = payload.get("points")
    max_points = payload.get("max_points")
    facts: list[tuple[str, str]] = []

    if points is not None and max_points:
        facts.append(
            (
                "Score",
                f"{float(points):.1f}/{float(max_points):.0f} "
                f"({float(points) / float(max_points):.0%})",
            )
        )
    elif points is not None:
        facts.append(("Points", f"{float(points):.1f}"))
    if payload.get("letter"):
        facts.append(("Grade", str(payload["letter"])))
    if payload.get("confidence") is not None:
        facts.append(("Confidence", f"{float(payload['confidence']):.0%}"))
    if "passed" in payload:
        facts.append(("Outcome", "Passed" if payload["passed"] else "Not passed"))
    if payload.get("learner"):
        facts.append(("Learner", str(payload["learner"])))
    if payload.get("assignment"):
        facts.append(("Assignment", str(payload["assignment"])))

    titles = {
        "grade.released": "Grade released",
        "run.needs_review": "Held for human review",
        "run.completed": "Evaluation finished",
        "submission.received": "Submission received",
    }
    accents = {"run.needs_review": "warn", "grade.released": "good"}
    accent = accents.get(event, "good")
    if event == "run.completed" and payload.get("passed") is False:
        accent = "bad"

    body = str(payload.get("summary") or "")
    reasons = [str(reason) for reason in payload.get("reasons") or []][:5]
    if reasons:
        body = "\n".join(f"• {reason}" for reason in reasons) + ("\n\n" + body if body else "")

    return Notification(
        event=event,
        title=titles.get(event, event),
        accent=accent,
        facts=facts,
        body=body,
        url=str(payload.get("report_url") or ""),
        run_id=str(payload.get("run_id") or ""),
    )


def _post(url: str, *, json_body: dict, headers: dict | None = None) -> httpx.Response:
    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        return client.post(url, json=json_body, headers=headers or {})


@register_connector
class SlackBlockKitConnector(BaseConnector):
    name = "slack_blocks"
    title = "Slack (Block Kit)"
    version = "1.0.0"
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released", "submission.received")
    required_config = ("channel",)
    secret_config = ("bot_token",)

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        token = (connection.credentials or {}).get("bot_token", "")
        if not token:
            return DeliveryResult(delivered=False, detail="no bot token configured")

        notification = build_notification(event, payload)
        body: dict = {
            "channel": (connection.config or {})["channel"],
            "text": notification.fallback[:3000],
            "blocks": slack_blocks(notification),
            "unfurl_links": False,
        }

        thread_key = notification.run_id
        threads = (connection.sync_state or {}).get("threads") or {}
        if thread_key and threads.get(thread_key):
            body["thread_ts"] = threads[thread_key]

        outcome = deliver_with_retry(
            lambda _attempt: _slack_outcome(
                _post(
                    f"{SLACK_API}/chat.postMessage",
                    json_body=body,
                    headers={"Authorization": f"Bearer {token}"},
                )
            ),
            policy=RetryPolicy.from_config(connection.config or {}),
            breaker=CircuitBreaker.for_connection(connection),
            label="slack_blocks",
        )
        if not outcome.ok:
            return DeliveryResult(delivered=False, detail=outcome.detail)

        if thread_key and not body.get("thread_ts") and outcome.external_id:
            kept = dict(list(threads.items())[-499:])
            kept[thread_key] = outcome.external_id
            connection.sync_state = {**(connection.sync_state or {}), "threads": kept}
            connection.save(update_fields=["sync_state", "updated_at"])

        return DeliveryResult(delivered=True, external_id=outcome.external_id)


def _slack_outcome(response: httpx.Response) -> Outcome:
    if response.status_code == 429 or response.status_code >= 500:
        return outcome_from_response(response)
    try:
        body = response.json()
    except ValueError:
        return outcome_from_response(response, ok=False)

    if body.get("ok"):
        return Outcome(
            ok=True, external_id=str(body.get("ts", "")), status=response.status_code
        )
    error = str(body.get("error", "unknown_error"))
    return Outcome(
        ok=False,
        detail=error,
        status=response.status_code,
        retryable=error in SLACK_RETRYABLE_ERRORS,
    )


def slack_blocks(notification: Notification) -> list[dict]:
    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": notification.title[:150], "emoji": False},
        }
    ]
    if notification.facts:
        blocks.append(
            {
                "type": "section",
                "fields": [
                    {"type": "mrkdwn", "text": f"*{name}*\n{value}"[:2000]}
                    for name, value in notification.facts[:10]
                ],
            }
        )
    if notification.body:
        blocks.append(
            {
                "type": "section",
                "text": {"type": "mrkdwn", "text": notification.body[:2900]},
            }
        )
    if notification.url:
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Open report"},
                        "url": notification.url,
                        "style": "primary" if notification.accent == "good" else "danger",
                    }
                ],
            }
        )
    if notification.run_id:
        blocks.append(
            {
                "type": "context",
                "elements": [{"type": "mrkdwn", "text": f"Run `{notification.run_id}`"}],
            }
        )
    return blocks[:50]


@register_connector
class DiscordBotConnector(BaseConnector):
    name = "discord_bot"
    title = "Discord (bot)"
    version = "1.0.0"
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released", "submission.received")
    required_config = ("channel_id",)
    secret_config = ("bot_token",)

    COLOURS = {"good": 0x2EB67D, "warn": 0xECB22E, "bad": 0xE01E5A}

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        token = (connection.credentials or {}).get("bot_token", "")
        if not token:
            return DeliveryResult(delivered=False, detail="no bot token configured")

        channel = (connection.config or {})["channel_id"]
        notification = build_notification(event, payload)
        body = {
            "embeds": [self.embed(notification)],
            "allowed_mentions": {"parse": []},
        }

        outcome = deliver_with_retry(
            lambda _attempt: _discord_outcome(
                _post(
                    f"{DISCORD_API}/channels/{channel}/messages",
                    json_body=body,
                    headers={
                        "Authorization": f"Bot {token}",
                        "User-Agent": "GradeLLM (https://gradellm.invalid, 1.0)",
                    },
                )
            ),
            policy=RetryPolicy.from_config(connection.config or {}),
            breaker=CircuitBreaker.for_connection(connection),
            label="discord_bot",
        )
        if not outcome.ok:
            return DeliveryResult(delivered=False, detail=outcome.detail)
        return DeliveryResult(delivered=True, external_id=outcome.external_id)

    def embed(self, notification: Notification) -> dict:
        embed: dict = {
            "title": notification.title[:256],
            "color": self.COLOURS.get(notification.accent, self.COLOURS["good"]),
            "fields": [
                {"name": name[:256], "value": value[:1024], "inline": True}
                for name, value in notification.facts[:25]
            ],
        }
        if notification.body:
            embed["description"] = notification.body[:4096]
        if notification.url:
            embed["url"] = notification.url
        if notification.run_id:
            embed["footer"] = {"text": f"Run {notification.run_id}"[:2048]}
        return embed


def _discord_outcome(response: httpx.Response) -> Outcome:
    if response.status_code < 400:
        try:
            message_id = str(response.json().get("id", ""))
        except ValueError:
            message_id = ""
        return Outcome(ok=True, external_id=message_id, status=response.status_code)

    try:
        body = response.json()
    except ValueError:
        body = {}
    retry_after = body.get("retry_after")
    outcome = outcome_from_response(response)
    if retry_after is not None:
        outcome.retry_after = min(float(retry_after), 30.0)
        outcome.retryable = True
    if body.get("message"):
        outcome.detail = f"{body.get('code', '')} {body['message']}".strip()[:500]
    return outcome


@register_connector
class TeamsAdaptiveCardConnector(BaseConnector):
    name = "teams_adaptive"
    title = "Microsoft Teams (Adaptive Card)"
    version = "1.0.0"
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released", "submission.received")
    required_config = ()
    secret_config = ("webhook_url",)

    COLOURS = {"good": "Good", "warn": "Warning", "bad": "Attention"}

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        url = (connection.credentials or {}).get("webhook_url", "")
        if not url:
            return DeliveryResult(delivered=False, detail="no webhook url configured")

        notification = build_notification(event, payload)
        outcome = deliver_with_retry(
            lambda _attempt: outcome_from_response(
                _post(url, json_body=self.envelope(notification))
            ),
            policy=RetryPolicy.from_config(connection.config or {}),
            breaker=CircuitBreaker.for_connection(connection),
            label="teams_adaptive",
        )
        if not outcome.ok:
            return DeliveryResult(delivered=False, detail=outcome.detail)
        return DeliveryResult(delivered=True)

    def envelope(self, notification: Notification) -> dict:
        return {
            "type": "message",
            "attachments": [
                {
                    "contentType": "application/vnd.microsoft.card.adaptive",
                    "contentUrl": None,
                    "content": self.card(notification),
                }
            ],
        }

    def card(self, notification: Notification) -> dict:
        body: list[dict] = [
            {
                "type": "TextBlock",
                "text": notification.title,
                "weight": "Bolder",
                "size": "Medium",
                "color": self.COLOURS.get(notification.accent, "Default"),
                "wrap": True,
            }
        ]
        if notification.facts:
            body.append(
                {
                    "type": "FactSet",
                    "facts": [
                        {"title": name, "value": value}
                        for name, value in notification.facts[:12]
                    ],
                }
            )
        if notification.body:
            body.append({"type": "TextBlock", "text": notification.body[:4000], "wrap": True})
        if notification.run_id:
            body.append(
                {
                    "type": "TextBlock",
                    "text": f"Run {notification.run_id}",
                    "isSubtle": True,
                    "spacing": "Small",
                    "wrap": True,
                }
            )

        card: dict = {
            "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "type": "AdaptiveCard",
            "version": "1.5",
            "body": body,
        }
        if notification.url:
            card["actions"] = [
                {"type": "Action.OpenUrl", "title": "Open report", "url": notification.url}
            ]
        return card


__all__ = [
    "ACCENTS",
    "DiscordBotConnector",
    "Notification",
    "SlackBlockKitConnector",
    "TeamsAdaptiveCardConnector",
    "build_notification",
    "slack_blocks",
]
