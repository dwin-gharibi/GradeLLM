from __future__ import annotations

import base64
from datetime import UTC, datetime
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import structlog

from gradellm.integrations import egress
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


def _parse_iso(value: str | None):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@register_connector
class CanvasConnector(BaseConnector):
    name = "canvas"
    title = "Canvas LMS"
    is_source = True
    is_sink = True
    events = ("grade.released",)
    required_config = ("base_url", "course_id")
    secret_config = ("access_token",)

    def _client(self, connection) -> httpx.Client:
        return httpx.Client(
            base_url=connection.config["base_url"].rstrip("/"),
            timeout=HTTP_TIMEOUT,
            headers={
                "Authorization": f"Bearer {connection.credentials.get('access_token', '')}"
            },
        )

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        course = connection.config["course_id"]
        assignment_id = connection.config.get("assignment_id")
        if not assignment_id or not str(assignment_id).strip():
            raise ValueError("Set the Canvas assignment_id before syncing.")

        submissions: list[FetchedSubmission] = []
        with self._client(connection) as client:
            response = client.get(
                f"/api/v1/courses/{course}/assignments/{assignment_id}/submissions",
                params={"per_page": PAGE_LIMIT, "include[]": "user"},
            )
            response.raise_for_status()

            for entry in response.json():
                submitted_at = _parse_iso(entry.get("submitted_at"))
                if since and submitted_at and submitted_at <= since:
                    continue

                files: list[IncomingFile] = []
                for attachment in entry.get("attachments", []) or []:
                    url = attachment.get("url")
                    if not url:
                        continue
                    download = fetch_attachment(
                        httpx.get, url, timeout=HTTP_TIMEOUT, follow_redirects=True
                    )
                    files.append(
                        IncomingFile(
                            path=attachment.get("filename", "attachment"),
                            data=download.content,
                        )
                    )

                body = entry.get("body")
                if body and not files:
                    files.append(
                        IncomingFile(path="submission.html", data=body.encode("utf-8"))
                    )
                if not files:
                    continue

                user = entry.get("user") or {}
                submissions.append(
                    FetchedSubmission(
                        external_ref=f"canvas:{assignment_id}:{entry.get('id')}",
                        files=files,
                        learner_name=user.get("name", ""),
                        learner_email=user.get("email", ""),
                        external_learner_id=str(entry.get("user_id", "")),
                        assignment_ref=str(assignment_id),
                        submitted_at=submitted_at,
                        metadata={
                            "attempt": entry.get("attempt"),
                            "late": entry.get("late"),
                            "workflow_state": entry.get("workflow_state"),
                        },
                    )
                )
        return submissions

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        course = connection.config["course_id"]
        assignment_id = connection.config.get("assignment_id")
        user_id = payload.get("external_learner_id")
        if not (assignment_id and user_id):
            return DeliveryResult(delivered=False, detail="missing assignment or learner id")

        with self._client(connection) as client:
            response = client.put(
                f"/api/v1/courses/{course}/assignments/{assignment_id}/submissions/{user_id}",
                json={
                    "submission": {"posted_grade": payload.get("points", 0)},
                    "comment": {"text_comment": payload.get("summary", "")[:5000]},
                },
            )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


def _classroom_turn_in(entry: dict) -> datetime | None:
    latest = None
    for event in entry.get("submissionHistory") or []:
        state = event.get("stateHistory") or {}
        if state.get("state") != "TURNED_IN":
            continue
        value = state.get("stateTimestamp")
        timestamp = _parse_iso(value) if isinstance(value, str) else None
        if timestamp and timestamp.tzinfo and (latest is None or timestamp > latest):
            latest = timestamp
    return latest


@register_connector
class GoogleClassroomConnector(BaseConnector):
    name = "google_classroom"
    title = "Google Classroom"
    is_source = True
    is_sink = True
    events = ("grade.released",)
    required_config = ("course_id", "coursework_id")
    secret_config = ("access_token", "refresh_token", "client_id", "client_secret")

    CLASSROOM = "https://classroom.googleapis.com/v1"
    DRIVE = "https://www.googleapis.com/drive/v3"

    def _token(self, connection) -> str:
        credentials = connection.credentials
        refresh_token = credentials.get("refresh_token")
        if not refresh_token:
            return credentials.get("access_token", "")

        response = httpx.post(
            "https://oauth2.googleapis.com/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_token,
                "client_id": credentials.get("client_id", ""),
                "client_secret": credentials.get("client_secret", ""),
            },
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            logger.warning("google.refresh_failed", status=response.status_code)
            return credentials.get("access_token", "")

        token = response.json().get("access_token", "")
        connection.credentials = {**credentials, "access_token": token}
        connection.save(update_fields=["credentials", "updated_at"])
        return token

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        token = self._token(connection)
        course = connection.config["course_id"]
        coursework = connection.config["coursework_id"]

        submissions: list[FetchedSubmission] = []
        with httpx.Client(
            timeout=HTTP_TIMEOUT, headers={"Authorization": f"Bearer {token}"}
        ) as client:
            response = client.get(
                f"{self.CLASSROOM}/courses/{course}/courseWork/{coursework}/studentSubmissions",
                params={"pageSize": PAGE_LIMIT, "states": "TURNED_IN"},
            )
            response.raise_for_status()

            for entry in response.json().get("studentSubmissions", []):
                files: list[IncomingFile] = []
                attachments = (entry.get("assignmentSubmission") or {}).get("attachments", [])
                for attachment in attachments:
                    drive_file = attachment.get("driveFile")
                    if not drive_file:
                        continue
                    content = self._download_drive_file(client, drive_file["id"])
                    files.append(
                        IncomingFile(path=drive_file.get("title", "file"), data=content)
                    )
                if not files:
                    continue

                submissions.append(
                    FetchedSubmission(
                        external_ref=f"gclass:{coursework}:{entry.get('id')}",
                        files=files,
                        external_learner_id=str(entry.get("userId", "")),
                        assignment_ref=str(coursework),
                        submitted_at=_classroom_turn_in(entry),
                        metadata={"late": entry.get("late"), "state": entry.get("state")},
                    )
                )
        return submissions

    def _download_drive_file(self, client, file_id: str) -> bytes:
        url = f"{self.DRIVE}/files/{file_id}"
        metadata = fetch_attachment(client.get, url, params={"fields": "mimeType,name"})
        mime = metadata.json().get("mimeType", "")

        export_map = {
            "application/vnd.google-apps.document": "application/pdf",
            "application/vnd.google-apps.presentation": "application/pdf",
            "application/vnd.google-apps.spreadsheet": (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        }
        if mime in export_map:
            response = fetch_attachment(
                client.get, f"{url}/export", params={"mimeType": export_map[mime]}
            )
        else:
            response = fetch_attachment(client.get, url, params={"alt": "media"})
        return response.content

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        token = self._token(connection)
        course = connection.config["course_id"]
        coursework = connection.config["coursework_id"]
        submission_id = payload.get("external_submission_id")
        if not submission_id:
            return DeliveryResult(delivered=False, detail="no external submission id")

        with httpx.Client(
            timeout=HTTP_TIMEOUT, headers={"Authorization": f"Bearer {token}"}
        ) as client:
            response = client.patch(
                f"{self.CLASSROOM}/courses/{course}/courseWork/{coursework}"
                f"/studentSubmissions/{submission_id}",
                params={"updateMask": "assignedGrade,draftGrade"},
                json={
                    "assignedGrade": payload.get("points", 0),
                    "draftGrade": payload.get("points", 0),
                },
            )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


@register_connector
class LtiAgsConnector(BaseConnector):
    name = "lti_ags"
    title = "LTI 1.3 (Assignment & Grade Services)"
    is_sink = True
    events = ("grade.released",)
    required_config = ("lineitem_url", "token_url", "client_id")
    secret_config = ("private_key", "key_id", "deployment_id")
    required_credentials = ("private_key",)

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        user_id = payload.get("external_learner_id")
        if not user_id:
            return DeliveryResult(delivered=False, detail="no LTI user id in payload")

        token = self._access_token(connection)
        if not token:
            return DeliveryResult(delivered=False, detail="could not obtain an AGS token")

        lineitem = urlsplit(connection.config["lineitem_url"])
        scores = lineitem._replace(path=lineitem.path.rstrip("/") + "/scores").geturl()
        body = {
            "userId": user_id,
            "scoreGiven": payload.get("points", 0),
            "scoreMaximum": payload.get("max_points", 100),
            "comment": payload.get("summary", "")[:2000],
            "timestamp": datetime.now(UTC).isoformat(),
            "activityProgress": "Completed",
            "gradingProgress": "FullyGraded",
        }
        transport, pinned = egress.client(
            scores,
            timeout=HTTP_TIMEOUT,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/vnd.ims.lis.v1.score+json",
            },
        )
        with transport as client:
            response = client.post(pinned, json=body)
        if not response.is_success:
            return DeliveryResult(
                delivered=False, detail=f"AGS score HTTP {response.status_code}"
            )
        return DeliveryResult(delivered=True)

    def _access_token(self, connection) -> str:
        try:
            import jwt
        except ImportError:
            logger.warning("lti.pyjwt_missing")
            return ""

        config, credentials = connection.config, connection.credentials
        private_key = credentials.get("private_key")
        if not private_key:
            return ""

        now = int(datetime.now(UTC).timestamp())
        assertion = jwt.encode(
            {
                "iss": config["client_id"],
                "sub": config["client_id"],
                "aud": config["token_url"],
                "iat": now,
                "exp": now + 300,
                "jti": str(uuid4()),
            },
            private_key,
            algorithm="RS256",
            headers={"kid": credentials.get("key_id", "gradellm")},
        )

        transport, pinned = egress.client(config["token_url"], timeout=HTTP_TIMEOUT)
        with transport as client:
            response = client.post(
                pinned,
                data={
                    "grant_type": "client_credentials",
                    "client_assertion_type": (
                        "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
                    ),
                    "client_assertion": assertion,
                    "scope": "https://purl.imsglobal.org/spec/lti-ags/scope/score",
                },
            )
        if not response.is_success:
            logger.warning("lti.token_failed", status=response.status_code)
            return ""
        return response.json().get("access_token", "")


@register_connector
class JunioraConnector(BaseConnector):
    name = "juniora"
    title = "Juniora"
    is_source = True
    is_sink = True
    events = ("grade.released",)
    required_config = ("base_url",)
    secret_config = ("api_token",)

    def _client(self, connection) -> httpx.Client:
        return httpx.Client(
            base_url=connection.config["base_url"].rstrip("/"),
            timeout=HTTP_TIMEOUT,
            headers={
                "Authorization": f"Bearer {connection.credentials.get('api_token', '')}",
                "Accept": "application/json",
            },
        )

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        cursor = connection.sync_state.get("cursor")
        params = {"limit": PAGE_LIMIT}
        if connection.config.get("course_id"):
            params["course"] = connection.config["course_id"]
        if cursor:
            params["since_id"] = cursor

        submissions: list[FetchedSubmission] = []
        newest = cursor
        with self._client(connection) as client:
            response = client.get("/api/v1/submissions", params=params)
            response.raise_for_status()
            payload = response.json()

            for entry in payload.get("results", payload.get("data", [])):
                newest = entry.get("id", newest)
                files: list[IncomingFile] = []

                if entry.get("content"):
                    extension = entry.get("language") or "txt"
                    files.append(
                        IncomingFile(
                            path=f"submission.{extension}",
                            data=str(entry["content"]).encode("utf-8"),
                        )
                    )
                for attachment in entry.get("attachments", []) or []:
                    url = attachment.get("url") or attachment.get("download_url")
                    if not url:
                        continue
                    download = fetch_attachment(client.get, url)
                    files.append(
                        IncomingFile(
                            path=attachment.get("filename", "attachment"),
                            data=download.content,
                        )
                    )
                if not files:
                    continue

                student = entry.get("student") or entry.get("user") or {}
                submissions.append(
                    FetchedSubmission(
                        external_ref=f"juniora:{entry.get('id')}",
                        files=files,
                        learner_name=student.get("name", student.get("display_name", "")),
                        learner_email=student.get("email", ""),
                        external_learner_id=str(student.get("id", "")),
                        assignment_ref=str(entry.get("assignment_id", "")),
                        submitted_at=_parse_iso(entry.get("submitted_at")),
                        metadata={"language": entry.get("language")},
                    )
                )

        if newest and newest != cursor:
            connection.sync_state = {**connection.sync_state, "cursor": newest}
            connection.save(update_fields=["sync_state", "updated_at"])
        return submissions

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        submission_ref = payload.get("external_submission_id")
        if not submission_ref:
            return DeliveryResult(delivered=False, detail="no external submission id")

        with self._client(connection) as client:
            response = client.post(
                f"/api/v1/submissions/{submission_ref}/grade",
                json={
                    "score": payload.get("points", 0),
                    "max_score": payload.get("max_points", 100),
                    "feedback": payload.get("summary", ""),
                },
            )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)


@register_connector
class BlackboardConnector(BaseConnector):
    name = "blackboard"
    title = "Blackboard Learn"
    is_source = True
    is_sink = True
    events = ("grade.released",)
    required_config = ("base_url", "course_id", "column_id")
    secret_config = ("client_id", "client_secret")

    def _token(self, connection) -> str:
        base = connection.config["base_url"].rstrip("/")
        credentials = connection.credentials
        basic = base64.b64encode(
            f"{credentials.get('client_id', '')}:{credentials.get('client_secret', '')}".encode()
        ).decode()
        response = httpx.post(
            f"{base}/learn/api/public/v1/oauth2/token",
            data={"grant_type": "client_credentials"},
            headers={"Authorization": f"Basic {basic}"},
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            logger.warning("blackboard.token_failed", status=response.status_code)
            return ""
        return response.json().get("access_token", "")

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        token = self._token(connection)
        if not token:
            return []

        base = connection.config["base_url"].rstrip("/")
        course = connection.config["course_id"]
        column = connection.config["column_id"]

        submissions: list[FetchedSubmission] = []
        with httpx.Client(
            timeout=HTTP_TIMEOUT, headers={"Authorization": f"Bearer {token}"}
        ) as client:
            response = client.get(
                f"{base}/learn/api/public/v2/courses/{course}/gradebook/columns/{column}/attempts",
                params={"limit": PAGE_LIMIT},
            )
            response.raise_for_status()

            for attempt in response.json().get("results", []):
                text = (attempt.get("studentSubmission") or "").strip()
                if not text:
                    continue
                submissions.append(
                    FetchedSubmission(
                        external_ref=f"bb:{column}:{attempt.get('id')}",
                        files=[IncomingFile(path="submission.html", data=text.encode("utf-8"))],
                        external_learner_id=str(attempt.get("userId", "")),
                        assignment_ref=str(column),
                        submitted_at=_parse_iso(attempt.get("created")),
                        metadata={"status": attempt.get("status")},
                    )
                )
        return submissions

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        token = self._token(connection)
        user_id = payload.get("external_learner_id")
        if not (token and user_id):
            return DeliveryResult(delivered=False, detail="no token or learner id")

        base = connection.config["base_url"].rstrip("/")
        course = connection.config["course_id"]
        column = connection.config["column_id"]
        response = httpx.patch(
            f"{base}/learn/api/public/v2/courses/{course}/gradebook/columns/{column}"
            f"/users/{user_id}",
            json={
                "score": payload.get("points", 0),
                "feedback": payload.get("summary", "")[:5000],
            },
            headers={"Authorization": f"Bearer {token}"},
            timeout=HTTP_TIMEOUT,
        )
        if response.status_code >= 400:
            return DeliveryResult(delivered=False, detail=response.text[:500])
        return DeliveryResult(delivered=True)
