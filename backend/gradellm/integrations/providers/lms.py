from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections.abc import Mapping
from datetime import UTC, datetime
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

import httpx
import structlog

from gradellm.integrations.base import (
    BaseConnector,
    DeliveryResult,
    FetchedSubmission,
    fetch_attachment,
    register_connector,
)
from gradellm.submissions.services import IncomingFile

logger = structlog.get_logger(__name__)

HTTP_TIMEOUT = httpx.Timeout(45.0, connect=10.0)
PAGE_LIMIT = 100

_UNRESERVED = "-._~"


def _parse_iso(value: object):
    if not value:
        return None
    if isinstance(value, int | float):
        return datetime.fromtimestamp(float(value), tz=UTC)
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def valence_signature(key: str, method: str, path: str, timestamp: int) -> str:
    base = f"{method.upper()}&{path.lower()}&{timestamp}".encode()
    digest = hmac.new(key.encode(), base, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


class ValenceAuth:
    def __init__(self, app_id: str, app_key: str, user_id: str, user_key: str) -> None:
        self.app_id = app_id
        self.app_key = app_key
        self.user_id = user_id
        self.user_key = user_key

    def params(self, method: str, path: str, timestamp: int) -> dict:
        return {
            "x_a": self.app_id,
            "x_b": self.user_id,
            "x_c": valence_signature(self.app_key, method, path, timestamp),
            "x_d": valence_signature(self.user_key, method, path, timestamp),
            "x_t": str(timestamp),
        }


@register_connector
class BrightspaceConnector(BaseConnector):
    name = "brightspace"
    title = "D2L Brightspace"
    version = "1.0.0"
    is_source = True
    is_sink = True
    events = ("grade.released",)
    required_config = ("base_url", "org_unit_id", "folder_id")
    secret_config = ("app_id", "app_key", "user_id", "user_key")

    LE_VERSION = "1.67"

    def _auth(self, connection) -> ValenceAuth:
        credentials = connection.credentials or {}
        return ValenceAuth(
            app_id=credentials.get("app_id", ""),
            app_key=credentials.get("app_key", ""),
            user_id=credentials.get("user_id", ""),
            user_key=credentials.get("user_key", ""),
        )

    def _timestamp(self, connection, client: httpx.Client) -> int:
        state = connection.sync_state or {}
        cached = state.get("clock_skew")
        if cached is not None:
            return int(time.time()) + int(cached)

        try:
            response = client.get("/d2l/api/time")
            response.raise_for_status()
            server_seconds = int(response.json()) // 1000
        except (httpx.HTTPError, ValueError, TypeError) as exc:
            logger.warning("brightspace.time_unavailable", error=str(exc))
            return int(time.time())

        skew = server_seconds - int(time.time())
        connection.sync_state = {**state, "clock_skew": skew}
        connection.save(update_fields=["sync_state", "updated_at"])
        return server_seconds

    def _request(
        self, connection, client: httpx.Client, method: str, path: str, **kwargs
    ) -> httpx.Response:
        timestamp = self._timestamp(connection, client)
        params = self._auth(connection).params(method, path, timestamp)
        params.update(kwargs.pop("params", None) or {})
        return client.request(method, path, params=params, **kwargs)

    def _client(self, connection) -> httpx.Client:
        return httpx.Client(
            base_url=str(connection.config["base_url"]).rstrip("/"),
            timeout=HTTP_TIMEOUT,
            follow_redirects=True,
        )

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        config = connection.config
        org_unit, folder = config["org_unit_id"], config["folder_id"]
        version = config.get("le_version", self.LE_VERSION)
        path = f"/d2l/api/le/{version}/{org_unit}/dropbox/folders/{folder}/submissions/"

        submissions: list[FetchedSubmission] = []
        with self._client(connection) as client:
            response = self._request(connection, client, "GET", path)
            response.raise_for_status()

            for entry in response.json():
                entity = entry.get("Entity") or {}
                for submission in entry.get("Submissions") or []:
                    submitted_at = _parse_iso(submission.get("SubmissionDate"))
                    if since and submitted_at and submitted_at <= since:
                        continue

                    files = self._download_files(connection, client, path, submission, version)
                    comment = (submission.get("Comment") or {}).get("Text") or ""
                    if comment and not files:
                        files.append(
                            IncomingFile(path="comment.txt", data=comment.encode("utf-8"))
                        )
                    if not files:
                        continue

                    author = submission.get("SubmittedBy") or {}
                    submissions.append(
                        FetchedSubmission(
                            external_ref=f"d2l:{folder}:{submission.get('Id')}",
                            files=files,
                            learner_name=str(
                                author.get("DisplayName") or entity.get("DisplayName") or ""
                            ),
                            external_learner_id=str(
                                author.get("Identifier") or entity.get("EntityId") or ""
                            ),
                            assignment_ref=str(folder),
                            submitted_at=submitted_at,
                            metadata={
                                "d2l_status": entry.get("Status"),
                                "d2l_org_unit": org_unit,
                                "d2l_comment": comment,
                            },
                        )
                    )
        return submissions

    def _download_files(
        self, connection, client: httpx.Client, folder_path: str, submission: dict, version: str
    ) -> list[IncomingFile]:
        files: list[IncomingFile] = []
        submission_id = submission.get("Id")
        for descriptor in submission.get("Files") or []:
            file_id = descriptor.get("FileId")
            if file_id is None:
                continue
            path = f"{folder_path}{submission_id}/files/{file_id}"
            response = fetch_attachment(self._request, connection, client, "GET", path)
            files.append(
                IncomingFile(
                    path=str(descriptor.get("FileName") or f"file-{file_id}"),
                    data=response.content,
                )
            )
        return files

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        config = connection.config
        grade_object = config.get("grade_object_id")
        user_id = payload.get("external_learner_id")
        if not (grade_object and user_id):
            return DeliveryResult(
                delivered=False, detail="missing grade object id or learner id"
            )

        version = config.get("le_version", self.LE_VERSION)
        path = (
            f"/d2l/api/le/{version}/{config['org_unit_id']}"
            f"/grades/{grade_object}/values/{user_id}"
        )
        body = {
            "GradeObjectType": 1,
            "PointsNumerator": float(payload.get("points", 0)),
            "Comments": {"Content": str(payload.get("summary", ""))[:4000], "Type": "Text"},
            "PrivateComments": {"Content": "", "Type": "Text"},
        }
        with self._client(connection) as client:
            response = self._request(connection, client, "PUT", path, json=body)
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


def _percent(value: object) -> str:
    return quote(str(value), safe=_UNRESERVED)


def oauth1_base_string(method: str, url: str, params: Mapping[str, str]) -> str:
    split = urlsplit(url)
    collected = [
        (_percent(key), _percent(value))
        for key, value in [
            *parse_qsl(split.query, keep_blank_values=True),
            *params.items(),
        ]
    ]
    normalised = "&".join(f"{key}={value}" for key, value in sorted(collected))
    return "&".join(
        [
            method.upper(),
            _percent(f"{split.scheme}://{split.netloc}{split.path}"),
            _percent(normalised),
        ]
    )


def oauth1_header(
    *,
    method: str,
    url: str,
    consumer_key: str,
    consumer_secret: str,
    signature_method: str = "HMAC-SHA1",
    params: dict | None = None,
    realm: str = "Schoology API",
    nonce: str = "",
    timestamp: str = "",
) -> str:
    oauth_params = {
        "oauth_consumer_key": consumer_key,
        "oauth_nonce": nonce or secrets.token_hex(16),
        "oauth_signature_method": signature_method,
        "oauth_timestamp": timestamp or str(int(time.time())),
        "oauth_version": "1.0",
    }

    if signature_method == "PLAINTEXT":
        signature = f"{_percent(consumer_secret)}&"
    else:
        base = oauth1_base_string(method, url, {**oauth_params, **(params or {})})
        signing_key = f"{_percent(consumer_secret)}&".encode()
        signature = base64.b64encode(
            hmac.new(signing_key, base.encode(), hashlib.sha1).digest()
        ).decode()

    fields = {**oauth_params, "oauth_signature": signature}
    rendered = ",".join(f'{key}="{_percent(value)}"' for key, value in sorted(fields.items()))
    return f'OAuth realm="{realm}",{rendered}'


@register_connector
class SchoologyConnector(BaseConnector):
    name = "schoology"
    title = "Schoology"
    version = "1.0.0"
    is_source = True
    is_sink = True
    events = ("grade.released",)
    required_config = ("section_id", "grade_item_id")
    secret_config = ("consumer_key", "consumer_secret")

    API = "https://api.schoology.com/v1"

    def _base(self, connection) -> str:
        return str((connection.config or {}).get("base_url") or self.API).rstrip("/")

    def _headers(self, connection, method: str, url: str) -> dict:
        credentials = connection.credentials or {}
        return {
            "Authorization": oauth1_header(
                method=method,
                url=url,
                consumer_key=credentials.get("consumer_key", ""),
                consumer_secret=credentials.get("consumer_secret", ""),
                signature_method=str(
                    (connection.config or {}).get("signature_method", "HMAC-SHA1")
                ),
            ),
            "Accept": "application/json",
            "Content-Type": "application/json",
        }

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        config = connection.config
        section, item = config["section_id"], config["grade_item_id"]
        query = urlencode({"start": 0, "limit": PAGE_LIMIT})
        url = f"{self._base(connection)}/sections/{section}/submissions/{item}?{query}"

        submissions: list[FetchedSubmission] = []
        with httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
            response = client.get(url, headers=self._headers(connection, "GET", url))
            response.raise_for_status()

            for revision in response.json().get("revision") or []:
                submitted_at = _parse_iso(revision.get("created"))
                if since and submitted_at and submitted_at <= since:
                    continue

                files: list[IncomingFile] = []
                for attachment in _schoology_files(revision):
                    download = attachment.get("download_path") or attachment.get("url")
                    if not download:
                        continue
                    fetched = fetch_attachment(
                        client.get, download, headers=self._headers(connection, "GET", download)
                    )
                    files.append(
                        IncomingFile(
                            path=str(attachment.get("filename") or "attachment"),
                            data=fetched.content,
                        )
                    )

                body = str(revision.get("body") or "").strip()
                if body and not files:
                    files.append(
                        IncomingFile(path="submission.html", data=body.encode("utf-8"))
                    )
                if not files:
                    continue

                submissions.append(
                    FetchedSubmission(
                        external_ref=f"schoology:{item}:{revision.get('revision_id')}",
                        files=files,
                        external_learner_id=str(revision.get("uid", "")),
                        assignment_ref=str(item),
                        submitted_at=submitted_at,
                        metadata={
                            "schoology_revision": revision.get("revision_id"),
                            "schoology_late": revision.get("late"),
                            "schoology_draft": revision.get("draft"),
                        },
                    )
                )
        return submissions

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        config = connection.config
        enrollment = payload.get("external_enrollment_id") or payload.get("external_learner_id")
        if not enrollment:
            return DeliveryResult(delivered=False, detail="no enrollment id in payload")

        url = f"{self._base(connection)}/sections/{config['section_id']}/grades"
        body = {
            "grades": {
                "grade": [
                    {
                        "type": "assignment",
                        "assignment_id": config["grade_item_id"],
                        "enrollment_id": enrollment,
                        "grade": float(payload.get("points", 0)),
                        "comment": str(payload.get("summary", ""))[:4000],
                    }
                ]
            }
        }
        with httpx.Client(timeout=HTTP_TIMEOUT, follow_redirects=True) as client:
            response = client.put(url, json=body, headers=self._headers(connection, "PUT", url))
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


def _schoology_files(revision: dict) -> list[dict]:
    attachments = revision.get("attachments") or {}
    files = (attachments.get("files") or {}).get("file") or []
    return [item for item in files if isinstance(item, dict)]


__all__ = [
    "BrightspaceConnector",
    "SchoologyConnector",
    "ValenceAuth",
    "oauth1_base_string",
    "oauth1_header",
    "valence_signature",
]
