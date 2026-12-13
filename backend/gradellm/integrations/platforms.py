from __future__ import annotations

import hmac
import json
from urllib.parse import quote as urlquote

import httpx
import structlog

from gradellm.integrations.base import (
    BaseConnector,
    DeliveryResult,
    FetchedSubmission,
    register_connector,
)
from gradellm.submissions.services import IncomingFile

logger = structlog.get_logger(__name__)

HTTP_TIMEOUT = httpx.Timeout(45.0, connect=10.0)
ARCHIVE_TIMEOUT = httpx.Timeout(180.0, connect=15.0)


@register_connector
class GitLabConnector(BaseConnector):
    name = "gitlab"
    title = "GitLab"
    is_source = True
    is_sink = True
    events = ("run.completed", "run.needs_review")
    required_config = ("base_url", "project_id")
    secret_config = ("token", "webhook_secret")
    supports_webhook = True

    def _headers(self, connection) -> dict:
        return {"PRIVATE-TOKEN": connection.credentials.get("token", "")}

    def handle_webhook(
        self, connection, *, headers: dict, body: bytes
    ) -> list[FetchedSubmission]:
        secret = connection.credentials.get("webhook_secret")
        if secret and not hmac.compare_digest(headers.get("X-Gitlab-Token", ""), secret):
            logger.warning("gitlab.webhook_bad_token", connection=str(connection.id))
            return []

        payload = json.loads(body or b"{}")
        sha = payload.get("checkout_sha") or (payload.get("object_attributes") or {}).get(
            "last_commit", {}
        ).get("id")
        if not sha:
            return []

        files = self._download_archive(connection, sha)
        if not files:
            return []

        user = payload.get("user") or {}
        return [
            FetchedSubmission(
                external_ref=f"gitlab:{connection.config['project_id']}:{sha}",
                files=files,
                learner_name=user.get("name", user.get("username", "")),
                learner_email=user.get("email", ""),
                external_learner_id=str(user.get("id", "")),
                assignment_ref=connection.config.get("default_assignment", ""),
                metadata={"commit": sha, "ref": payload.get("ref")},
            )
        ]

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        base = connection.config["base_url"].rstrip("/")
        project = urlquote(str(connection.config["project_id"]), safe="")
        branch = connection.config.get("branch", "main")

        with httpx.Client(timeout=HTTP_TIMEOUT, headers=self._headers(connection)) as client:
            response = client.get(
                f"{base}/api/v4/projects/{project}/repository/branches/{branch}"
            )
            response.raise_for_status()
            sha = response.json()["commit"]["id"]

        if connection.sync_state.get("head") == sha:
            return []

        files = self._download_archive(connection, sha)
        connection.sync_state = {**connection.sync_state, "head": sha}
        connection.save(update_fields=["sync_state", "updated_at"])
        if not files:
            return []
        return [
            FetchedSubmission(
                external_ref=f"gitlab:{connection.config['project_id']}:{sha}",
                files=files,
                assignment_ref=connection.config.get("default_assignment", ""),
                metadata={"commit": sha},
            )
        ]

    def _download_archive(self, connection, sha: str) -> list[IncomingFile]:
        base = connection.config["base_url"].rstrip("/")
        project = urlquote(str(connection.config["project_id"]), safe="")
        with httpx.Client(
            timeout=ARCHIVE_TIMEOUT, headers=self._headers(connection), follow_redirects=True
        ) as client:
            response = client.get(
                f"{base}/api/v4/projects/{project}/repository/archive.zip",
                params={"sha": sha},
            )
        if response.status_code >= 400:
            logger.warning("gitlab.archive_failed", status=response.status_code)
            return []
        return [IncomingFile(path=f"gitlab-{sha[:7]}.zip", data=response.content)]

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        commit = payload.get("commit")
        if not commit:
            return DeliveryResult(delivered=False, detail="no commit sha in payload")

        base = connection.config["base_url"].rstrip("/")
        project = urlquote(str(connection.config["project_id"]), safe="")
        state = "success" if payload.get("passed") else "failed"
        if event == "run.needs_review":
            state = "pending"

        response = httpx.post(
            f"{base}/api/v4/projects/{project}/statuses/{commit}",
            params={
                "state": state,
                "name": "gradellm",
                "description": _short_status(event, payload),
                "target_url": payload.get("report_url", ""),
            },
            headers=self._headers(connection),
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


@register_connector
class BitbucketConnector(BaseConnector):
    name = "bitbucket"
    title = "Bitbucket"
    is_source = True
    is_sink = True
    events = ("run.completed", "run.needs_review")
    required_config = ("workspace", "repo_slug")
    secret_config = ("username", "app_password")
    supports_webhook = True

    API = "https://api.bitbucket.org/2.0"

    def _auth(self, connection) -> tuple[str, str]:
        credentials = connection.credentials
        return credentials.get("username", ""), credentials.get("app_password", "")

    def handle_webhook(
        self, connection, *, headers: dict, body: bytes
    ) -> list[FetchedSubmission]:
        payload = json.loads(body or b"{}")
        changes = (payload.get("push") or {}).get("changes") or []
        sha = None
        for change in changes:
            sha = ((change.get("new") or {}).get("target") or {}).get("hash")
            if sha:
                break
        if not sha:
            return []

        files = self._download_archive(connection, sha)
        if not files:
            return []

        actor = payload.get("actor") or {}
        return [
            FetchedSubmission(
                external_ref=f"bitbucket:{connection.config['repo_slug']}:{sha}",
                files=files,
                learner_name=actor.get("display_name", ""),
                external_learner_id=str(actor.get("uuid", "")),
                assignment_ref=connection.config.get("default_assignment", ""),
                metadata={"commit": sha},
            )
        ]

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        workspace = connection.config["workspace"]
        repo = connection.config["repo_slug"]
        branch = connection.config.get("branch", "main")

        with httpx.Client(timeout=HTTP_TIMEOUT, auth=self._auth(connection)) as client:
            response = client.get(
                f"{self.API}/repositories/{workspace}/{repo}/refs/branches/{branch}"
            )
            response.raise_for_status()
            sha = response.json()["target"]["hash"]

        if connection.sync_state.get("head") == sha:
            return []
        files = self._download_archive(connection, sha)
        connection.sync_state = {**connection.sync_state, "head": sha}
        connection.save(update_fields=["sync_state", "updated_at"])
        if not files:
            return []
        return [
            FetchedSubmission(
                external_ref=f"bitbucket:{repo}:{sha}",
                files=files,
                assignment_ref=connection.config.get("default_assignment", ""),
                metadata={"commit": sha},
            )
        ]

    def _download_archive(self, connection, sha: str) -> list[IncomingFile]:
        workspace = connection.config["workspace"]
        repo = connection.config["repo_slug"]
        with httpx.Client(
            timeout=ARCHIVE_TIMEOUT, auth=self._auth(connection), follow_redirects=True
        ) as client:
            response = client.get(f"https://bitbucket.org/{workspace}/{repo}/get/{sha}.zip")
        if response.status_code >= 400:
            return []
        return [IncomingFile(path=f"bitbucket-{sha[:7]}.zip", data=response.content)]

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        commit = payload.get("commit")
        if not commit:
            return DeliveryResult(delivered=False, detail="no commit sha in payload")

        workspace = connection.config["workspace"]
        repo = connection.config["repo_slug"]
        state = "SUCCESSFUL" if payload.get("passed") else "FAILED"
        if event == "run.needs_review":
            state = "INPROGRESS"

        response = httpx.post(
            f"{self.API}/repositories/{workspace}/{repo}/commit/{commit}/statuses/build",
            json={
                "key": "gradellm",
                "state": state,
                "name": "GradeLLM",
                "description": _short_status(event, payload),
                "url": payload.get("report_url", "https://example.invalid/report"),
            },
            auth=self._auth(connection),
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


@register_connector
class ObjectStorageConnector(BaseConnector):
    name = "s3"
    title = "Object storage (S3-compatible)"
    is_source = True
    required_config = ("bucket",)
    secret_config = ("access_key_id", "secret_access_key")
    required_credentials = secret_config

    def validate_connection(self, config, credentials):
        from gradellm.integrations.s3_source import configuration_errors

        missing = super().validate_connection(config, credentials)
        return missing or configuration_errors(config, credentials)

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        from gradellm.integrations.s3_source import source_client

        config, credentials = connection.config or {}, connection.credentials or {}
        missing = self.validate_connection(config, credentials)
        if missing:
            raise ValueError(f"S3 source needs {', '.join(missing)}.")
        with source_client(config, credentials) as client:
            return self._read(connection, client)

    def _read(self, connection, client):
        from django.conf import settings

        from gradellm.integrations.s3_source import MAX_LIST_OBJECTS, limit_error
        from gradellm.submissions.storage import valid_asset_path

        config = connection.config
        bucket = config["bucket"]
        prefix = config.get("prefix", "").lstrip("/")
        seen = set(connection.sync_state.get("seen_prefixes", []))

        grouped: dict[str, list[IncomingFile]] = {}
        paths = set()
        remaining = MAX_LIST_OBJECTS
        paginator = client.get_paginator("list_objects_v2")
        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            items = page.get("Contents", [])
            remaining -= len(items)
            if remaining < 0:
                raise limit_error("listed object count")
            for item in items:
                key = item["Key"]
                if key.endswith("/"):
                    continue
                if not key.startswith(prefix) or not valid_asset_path(key):
                    raise ValueError("S3 returned an invalid object path for this prefix.")
                relative = key[len(prefix) :].lstrip("/")
                if not valid_asset_path(relative):
                    raise ValueError("S3 returned an invalid relative path for this prefix.")
                folder, _, remainder = relative.partition("/")
                if not remainder:
                    folder, remainder = "_root", relative
                if (
                    len(folder) > 255
                    or folder.strip() != folder
                    or not valid_asset_path(remainder)
                ):
                    raise ValueError("S3 returned an invalid learner folder or file path.")
                if folder in seen:
                    continue
                if (folder, remainder) in paths:
                    raise ValueError("S3 returned a duplicate file path for a learner.")
                paths.add((folder, remainder))
                files = grouped.setdefault(folder, [])
                if len(files) >= settings.GRADELLM["MAX_ASSETS_PER_SUBMISSION"]:
                    raise limit_error("files per learner")
                body = client.get_object(Bucket=bucket, Key=key)["Body"].read()
                files.append(IncomingFile(path=remainder, data=body))

        submissions = [
            FetchedSubmission(
                external_ref=f"s3:{bucket}:{prefix}{folder}",
                files=files,
                external_learner_id=folder,
                learner_name=folder,
                assignment_ref=config.get("default_assignment", ""),
                metadata={"bucket": bucket, "prefix": f"{prefix}{folder}"},
            )
            for folder, files in grouped.items()
        ]

        if submissions:
            connection.sync_state = {
                **connection.sync_state,
                "seen_prefixes": sorted(seen | set(grouped)),
            }
            connection.save(update_fields=["sync_state", "updated_at"])
        return submissions


@register_connector
class GoogleDriveConnector(BaseConnector):
    name = "google_drive"
    title = "Google Drive folder"
    is_source = True
    required_config = ("folder_id",)
    secret_config = ("access_token", "refresh_token", "client_id", "client_secret")

    DRIVE = "https://www.googleapis.com/drive/v3"

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        from gradellm.integrations.lms import GoogleClassroomConnector

        token = GoogleClassroomConnector()._token(connection)
        folder = connection.config["folder_id"]
        seen = set(connection.sync_state.get("seen_files", []))

        submissions: list[FetchedSubmission] = []
        with httpx.Client(
            timeout=HTTP_TIMEOUT, headers={"Authorization": f"Bearer {token}"}
        ) as client:
            response = client.get(
                f"{self.DRIVE}/files",
                params={
                    "q": f"'{folder}' in parents and trashed = false",
                    "fields": "files(id,name,mimeType,owners,createdTime)",
                    "pageSize": 200,
                },
            )
            response.raise_for_status()

            for entry in response.json().get("files", []):
                if entry["id"] in seen:
                    continue
                download = client.get(
                    f"{self.DRIVE}/files/{entry['id']}", params={"alt": "media"}
                )
                if download.status_code >= 400:
                    continue
                owners = entry.get("owners") or [{}]
                submissions.append(
                    FetchedSubmission(
                        external_ref=f"gdrive:{entry['id']}",
                        files=[IncomingFile(path=entry["name"], data=download.content)],
                        learner_name=owners[0].get("displayName", ""),
                        learner_email=owners[0].get("emailAddress", ""),
                        assignment_ref=connection.config.get("default_assignment", ""),
                        metadata={"drive_file_id": entry["id"]},
                    )
                )
                seen.add(entry["id"])

        if submissions:
            connection.sync_state = {**connection.sync_state, "seen_files": sorted(seen)}
            connection.save(update_fields=["sync_state", "updated_at"])
        return submissions


@register_connector
class FigmaConnector(BaseConnector):
    name = "figma"
    title = "Figma"
    is_source = True
    required_config = ("file_key",)
    secret_config = ("access_token",)

    API = "https://api.figma.com/v1"

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        file_key = connection.config["file_key"]
        headers = {"X-Figma-Token": connection.credentials.get("access_token", "")}

        with httpx.Client(timeout=ARCHIVE_TIMEOUT, headers=headers) as client:
            document = client.get(f"{self.API}/files/{file_key}")
            document.raise_for_status()
            payload = document.json()

            version = payload.get("version")
            if connection.sync_state.get("version") == version:
                return []

            files = [
                IncomingFile(
                    path=f"{payload.get('name', 'design')}.figma.json",
                    data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    metadata={"figma_file": file_key, "version": version},
                )
            ]

            frames = [
                node["id"]
                for page in payload.get("document", {}).get("children", [])
                for node in page.get("children", [])
                if node.get("type") in ("FRAME", "COMPONENT")
            ][:20]
            if frames:
                images = client.get(
                    f"{self.API}/images/{file_key}",
                    params={"ids": ",".join(frames), "format": "png", "scale": "2"},
                )
                for node_id, url in (images.json().get("images") or {}).items():
                    if not url:
                        continue
                    render = client.get(url, follow_redirects=True)
                    if render.status_code < 400:
                        files.append(
                            IncomingFile(
                                path=f"frames/{node_id.replace(':', '-')}.png",
                                data=render.content,
                            )
                        )

        connection.sync_state = {**connection.sync_state, "version": version}
        connection.save(update_fields=["sync_state", "updated_at"])
        return [
            FetchedSubmission(
                external_ref=f"figma:{file_key}:{version}",
                files=files,
                learner_name=payload.get("lastModifiedBy", {}).get("handle", ""),
                assignment_ref=connection.config.get("default_assignment", ""),
                metadata={"figma_version": version, "name": payload.get("name")},
            )
        ]


@register_connector
class SlackConnector(BaseConnector):
    name = "slack"
    title = "Slack"
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released", "submission.received")
    required_config = ("channel",)
    secret_config = ("bot_token",)

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        token = connection.credentials.get("bot_token", "")
        if not token:
            return DeliveryResult(delivered=False, detail="no bot token configured")

        response = httpx.post(
            "https://slack.com/api/chat.postMessage",
            json={
                "channel": connection.config["channel"],
                "text": _short_status(event, payload),
                "blocks": _slack_blocks(event, payload),
            },
            headers={"Authorization": f"Bearer {token}"},
            timeout=HTTP_TIMEOUT,
        )
        body = response.json() if response.status_code < 500 else {}
        if not body.get("ok"):
            return DeliveryResult(
                delivered=False, detail=str(body.get("error", response.text))[:500]
            )
        return DeliveryResult(delivered=True, external_id=body.get("ts", ""))


@register_connector
class DiscordConnector(BaseConnector):
    name = "discord"
    title = "Discord"
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released")
    required_config = ()
    secret_config = ("webhook_url",)

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        url = connection.credentials.get("webhook_url", "")
        if not url:
            return DeliveryResult(delivered=False, detail="no webhook url configured")

        colour = 0xE01E5A if event == "run.needs_review" else 0x2EB67D
        response = httpx.post(
            url,
            json={
                "embeds": [
                    {
                        "title": _short_status(event, payload),
                        "color": colour,
                        "fields": [
                            {"name": key, "value": str(value)[:1000], "inline": True}
                            for key, value in list(payload.items())[:8]
                        ],
                    }
                ]
            },
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


@register_connector
class TeamsConnector(BaseConnector):
    name = "teams"
    title = "Microsoft Teams"
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released")
    required_config = ()
    secret_config = ("webhook_url",)

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        url = connection.credentials.get("webhook_url", "")
        if not url:
            return DeliveryResult(delivered=False, detail="no webhook url configured")

        response = httpx.post(
            url,
            json={
                "@type": "MessageCard",
                "@context": "https://schema.org/extensions",
                "themeColor": "E01E5A" if event == "run.needs_review" else "2EB67D",
                "summary": _short_status(event, payload),
                "title": _short_status(event, payload),
                "sections": [
                    {
                        "facts": [
                            {"name": key, "value": str(value)[:500]}
                            for key, value in list(payload.items())[:10]
                        ]
                    }
                ],
            },
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


@register_connector
class NotionConnector(BaseConnector):
    name = "notion"
    title = "Notion"
    is_sink = True
    events = ("grade.released",)
    required_config = ("database_id",)
    secret_config = ("api_token",)

    API = "https://api.notion.com/v1"
    VERSION = "2022-06-28"

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        response = httpx.post(
            f"{self.API}/pages",
            json={
                "parent": {"database_id": connection.config["database_id"]},
                "properties": {
                    "Name": {
                        "title": [
                            {"text": {"content": payload.get("learner", "Submission")[:200]}}
                        ]
                    },
                    "Score": {"number": payload.get("points", 0)},
                    "Grade": {"rich_text": [{"text": {"content": payload.get("letter", "")}}]},
                },
                "children": [
                    {
                        "object": "block",
                        "type": "paragraph",
                        "paragraph": {
                            "rich_text": [
                                {"text": {"content": payload.get("summary", "")[:1900]}}
                            ]
                        },
                    }
                ],
            },
            headers={
                "Authorization": f"Bearer {connection.credentials.get('api_token', '')}",
                "Notion-Version": self.VERSION,
            },
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True, external_id=response.json().get("id", ""))


def _short_status(event: str, payload: dict) -> str:
    if event == "run.needs_review":
        return (
            f"Needs review: {payload.get('points', 0):.1f} points at "
            f"{payload.get('confidence', 0):.0%} confidence"
        )
    if event == "grade.released":
        return (
            f"Grade released: {payload.get('points', 0):.1f}/"
            f"{payload.get('max_points', 0):.0f} ({payload.get('letter', '')})"
        )
    if event == "run.completed":
        if "points" not in payload or "max_points" not in payload:
            return "Grading completed"
        return f"Graded: {payload.get('points', 0):.1f}/{payload.get('max_points', 0):.0f}"
    return event


def _slack_blocks(event: str, payload: dict) -> list[dict]:
    fields = [
        {"type": "mrkdwn", "text": f"*{key}*\n{str(value)[:200]}"}
        for key, value in list(payload.items())[:8]
        if not isinstance(value, list | dict)
    ]
    blocks: list[dict] = [
        {
            "type": "header",
            "text": {"type": "plain_text", "text": _short_status(event, payload)[:150]},
        }
    ]
    if fields:
        blocks.append({"type": "section", "fields": fields})
    if payload.get("report_url"):
        blocks.append(
            {
                "type": "actions",
                "elements": [
                    {
                        "type": "button",
                        "text": {"type": "plain_text", "text": "Open report"},
                        "url": payload["report_url"],
                    }
                ],
            }
        )
    return blocks
