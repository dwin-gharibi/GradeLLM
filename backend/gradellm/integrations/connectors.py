from __future__ import annotations

import hashlib
import hmac
import json

import httpx
import structlog
from django.utils import timezone

from gradellm.integrations import egress
from gradellm.integrations.base import (
    BaseConnector,
    DeliveryResult,
    FetchedSubmission,
    fetch_attachment,
    register_connector,
    submission_delivery_id,
)
from gradellm.submissions.services import IncomingFile

logger = structlog.get_logger(__name__)

HTTP_TIMEOUT = httpx.Timeout(30.0, connect=10.0)


@register_connector
class TelegramConnector(BaseConnector):
    name = "telegram"
    title = "Telegram bot"
    is_source = True
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released")
    required_config = ("bot_token",)
    secret_config = ("bot_token", "webhook_secret")
    supports_webhook = True

    API = "https://api.telegram.org"

    def _token(self, connection) -> str:
        return connection.credentials.get("bot_token") or connection.config.get("bot_token", "")

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        token = self._token(connection)
        if not token:
            return []

        offset = connection.sync_state.get("offset", 0)
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            response = client.get(
                f"{self.API}/bot{token}/getUpdates",
                params={"offset": offset, "limit": 100, "timeout": 0},
            )
            response.raise_for_status()
            updates = response.json().get("result", [])

            submissions: list[FetchedSubmission] = []
            highest = offset
            for update in updates:
                highest = max(highest, update.get("update_id", 0) + 1)
                message = update.get("message") or update.get("channel_post")
                if not message:
                    continue
                fetched = self._to_submission(client, token, connection, message)
                if fetched:
                    submissions.append(fetched)

        connection.sync_state = {**connection.sync_state, "offset": highest}
        connection.save(update_fields=["sync_state", "updated_at"])
        return submissions

    def handle_webhook(
        self, connection, *, headers: dict, body: bytes
    ) -> list[FetchedSubmission]:
        expected = connection.credentials.get("webhook_secret")
        if expected and headers.get("X-Telegram-Bot-Api-Secret-Token") != expected:
            logger.warning("telegram.webhook_bad_secret", connection=str(connection.id))
            return []

        update = json.loads(body or b"{}")
        message = update.get("message") or update.get("channel_post")
        if not message:
            return []

        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            fetched = self._to_submission(client, self._token(connection), connection, message)
        return [fetched] if fetched else []

    def _to_submission(self, client, token, connection, message) -> FetchedSubmission | None:
        sender = message.get("from", {})
        chat_id = str(message.get("chat", {}).get("id", ""))
        files: list[IncomingFile] = []

        document = message.get("document")
        if document:
            data = self._download(client, token, document["file_id"])
            if data is not None:
                files.append(IncomingFile(path=document.get("file_name", "upload"), data=data))

        photos = message.get("photo") or []
        if photos:
            data = self._download(client, token, photos[-1]["file_id"])
            if data is not None:
                files.append(
                    IncomingFile(path=f"photo-{photos[-1]['file_unique_id']}.jpg", data=data)
                )

        for key, extension in (("voice", "ogg"), ("audio", "mp3"), ("video", "mp4")):
            media = message.get(key)
            if media:
                data = self._download(client, token, media["file_id"])
                if data is not None:
                    files.append(
                        IncomingFile(
                            path=f"{key}-{media['file_unique_id']}.{extension}", data=data
                        )
                    )

        text = message.get("text") or message.get("caption") or ""
        if text.strip() and not files:
            body = text
            if body.lstrip().startswith("```"):
                lines = body.strip().splitlines()
                body = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
            files.append(IncomingFile(path="submission.txt", data=body.encode("utf-8")))

        if not files:
            return None

        return FetchedSubmission(
            external_ref=f"tg:{chat_id}:{message.get('message_id')}",
            files=files,
            learner_name=" ".join(
                part for part in (sender.get("first_name"), sender.get("last_name")) if part
            )
            or sender.get("username", ""),
            external_learner_id=str(sender.get("id", "")),
            assignment_ref=connection.config.get("default_assignment", ""),
            metadata={"chat_id": chat_id, "caption": message.get("caption", "")},
        )

    @staticmethod
    def _download(client, token: str, file_id: str) -> bytes | None:
        try:
            info = client.get(
                f"{TelegramConnector.API}/bot{token}/getFile", params={"file_id": file_id}
            )
            info.raise_for_status()
            path = info.json()["result"]["file_path"]
            content = client.get(f"{TelegramConnector.API}/file/bot{token}/{path}")
            content.raise_for_status()
            return content.content
        except (httpx.HTTPError, KeyError) as exc:
            logger.warning("telegram.download_failed", file_id=file_id, error=str(exc))
            return None

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        token = self._token(connection)
        chat_id = payload.get("chat_id") or connection.config.get("notify_chat_id")
        if not (token and chat_id):
            return DeliveryResult(delivered=False, detail="no bot token or chat id configured")

        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            response = client.post(
                f"{self.API}/bot{token}/sendMessage",
                json={
                    "chat_id": chat_id,
                    "text": _format_notification(event, payload),
                    "parse_mode": "HTML",
                },
            )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(
            delivered=True,
            external_id=str(response.json().get("result", {}).get("message_id", "")),
        )


@register_connector
class MoodleConnector(BaseConnector):
    name = "moodle"
    title = "Moodle LMS"
    is_source = True
    is_sink = True
    events = ("grade.released",)
    required_config = ("base_url", "course_id")
    secret_config = ("token",)

    def _call(self, connection, function: str, params: dict) -> dict:
        base = connection.config["base_url"].rstrip("/")
        token = connection.credentials.get("token", "")
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            response = client.post(
                f"{base}/webservice/rest/server.php",
                data={
                    "wstoken": token,
                    "wsfunction": function,
                    "moodlewsrestformat": "json",
                    **params,
                },
            )
            response.raise_for_status()
            payload = response.json()
        if isinstance(payload, dict) and payload.get("exception"):
            raise RuntimeError(f"moodle: {payload.get('message', 'unknown error')}")
        return payload

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        assignment_id = connection.config.get("assignment_id")
        if not assignment_id or not str(assignment_id).strip():
            raise ValueError("Set the Moodle assignment_id before syncing.")

        payload = self._call(
            connection,
            "mod_assign_get_submissions",
            {"assignmentids[0]": assignment_id},
        )
        submissions: list[FetchedSubmission] = []
        with httpx.Client(timeout=HTTP_TIMEOUT) as client:
            for assignment in payload.get("assignments", []):
                for entry in assignment.get("submissions", []):
                    files: list[IncomingFile] = []
                    for plugin in entry.get("plugins", []):
                        for area in plugin.get("fileareas", []):
                            for item in area.get("files", []):
                                url = item.get("fileurl")
                                if not url:
                                    continue
                                separator = "&" if "?" in url else "?"
                                response = fetch_attachment(
                                    client.get,
                                    f"{url}{separator}token={connection.credentials.get('token', '')}",
                                )
                                files.append(
                                    IncomingFile(
                                        path=item.get("filename", "file"),
                                        data=response.content,
                                    )
                                )
                    if not files:
                        continue
                    submissions.append(
                        FetchedSubmission(
                            external_ref=f"moodle:{assignment_id}:{entry.get('id')}",
                            files=files,
                            external_learner_id=str(entry.get("userid", "")),
                            assignment_ref=str(assignment_id),
                            metadata={
                                "status": entry.get("status"),
                                "attempt": entry.get("attemptnumber"),
                            },
                        )
                    )
        return submissions

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        assignment_id = connection.config.get("assignment_id")
        user_id = payload.get("external_learner_id")
        if not (assignment_id and user_id):
            return DeliveryResult(delivered=False, detail="missing assignment or learner id")
        attempt = payload.get("external_attempt")
        if type(attempt) is not int or attempt < 0:
            return DeliveryResult(delivered=False, detail="missing or invalid Moodle attempt")

        self._call(
            connection,
            "mod_assign_save_grade",
            {
                "assignmentid": assignment_id,
                "userid": user_id,
                "grade": payload.get("points", 0),
                "attemptnumber": attempt,
                "addattempt": 0,
                "workflowstate": "graded",
                "applytoall": 0,
                "plugindata[assignfeedbackcomments_editor][text]": payload.get("summary", ""),
                "plugindata[assignfeedbackcomments_editor][format]": 1,
            },
        )
        return DeliveryResult(delivered=True)


@register_connector
class QueraConnector(BaseConnector):
    name = "quera"
    title = "Quera"
    is_source = True
    is_sink = False
    required_config = ("base_url",)
    secret_config = ("api_token",)

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        from gradellm.integrations import egress

        base = connection.config["base_url"].rstrip("/")
        token = connection.credentials.get("api_token", "")
        contest_id = connection.config.get("contest_id")
        cursor = connection.sync_state.get("cursor")

        params: dict[str, object] = {"limit": 100}
        if contest_id:
            params["contest"] = contest_id
        if cursor:
            params["since_id"] = cursor

        submissions: list[FetchedSubmission] = []
        newest = cursor
        next_url: str | None = f"{base}/api/v1/submissions/"
        next_params: dict | None = params
        client, pinned = egress.client(
            next_url,
            timeout=HTTP_TIMEOUT,
            headers={"Authorization": f"Token {token}"},
        )
        with client:
            for _page in range(20):
                if not next_url:
                    break
                target = pinned if next_url == f"{base}/api/v1/submissions/" else next_url
                if next_url != f"{base}/api/v1/submissions/":
                    egress.check(next_url, purpose="paginate Quera submissions")
                response = client.get(target, params=next_params)
                response.raise_for_status()
                payload = response.json()

                for entry in payload.get("results", []):
                    entry_id = entry.get("id")
                    files: list[IncomingFile] = []
                    if entry.get("code"):
                        extension = entry.get("language", "txt")
                        files.append(
                            IncomingFile(
                                path=f"solution.{extension}",
                                data=str(entry["code"]).encode("utf-8"),
                            )
                        )
                    for attachment in entry.get("files", []):
                        url = attachment.get("url")
                        if not url:
                            continue
                        egress.check(url, purpose="download Quera attachment")
                        file_response = client.get(url)
                        if file_response.status_code < 400:
                            files.append(
                                IncomingFile(
                                    path=attachment.get("name", "attachment"),
                                    data=file_response.content,
                                )
                            )
                    if not files:
                        continue
                    if entry_id is not None and (newest is None or str(entry_id) > str(newest)):
                        newest = entry_id
                    submissions.append(
                        FetchedSubmission(
                            external_ref=f"quera:{entry_id}",
                            files=files,
                            learner_name=entry.get("user", {}).get("display_name", ""),
                            external_learner_id=str(entry.get("user", {}).get("id", "")),
                            assignment_ref=str(entry.get("problem", {}).get("id", "")),
                            metadata={
                                "language": entry.get("language"),
                                "quera_verdict": entry.get("verdict"),
                                "quera_score": entry.get("score"),
                            },
                        )
                    )
                next_url = payload.get("next")
                next_params = None

        if newest and newest != cursor:
            connection.sync_state = {**connection.sync_state, "cursor": newest}
            connection.save(update_fields=["sync_state", "updated_at"])
        return submissions


@register_connector
class GithubConnector(BaseConnector):
    name = "github"
    title = "GitHub"
    is_source = True
    is_sink = True
    events = ("run.completed", "run.needs_review")
    required_config = ("repository",)
    secret_config = ("token", "webhook_secret")
    supports_webhook = True
    webhook_scheme = "github"

    API = "https://api.github.com"

    def handle_webhook(
        self, connection, *, headers: dict, body: bytes
    ) -> list[FetchedSubmission]:
        secret = connection.credentials.get("webhook_secret")
        if secret:
            signature = headers.get("X-Hub-Signature-256", "")
            expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(signature, expected):
                logger.warning("github.webhook_bad_signature", connection=str(connection.id))
                return []

        payload = json.loads(body or b"{}")
        head = payload.get("after") or (payload.get("pull_request") or {}).get("head", {}).get(
            "sha"
        )
        if not head:
            return []

        repository = (
            payload.get("repository", {}).get("full_name") or connection.config["repository"]
        )
        files = self._download_tree(connection, repository, head)
        if not files:
            return []

        sender = payload.get("sender", {})
        return [
            FetchedSubmission(
                external_ref=f"gh:{repository}:{head}",
                files=files,
                learner_name=sender.get("login", ""),
                external_learner_id=str(sender.get("id", "")),
                assignment_ref=connection.config.get("default_assignment", ""),
                metadata={"commit": head, "repository": repository, "ref": payload.get("ref")},
            )
        ]

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        repository = connection.config["repository"]
        branch = connection.config.get("branch", "main")
        with httpx.Client(timeout=HTTP_TIMEOUT, headers=self._headers(connection)) as client:
            response = client.get(f"{self.API}/repos/{repository}/commits/{branch}")
            response.raise_for_status()
            head = response.json()["sha"]

        if connection.sync_state.get("head") == head:
            return []

        files = self._download_tree(connection, repository, head)
        connection.sync_state = {**connection.sync_state, "head": head}
        connection.save(update_fields=["sync_state", "updated_at"])
        if not files:
            return []
        return [
            FetchedSubmission(
                external_ref=f"gh:{repository}:{head}",
                files=files,
                assignment_ref=connection.config.get("default_assignment", ""),
                metadata={"commit": head, "repository": repository},
            )
        ]

    def _download_tree(self, connection, repository: str, ref: str) -> list[IncomingFile]:
        with httpx.Client(
            timeout=httpx.Timeout(120.0),
            headers=self._headers(connection),
            follow_redirects=True,
        ) as client:
            response = client.get(f"{self.API}/repos/{repository}/zipball/{ref}")
            if response.status_code >= 400:
                logger.warning(
                    "github.download_failed", repo=repository, status=response.status_code
                )
                return []
        return [
            IncomingFile(
                path=f"{repository.replace('/', '-')}-{ref[:7]}.zip", data=response.content
            )
        ]

    @staticmethod
    def _headers(connection) -> dict:
        token = connection.credentials.get("token", "")
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        repository = connection.config["repository"]
        commit = payload.get("commit")
        if not commit:
            return DeliveryResult(delivered=False, detail="no commit sha in payload")

        state = "success" if payload.get("passed") else "failure"
        if event == "run.needs_review":
            state = "pending"

        with httpx.Client(timeout=HTTP_TIMEOUT, headers=self._headers(connection)) as client:
            response = client.post(
                f"{self.API}/repos/{repository}/statuses/{commit}",
                json={
                    "state": state,
                    "context": "gradellm",
                    "description": _format_notification(event, payload)[:140],
                    "target_url": payload.get("report_url", ""),
                },
            )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


@register_connector
class WebhookConnector(BaseConnector):
    name = "webhook"
    title = "Outgoing webhook"
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released", "submission.received")
    required_config = ("url",)
    secret_config = ("signing_secret",)

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        url = connection.config["url"]
        body = json.dumps(
            {"event": event, "sent_at": timezone.now().isoformat(), "data": payload},
            separators=(",", ":"),
        ).encode()

        headers = {"Content-Type": "application/json", "X-GradeLLM-Event": event}
        receipt_id = submission_delivery_id(connection, event, payload)
        if receipt_id:
            headers["Idempotency-Key"] = str(receipt_id)
        secret = connection.credentials.get("signing_secret")
        if secret:
            headers["X-GradeLLM-Signature"] = (
                "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
            )

        transport, pinned = egress.client(url, timeout=HTTP_TIMEOUT, headers=headers)
        with transport as client:
            response = client.post(pinned, content=body)
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=f"HTTP {response.status_code}")
        return DeliveryResult(delivered=True)


def _format_notification(event: str, payload: dict) -> str:
    if event == "run.needs_review":
        reasons = ", ".join(payload.get("reasons", [])[:3])
        return (
            f"Run {payload.get('run_id', '')[:8]} needs human review "
            f"(confidence {payload.get('confidence', 0):.0%}): {reasons}"
        )
    if event == "grade.released":
        return (
            f"Grade released: {payload.get('points', 0):.1f}/"
            f"{payload.get('max_points', 0):.0f} ({payload.get('letter', '')})"
        )
    return f"{event}: {json.dumps(payload, ensure_ascii=False)[:400]}"
