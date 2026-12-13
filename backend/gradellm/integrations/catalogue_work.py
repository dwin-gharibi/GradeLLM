from __future__ import annotations

from gradellm.integrations.catalogue import (
    ApiSink,
    WebhookSink,
    detail_lines,
    headline,
    install,
)

REVIEW_ONLY = ("run.needs_review",)


def _body_text(event: str, payload: dict) -> str:
    return f"{headline(event, payload)}\n\n" + "\n".join(
        f"- {line}" for line in detail_lines(payload, limit=12)
    )


WORK_SPECS = [
    ApiSink(
        "jira",
        "Jira",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/rest/api/3/issue",
        body=lambda event, payload, c: {
            "fields": {
                "project": {"key": c.config["project_key"]},
                "issuetype": {"name": c.config.get("issue_type", "Task")},
                "summary": headline(event, payload),
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": _body_text(event, payload)}],
                        }
                    ],
                },
            }
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_token']}"},
        required_config=("base_url", "project_key"),
        secret_config=("api_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "linear",
        "Linear",
        endpoint=lambda c: "https://api.linear.app/graphql",
        body=lambda event, payload, c: {
            "query": (
                "mutation($teamId:String!,$title:String!,$description:String!){"
                "issueCreate(input:{teamId:$teamId,title:$title,description:$description})"
                "{success issue{identifier}}}"
            ),
            "variables": {
                "teamId": c.config["team_id"],
                "title": headline(event, payload),
                "description": _body_text(event, payload),
            },
        },
        auth=lambda c: {"Authorization": c.credentials["api_key"]},
        required_config=("team_id",),
        secret_config=("api_key",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "asana",
        "Asana",
        endpoint=lambda c: "https://app.asana.com/api/1.0/tasks",
        body=lambda event, payload, c: {
            "data": {
                "projects": [c.config["project_gid"]],
                "name": headline(event, payload),
                "notes": _body_text(event, payload),
            }
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("project_gid",),
        secret_config=("access_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "trello",
        "Trello",
        endpoint=lambda c: (
            f"https://api.trello.com/1/cards?idList={c.config['list_id']}"
            f"&key={c.config['api_key']}&token={c.credentials['token']}"
        ),
        body=lambda event, payload, c: {
            "name": headline(event, payload),
            "desc": _body_text(event, payload),
        },
        auth=lambda c: {},
        required_config=("list_id", "api_key"),
        secret_config=("token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "clickup",
        "ClickUp",
        endpoint=lambda c: f"https://api.clickup.com/api/v2/list/{c.config['list_id']}/task",
        body=lambda event, payload, c: {
            "name": headline(event, payload),
            "description": _body_text(event, payload),
        },
        auth=lambda c: {"Authorization": c.credentials["api_token"]},
        required_config=("list_id",),
        secret_config=("api_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "monday",
        "monday.com",
        endpoint=lambda c: "https://api.monday.com/v2",
        body=lambda event, payload, c: {
            "query": (
                "mutation($board:ID!,$name:String!){"
                "create_item(board_id:$board,item_name:$name){id}}"
            ),
            "variables": {"board": c.config["board_id"], "name": headline(event, payload)},
        },
        auth=lambda c: {"Authorization": c.credentials["api_token"]},
        required_config=("board_id",),
        secret_config=("api_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "shortcut",
        "Shortcut",
        endpoint=lambda c: "https://api.app.shortcut.com/api/v3/stories",
        body=lambda event, payload, c: {
            "name": headline(event, payload),
            "description": _body_text(event, payload),
            "project_id": int(c.config["project_id"]),
        },
        auth=lambda c: {"Shortcut-Token": c.credentials["api_token"]},
        required_config=("project_id",),
        secret_config=("api_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "youtrack",
        "YouTrack",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/api/issues",
        body=lambda event, payload, c: {
            "project": {"id": c.config["project_id"]},
            "summary": headline(event, payload),
            "description": _body_text(event, payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['token']}"},
        required_config=("base_url", "project_id"),
        secret_config=("token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "redmine",
        "Redmine",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/issues.json",
        body=lambda event, payload, c: {
            "issue": {
                "project_id": c.config["project_id"],
                "subject": headline(event, payload),
                "description": _body_text(event, payload),
            }
        },
        auth=lambda c: {"X-Redmine-API-Key": c.credentials["api_key"]},
        required_config=("base_url", "project_id"),
        secret_config=("api_key",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "height",
        "Height",
        endpoint=lambda c: "https://api.height.app/tasks",
        body=lambda event, payload, c: {
            "listIds": [c.config["list_id"]],
            "name": headline(event, payload),
            "description": _body_text(event, payload),
        },
        auth=lambda c: {"Authorization": f"api-key {c.credentials['api_key']}"},
        required_config=("list_id",),
        secret_config=("api_key",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "wrike",
        "Wrike",
        endpoint=lambda c: (
            f"https://www.wrike.com/api/v4/folders/{c.config['folder_id']}/tasks"
        ),
        body=lambda event, payload, c: {
            "title": headline(event, payload),
            "description": _body_text(event, payload),
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("folder_id",),
        secret_config=("access_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "airtable",
        "Airtable",
        endpoint=lambda c: (
            f"https://api.airtable.com/v0/{c.config['base_id']}/{c.config['table']}"
        ),
        body=lambda event, payload, c: {
            "records": [
                {
                    "fields": {
                        "Event": event,
                        "Summary": headline(event, payload),
                        **{
                            key: str(value)[:1000]
                            for key, value in payload.items()
                            if not isinstance(value, list | dict)
                        },
                    }
                }
            ]
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_key']}"},
        required_config=("base_id", "table"),
        secret_config=("api_key",),
    ),
    ApiSink(
        "coda",
        "Coda",
        endpoint=lambda c: (
            f"https://coda.io/apis/v1/docs/{c.config['doc_id']}"
            f"/tables/{c.config['table_id']}/rows"
        ),
        body=lambda event, payload, c: {
            "rows": [
                {
                    "cells": [
                        {"column": "Event", "value": event},
                        {"column": "Summary", "value": headline(event, payload)},
                    ]
                }
            ]
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_token']}"},
        required_config=("doc_id", "table_id"),
        secret_config=("api_token",),
    ),
    ApiSink(
        "confluence",
        "Confluence",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/wiki/api/v2/pages",
        body=lambda event, payload, c: {
            "spaceId": c.config["space_id"],
            "status": "current",
            "title": f"{headline(event, payload)} - {payload.get('run_id', '')[:8]}",
            "body": {
                "representation": "storage",
                "value": f"<p>{_body_text(event, payload)}</p>",
            },
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_token']}"},
        required_config=("base_url", "space_id"),
        secret_config=("api_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "outline",
        "Outline",
        endpoint=lambda c: f"{c.config['base_url'].rstrip('/')}/api/documents.create",
        body=lambda event, payload, c: {
            "collectionId": c.config["collection_id"],
            "title": headline(event, payload),
            "text": _body_text(event, payload),
            "publish": True,
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['api_token']}"},
        required_config=("base_url", "collection_id"),
        secret_config=("api_token",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "slite",
        "Slite",
        endpoint=lambda c: "https://api.slite.com/v1/notes",
        body=lambda event, payload, c: {
            "parentNoteId": c.config["parent_note_id"],
            "title": headline(event, payload),
            "markdown": _body_text(event, payload),
        },
        auth=lambda c: {"x-slite-api-key": c.credentials["api_key"]},
        required_config=("parent_note_id",),
        secret_config=("api_key",),
        events=REVIEW_ONLY,
    ),
    ApiSink(
        "google_sheets",
        "Google Sheets",
        endpoint=lambda c: (
            f"https://sheets.googleapis.com/v4/spreadsheets/{c.config['spreadsheet_id']}"
            f"/values/{c.config.get('range', 'Sheet1!A1')}:append"
            "?valueInputOption=USER_ENTERED"
        ),
        body=lambda event, payload, c: {
            "values": [
                [
                    event,
                    headline(event, payload),
                    str(payload.get("learner", "")),
                    str(payload.get("points", "")),
                    str(payload.get("run_id", "")),
                ]
            ]
        },
        auth=lambda c: {"Authorization": f"Bearer {c.credentials['access_token']}"},
        required_config=("spreadsheet_id",),
        secret_config=("access_token",),
    ),
    ApiSink(
        "baserow",
        "Baserow",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/api/database/rows/table/"
            f"{c.config['table_id']}/?user_field_names=true"
        ),
        body=lambda event, payload, c: {
            "Event": event,
            "Summary": headline(event, payload),
        },
        auth=lambda c: {"Authorization": f"Token {c.credentials['api_token']}"},
        required_config=("base_url", "table_id"),
        secret_config=("api_token",),
    ),
    ApiSink(
        "nocodb",
        "NocoDB",
        endpoint=lambda c: (
            f"{c.config['base_url'].rstrip('/')}/api/v2/tables/{c.config['table_id']}/records"
        ),
        body=lambda event, payload, c: {
            "Event": event,
            "Summary": headline(event, payload),
        },
        auth=lambda c: {"xc-token": c.credentials["api_token"]},
        required_config=("base_url", "table_id"),
        secret_config=("api_token",),
    ),
    WebhookSink("zapier", "Zapier", lambda event, payload: {"event": event, **payload}),
    WebhookSink("make", "Make", lambda event, payload: {"event": event, **payload}),
    WebhookSink("n8n", "n8n", lambda event, payload: {"event": event, **payload}),
    WebhookSink(
        "power_automate",
        "Power Automate",
        lambda event, payload: {"event": event, **payload},
    ),
    WebhookSink("ifttt", "IFTTT", lambda event, payload: {"value1": headline(event, payload)}),
    WebhookSink("pipedream", "Pipedream", lambda event, payload: {"event": event, **payload}),
    WebhookSink("tray", "Tray.io", lambda event, payload: {"event": event, **payload}),
    WebhookSink("workato", "Workato", lambda event, payload: {"event": event, **payload}),
]


def install_work_connectors() -> list[str]:
    return install(WORK_SPECS)


__all__ = ["WORK_SPECS", "install_work_connectors"]
