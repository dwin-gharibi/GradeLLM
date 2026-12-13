from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import httpx
import structlog

from gradellm.i18n.text import normalize
from gradellm.integrations.base import BaseConnector, FetchedSubmission, register_connector
from gradellm.integrations.providers.delivery import RETRYABLE_STATUS, RetryPolicy
from gradellm.integrations.providers.persian import parse_datetime
from gradellm.submissions.services import IncomingFile

logger = structlog.get_logger(__name__)

MAX_PAGES = 20
PAGE_SIZE = 100

VERDICTS: dict[str, str] = {
    "accepted": "accepted",
    "ok": "accepted",
    "correct": "accepted",
    "قبول شده": "accepted",
    "قبول": "accepted",
    "درست": "accepted",
    "پذیرفته شد": "accepted",
    "wrong answer": "wrong_answer",
    "wrong": "wrong_answer",
    "پاسخ اشتباه": "wrong_answer",
    "غلط": "wrong_answer",
    "نادرست": "wrong_answer",
    "time limit exceeded": "time_limit",
    "time limit": "time_limit",
    "محدودیت زمان": "time_limit",
    "زمان بیش از حد": "time_limit",
    "memory limit exceeded": "memory_limit",
    "memory limit": "memory_limit",
    "محدودیت حافظه": "memory_limit",
    "runtime error": "runtime_error",
    "خطای زمان اجرا": "runtime_error",
    "خطای اجرا": "runtime_error",
    "compilation error": "compile_error",
    "compile error": "compile_error",
    "خطای کامپایل": "compile_error",
    "خطای ترجمه": "compile_error",
    "presentation error": "presentation_error",
    "خطای قالب": "presentation_error",
    "partially correct": "partial",
    "partial": "partial",
    "نمره جزیی": "partial",
    "نیمه درست": "partial",
    "judging": "judging",
    "در حال داوری": "judging",
    "pending": "pending",
    "در صف داوری": "pending",
    "queued": "pending",
}

LANGUAGE_EXTENSIONS: dict[str, str] = {
    "python": "py",
    "python3": "py",
    "python 3": "py",
    "py": "py",
    "pypy": "py",
    "c++": "cpp",
    "cpp": "cpp",
    "gnu c++": "cpp",
    "c": "c",
    "gnu c": "c",
    "java": "java",
    "javascript": "js",
    "node.js": "js",
    "typescript": "ts",
    "c#": "cs",
    "go": "go",
    "golang": "go",
    "kotlin": "kt",
    "rust": "rs",
    "ruby": "rb",
    "php": "php",
    "swift": "swift",
    "scala": "scala",
    "r": "r",
    "sql": "sql",
    "haskell": "hs",
    "matlab": "m",
    "scratch": "sb3",
    "text": "txt",
}

_CODE_KEYS = ("code", "source_code", "source", "content", "answer")
_AUTHOR_KEYS = ("user", "participant", "student", "owner", "submitter")
_VERDICT_KEYS = ("verdict", "status", "result", "judge_status", "state")
_TIME_KEYS = ("submitted_at", "created_at", "created", "date", "submit_time", "time")
_ATTACHMENT_KEYS = ("files", "attachments", "uploaded_files")


@dataclass(slots=True)
class JsonApiClient:
    base: str
    token: str
    scheme: str = "Token"
    timeout: float = 45.0
    max_pages: int = MAX_PAGES
    policy: RetryPolicy = field(default_factory=RetryPolicy)

    @classmethod
    def for_connection(cls, connection) -> JsonApiClient:
        config = connection.config or {}
        return cls(
            base=str(config.get("base_url", "")).rstrip("/"),
            token=(connection.credentials or {}).get("api_token", ""),
            scheme=str(config.get("auth_scheme", "Token")),
            timeout=float(config.get("http_timeout", 45.0)),
            max_pages=int(config.get("max_pages", MAX_PAGES)),
            policy=RetryPolicy.from_config(config),
        )

    def open(self) -> httpx.Client:
        headers = {"Accept": "application/json", "Accept-Language": "fa,en;q=0.8"}
        if self.token:
            headers["Authorization"] = f"{self.scheme} {self.token}".strip()
        return httpx.Client(base_url=self.base, timeout=self.timeout, headers=headers)

    def get(self, client: httpx.Client, url: str, params: dict | None = None):
        response = None
        for attempt in range(1, self.policy.attempts + 1):
            response = client.get(url, params=params)
            if response.status_code not in RETRYABLE_STATUS:
                break
            if attempt == self.policy.attempts:
                break
            delay = self.policy.backoff(attempt)
            logger.info(
                "quera.retrying", url=url, status=response.status_code, delay=round(delay, 3)
            )
            if delay:
                time.sleep(delay)
        return response

    def paginate(self, path: str, params: dict) -> Iterator[dict]:
        with self.open() as client:
            url: str | None = path
            page_params: dict | None = dict(params)
            for _ in range(self.max_pages):
                if not url:
                    return
                response = self.get(client, url, page_params)
                if response is None or response.status_code >= 400:
                    raise RuntimeError(
                        f"{self.base}{path} returned "
                        f"{response.status_code if response else 'no response'}"
                    )
                payload = response.json()
                if isinstance(payload, list):
                    yield from (row for row in payload if isinstance(row, dict))
                    return

                rows = payload.get("results")
                if rows is None:
                    rows = payload.get("data") or []
                yield from (row for row in rows if isinstance(row, dict))

                url = payload.get("next")
                page_params = None

    def download(self, url: str) -> bytes | None:
        from urllib.parse import urlparse

        from gradellm.integrations import egress

        if urlparse(url).scheme:
            egress.check(url, purpose="download attachment")
        with self.open() as client:
            response = client.get(url, follow_redirects=False)
        if response.status_code >= 400:
            logger.warning("quera.attachment_failed", url=url, status=response.status_code)
            return None
        return response.content


def canonical_verdict(raw: object) -> str:
    if raw is None:
        return "unknown"
    key = normalize(str(raw)).strip().lower()
    if key in VERDICTS:
        return VERDICTS[key]
    for candidate, canonical in VERDICTS.items():
        if key.startswith(candidate):
            return canonical
    return "unknown"


def extension_for(language: object) -> str:
    key = normalize(str(language or "")).strip().lower()
    if key in LANGUAGE_EXTENSIONS:
        return LANGUAGE_EXTENSIONS[key]
    for name, extension in LANGUAGE_EXTENSIONS.items():
        if key.startswith(name):
            return extension
    return "txt"


def first_of(entry: dict, keys: tuple[str, ...], default=None):
    for key in keys:
        value = entry.get(key)
        if value not in (None, "", [], {}):
            return value
    return default


def author_of(entry: dict) -> dict:
    author = first_of(entry, _AUTHOR_KEYS, {})
    return author if isinstance(author, dict) else {"id": author}


def display_name(author: dict) -> str:
    for key in ("display_name", "full_name", "name", "username"):
        value = author.get(key)
        if value:
            return str(value)
    first = author.get("first_name") or ""
    last = author.get("last_name") or ""
    return f"{first} {last}".strip()


@register_connector
class QueraJudgeConnector(BaseConnector):
    name = "quera_judge"
    title = "Quera (judge submissions)"
    version = "1.0.0"
    is_source = True
    is_sink = False
    required_config = ("base_url",)
    secret_config = ("api_token",)

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        config = connection.config or {}
        client = JsonApiClient.for_connection(connection)
        if not client.base:
            logger.warning("quera.no_base_url", connection=str(connection.id))
            return []

        state = dict(connection.sync_state or {})
        cursor = state.get("cursor")
        params: dict = {config.get("page_size_param", "limit"): PAGE_SIZE}
        for key, param in (
            ("contest_id", "contest"),
            ("problem_id", "problem"),
            ("course_id", "course"),
        ):
            if config.get(key):
                params[config.get(f"{key}_param", param)] = config[key]
        if cursor:
            params[config.get("cursor_param", "since_id")] = cursor

        submissions: list[FetchedSubmission] = []
        newest = cursor
        for entry in client.paginate(
            config.get("submissions_path", "/api/v1/submissions/"), params
        ):
            identifier = entry.get("id") or entry.get("pk")
            if identifier is None:
                continue
            if _already_seen(identifier, cursor):
                continue

            submitted_at = parse_datetime(first_of(entry, _TIME_KEYS))
            if since and submitted_at and submitted_at <= since:
                continue

            fetched = self._to_submission(connection, client, entry, submitted_at)
            if fetched is not None:
                submissions.append(fetched)
                newest = _advance(newest, identifier)

        if newest is not None and newest != cursor:
            connection.sync_state = {**state, "cursor": newest}
            connection.save(update_fields=["sync_state", "updated_at"])
        return submissions

    def _to_submission(
        self, connection, client: JsonApiClient, entry: dict, submitted_at
    ) -> FetchedSubmission | None:
        identifier = entry.get("id") or entry.get("pk")
        language = entry.get("language") or entry.get("lang") or ""
        files: list[IncomingFile] = []

        code = first_of(entry, _CODE_KEYS)
        if code:
            files.append(
                IncomingFile(
                    path=f"solution.{extension_for(language)}",
                    data=str(code).encode("utf-8"),
                    metadata={"quera_language": str(language)},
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
            if data is not None:
                files.append(
                    IncomingFile(
                        path=str(
                            attachment.get("name") or attachment.get("filename") or "attachment"
                        ),
                        data=data,
                    )
                )

        if not files:
            return None

        author = author_of(entry)
        problem = entry.get("problem") if isinstance(entry.get("problem"), dict) else {}
        raw_verdict = first_of(entry, _VERDICT_KEYS)
        return FetchedSubmission(
            external_ref=f"quera:{identifier}",
            files=files,
            learner_name=display_name(author),
            learner_email=str(author.get("email", "")),
            external_learner_id=str(author.get("id", "")),
            assignment_ref=str(problem.get("id", entry.get("problem_id", ""))),
            submitted_at=submitted_at,
            metadata={
                "quera_submission_id": identifier,
                "quera_language": str(language),
                "quera_verdict": canonical_verdict(raw_verdict),
                "quera_verdict_raw": str(raw_verdict or ""),
                "quera_score": entry.get("score"),
                "quera_problem": problem.get("title") or problem.get("name") or "",
                "quera_contest": _contest_of(entry),
                "quera_tests": _test_results(entry),
            },
        )


def _attachments(entry: dict) -> list[dict]:
    found = first_of(entry, _ATTACHMENT_KEYS, [])
    if not isinstance(found, list):
        return []
    return [item for item in found if isinstance(item, dict)]


def _contest_of(entry: dict) -> str:
    contest = entry.get("contest")
    if isinstance(contest, dict):
        return str(contest.get("title") or contest.get("name") or contest.get("id") or "")
    return str(contest or "")


def _test_results(entry: dict) -> list[dict]:
    tests = entry.get("tests") or entry.get("test_results") or entry.get("testcases") or []
    if not isinstance(tests, list):
        return []
    normalised = []
    for index, test in enumerate(tests[:200], start=1):
        if not isinstance(test, dict):
            continue
        normalised.append(
            {
                "number": test.get("number", test.get("index", index)),
                "verdict": canonical_verdict(first_of(test, _VERDICT_KEYS)),
                "score": test.get("score"),
                "time_ms": test.get("time_ms", test.get("time")),
                "memory_kb": test.get("memory_kb", test.get("memory")),
            }
        )
    return normalised


def _already_seen(identifier, cursor) -> bool:
    if cursor is None:
        return False
    try:
        return int(identifier) <= int(cursor)
    except (TypeError, ValueError):
        return False


def _advance(newest, identifier):
    if newest is None:
        return identifier
    try:
        return identifier if int(identifier) > int(newest) else newest
    except (TypeError, ValueError):
        return identifier


__all__ = [
    "LANGUAGE_EXTENSIONS",
    "VERDICTS",
    "JsonApiClient",
    "QueraJudgeConnector",
    "canonical_verdict",
    "extension_for",
]
