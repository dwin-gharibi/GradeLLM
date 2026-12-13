from __future__ import annotations

import io
import json
import zipfile

import structlog

from gradellm.integrations.base import BaseConnector, FetchedSubmission, register_connector
from gradellm.integrations.providers.persian import parse_datetime
from gradellm.integrations.providers.quera import (
    JsonApiClient,
    author_of,
    display_name,
    extension_for,
    first_of,
)
from gradellm.submissions.services import IncomingFile

logger = structlog.get_logger(__name__)

PAGE_SIZE = 100

SCRATCH_SUFFIXES = (".sb3", ".sb2")

_CODE_KEYS = ("code", "source_code", "source", "content", "answer", "solution")
_TIME_KEYS = ("submitted_at", "created_at", "created", "date", "submit_time")
_ATTACHMENT_KEYS = ("files", "attachments", "project_files", "uploads")


@register_connector
class JunioraClassroomConnector(BaseConnector):
    name = "juniora_classroom"
    title = "Juniora (class exercises)"
    version = "1.0.0"
    is_source = True
    is_sink = False
    required_config = ("base_url",)
    secret_config = ("api_token",)

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        config = connection.config or {}
        client = JsonApiClient.for_connection(connection)
        if not client.base:
            logger.warning("juniora.no_base_url", connection=str(connection.id))
            return []

        state = dict(connection.sync_state or {})
        seen = set(state.get("seen") or [])
        params: dict = {"limit": PAGE_SIZE}
        for key, param in (("class_id", "class"), ("exercise_id", "exercise")):
            if config.get(key):
                params[config.get(f"{key}_param", param)] = config[key]

        submissions: list[FetchedSubmission] = []
        ingested: list[str] = []
        path = config.get("submissions_path", "/api/v1/submissions/")
        for entry in client.paginate(path, params):
            identifier = str(entry.get("id") or entry.get("pk") or "")
            if not identifier or identifier in seen:
                continue

            submitted_at = parse_datetime(first_of(entry, _TIME_KEYS))
            if since and submitted_at and submitted_at <= since:
                continue

            fetched = self._to_submission(connection, client, entry, submitted_at)
            if fetched is None:
                continue
            submissions.append(fetched)
            ingested.append(identifier)

        if ingested:
            keep = int(config.get("seen_history", 5000))
            connection.sync_state = {**state, "seen": sorted(seen | set(ingested))[-keep:]}
            connection.save(update_fields=["sync_state", "updated_at"])
        return submissions

    def _to_submission(
        self, connection, client: JsonApiClient, entry: dict, submitted_at
    ) -> FetchedSubmission | None:
        identifier = str(entry.get("id") or entry.get("pk") or "")
        language = entry.get("language") or entry.get("lang") or ""
        files: list[IncomingFile] = []

        code = first_of(entry, _CODE_KEYS)
        if code:
            files.append(
                IncomingFile(
                    path=f"solution.{extension_for(language)}",
                    data=str(code).encode("utf-8"),
                    metadata={"juniora_language": str(language)},
                )
            )

        for attachment in _attachments(entry):
            url = (
                attachment.get("url")
                or attachment.get("download_url")
                or attachment.get("file")
            )
            if not url:
                continue
            data = client.download(url)
            if data is None:
                continue
            name = str(
                attachment.get("name") or attachment.get("filename") or f"project-{identifier}"
            )
            files.append(IncomingFile(path=name, data=data))
            files.extend(scratch_program(name, data))

        if not files:
            return None

        author = author_of(entry)
        exercise = entry.get("exercise") if isinstance(entry.get("exercise"), dict) else {}
        return FetchedSubmission(
            external_ref=f"juniora:{identifier}",
            files=files,
            learner_name=display_name(author),
            learner_email=str(author.get("email", "") or ""),
            external_learner_id=str(author.get("id", "")),
            assignment_ref=str(exercise.get("id", entry.get("exercise_id", ""))),
            submitted_at=submitted_at,
            metadata={
                "juniora_submission_id": identifier,
                "juniora_language": str(language),
                "juniora_exercise": exercise.get("title") or exercise.get("name") or "",
                "juniora_class": _class_of(entry),
                "juniora_score": entry.get("score"),
                "juniora_teacher_note": str(entry.get("teacher_note") or ""),
            },
        )


def scratch_program(name: str, data: bytes) -> list[IncomingFile]:
    if not name.lower().endswith(SCRATCH_SUFFIXES):
        return []
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        raw = archive.read("project.json")
    except (zipfile.BadZipFile, KeyError, RuntimeError) as exc:
        logger.warning("juniora.scratch_unreadable", file=name, error=str(exc))
        return []

    try:
        program = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.warning("juniora.scratch_invalid_json", file=name, error=str(exc))
        return []

    stem = name.rsplit("/", 1)[-1].rsplit(".", 1)[0]
    return [
        IncomingFile(
            path=f"{stem}.project.json",
            data=json.dumps(program, ensure_ascii=False).encode("utf-8"),
            metadata={"scratch_project": True, "targets": len(program.get("targets", []))},
        )
    ]


def _attachments(entry: dict) -> list[dict]:
    found = first_of(entry, _ATTACHMENT_KEYS, [])
    if not isinstance(found, list):
        return []
    return [item for item in found if isinstance(item, dict)]


def _class_of(entry: dict) -> str:
    classroom = entry.get("class") or entry.get("classroom") or entry.get("group")
    if isinstance(classroom, dict):
        return str(classroom.get("title") or classroom.get("name") or classroom.get("id") or "")
    return str(classroom or "")


__all__ = ["SCRATCH_SUFFIXES", "JunioraClassroomConnector", "scratch_program"]
