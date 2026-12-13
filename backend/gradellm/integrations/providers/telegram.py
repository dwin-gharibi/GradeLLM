from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field

import httpx
import structlog

from gradellm.integrations.base import (
    BaseConnector,
    DeliveryResult,
    FetchedSubmission,
    register_connector,
)
from gradellm.integrations.providers.delivery import (
    CircuitBreaker,
    Outcome,
    RetryPolicy,
    deliver_with_retry,
)
from gradellm.integrations.providers.persian import format_jalali, to_persian_digits
from gradellm.integrations.webhooks import signatures
from gradellm.submissions.services import IncomingFile, resolve_learner

logger = structlog.get_logger(__name__)

DEFAULT_API_BASE = "https://api.telegram.org"
POLL_MARGIN_S = 15.0
MESSAGE_LIMIT = 4096
ALLOWED_UPDATES = ("message", "edited_message", "channel_post")

_COMMAND = re.compile(
    r"^/(?P<name>[a-zA-Z_]{1,32})(?:@(?P<bot>[A-Za-z0-9_]{1,64}))?(?:\s+(?P<args>.*))?$",
    re.DOTALL,
)

_MEDIA_KINDS = (
    ("voice", "ogg"),
    ("audio", "mp3"),
    ("video", "mp4"),
    ("video_note", "mp4"),
    ("animation", "mp4"),
)


class TelegramError(RuntimeError):
    def __init__(self, method: str, code: int, description: str) -> None:
        super().__init__(f"{method} failed: {code} {description}")
        self.method = method
        self.code = code
        self.description = description


@dataclass(slots=True)
class BotApi:
    token: str
    base: str = DEFAULT_API_BASE
    timeout: float = 30.0

    @classmethod
    def for_connection(cls, connection) -> BotApi:
        config = connection.config or {}
        credentials = connection.credentials or {}
        return cls(
            token=credentials.get("bot_token") or config.get("bot_token", ""),
            base=str(config.get("api_base") or DEFAULT_API_BASE).rstrip("/"),
            timeout=float(config.get("http_timeout", 30.0)),
        )

    def _url(self, method: str) -> str:
        return f"{self.base}/bot{self.token}/{method}"

    def request(
        self, method: str, params: dict | None = None, *, http_timeout: float | None = None
    ) -> httpx.Response:
        with httpx.Client(timeout=http_timeout or self.timeout) as client:
            return client.post(self._url(method), json=params or {})

    def call(
        self, method: str, params: dict | None = None, *, http_timeout: float | None = None
    ):
        response = self.request(method, params, http_timeout=http_timeout)
        try:
            body = response.json()
        except ValueError:
            raise TelegramError(method, response.status_code, response.text[:200]) from None
        if not body.get("ok"):
            raise TelegramError(
                method,
                int(body.get("error_code", response.status_code)),
                str(body.get("description", "")),
            )
        return body.get("result")

    def get_me(self) -> dict:
        return self.call("getMe") or {}

    def get_updates(self, *, offset: int, limit: int = 100, poll_seconds: int = 0) -> list:
        return (
            self.call(
                "getUpdates",
                {
                    "offset": offset,
                    "limit": limit,
                    "timeout": poll_seconds,
                    "allowed_updates": list(ALLOWED_UPDATES),
                },
                http_timeout=self.timeout + poll_seconds + POLL_MARGIN_S,
            )
            or []
        )

    def download(self, file_id: str) -> bytes | None:
        try:
            info = self.call("getFile", {"file_id": file_id}) or {}
            path = info.get("file_path")
            if not path:
                return None
            with httpx.Client(timeout=max(self.timeout, 60.0)) as client:
                content = client.get(f"{self.base}/file/bot{self.token}/{path}")
            content.raise_for_status()
            return content.content
        except (TelegramError, httpx.HTTPError) as exc:
            logger.warning("telegram.download_failed", file_id=file_id, error=str(exc))
            return None

    def send_message(self, chat_id, text: str, *, reply_to: int | None = None) -> Outcome:
        params: dict = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if reply_to:
            params["reply_parameters"] = {"message_id": reply_to}
        return _outcome(self.request("sendMessage", params))

    def set_webhook(self, url: str, *, secret: str = "", drop_pending: bool = False) -> bool:
        params: dict = {
            "url": url,
            "allowed_updates": list(ALLOWED_UPDATES),
            "drop_pending_updates": drop_pending,
        }
        if secret:
            params["secret_token"] = secret
        return bool(self.call("setWebhook", params))

    def delete_webhook(self, *, drop_pending: bool = False) -> bool:
        return bool(self.call("deleteWebhook", {"drop_pending_updates": drop_pending}))

    def webhook_info(self) -> dict:
        return self.call("getWebhookInfo") or {}


def _outcome(response: httpx.Response) -> Outcome:
    try:
        body = response.json()
    except ValueError:
        body = {}

    if body.get("ok"):
        result = body.get("result")
        message_id = result.get("message_id", "") if isinstance(result, dict) else ""
        return Outcome(ok=True, external_id=str(message_id), status=response.status_code)

    code = int(body.get("error_code", response.status_code))
    retry_after = (body.get("parameters") or {}).get("retry_after")
    return Outcome(
        ok=False,
        detail=str(body.get("description") or response.text)[:500],
        status=code,
        retry_after=float(retry_after) if retry_after else None,
        retryable=code == 429 or code >= 500,
    )


_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        "welcome": (
            "Hello {name}. Send a file, a photo of your work, or paste your code "
            "and I will grade it.\n\n"
            "<b>Commands</b>\n"
            "/submit &lt;assignment&gt; - choose what you are submitting for\n"
            "/status - your latest submission\n"
            "/grade - your latest released grade"
        ),
        "bound": "You are signed in as <b>{learner}</b>. Send your work whenever you are ready.",
        "bad_code": (
            "That sign-in code is not valid, or it has already been used. "
            "Ask your instructor for a new one."
        ),
        "not_bound": (
            "I do not know who you are yet. Send <code>/start &lt;code&gt;</code> "
            "with the code your instructor gave you."
        ),
        "submit_set": "Ready. Your next file will be graded as <b>{assignment}</b>.",
        "submit_unknown": "I do not know <b>{assignment}</b>. Available: {choices}.",
        "submit_missing": "Send <code>/submit &lt;assignment&gt;</code>. Available: {choices}.",
        "no_assignments": "No assignments are configured for this bot yet.",
        "received": "{files} file(s) received. I will message you when it is graded.",
        "status_none": "You have not submitted anything yet.",
        "status": (
            "<b>Latest submission</b>\n"
            "{assignment} - attempt {attempt}, {files} file(s)\n"
            "Received {when}\n"
            "Evaluation: {status}"
        ),
        "grade_none": "No grade has been released to you yet.",
        "unknown_command": "I do not know that command. Try /start, /submit, /status or /grade.",
        "grade_title": "Grade released",
        "review_title": "Held for review",
        "completed_title": "Evaluation finished",
        "score": "Score: <b>{points}/{max_points}</b> ({percent}){letter}",
        "outcome_pass": "Result: passed",
        "outcome_fail": "Result: not passed",
        "confidence": "Confidence: {value}",
        "criteria": "Criteria",
        "feedback": "Feedback",
        "reasons": "Why a human is looking at this",
        "report": "Open the full report",
    },
    "fa": {
        "welcome": (
            "سلام {name}. فایل، عکس کار خود را بفرستید یا کدتان را بچسبانید "
            "تا آن را ارزیابی کنم.\n\n"
            "<b>دستورها</b>\n"
            "/submit &lt;تمرین&gt; — انتخاب تمرینی که برایش می‌فرستید\n"
            "/status — آخرین ارسال شما\n"
            "/grade — آخرین نمرهٔ اعلام‌شده"
        ),
        "bound": "شما با نام <b>{learner}</b> شناسایی شدید. هر وقت آماده بودید کارتان را بفرستید.",
        "bad_code": (
            "این کد ورود معتبر نیست یا پیش‌تر استفاده شده است. از مدرس خود کد تازه بخواهید."
        ),
        "not_bound": (
            "هنوز نمی‌دانم شما چه کسی هستید. با کدی که مدرستان داده است "
            "<code>/start &lt;کد&gt;</code> را بفرستید."
        ),
        "submit_set": "آماده است. فایل بعدی شما برای <b>{assignment}</b> ارزیابی می‌شود.",
        "submit_unknown": "تمرین <b>{assignment}</b> را نمی‌شناسم. گزینه‌ها: {choices}.",
        "submit_missing": (
            "دستور <code>/submit &lt;تمرین&gt;</code> را بفرستید. گزینه‌ها: {choices}."
        ),
        "no_assignments": "هنوز هیچ تمرینی برای این ربات تنظیم نشده است.",
        "received": "{files} فایل دریافت شد. پس از ارزیابی به شما خبر می‌دهم.",
        "status_none": "هنوز چیزی نفرستاده‌اید.",
        "status": (
            "<b>آخرین ارسال</b>\n"
            "{assignment} — تلاش {attempt}، {files} فایل\n"
            "دریافت‌شده در {when}\n"
            "وضعیت ارزیابی: {status}"
        ),
        "grade_none": "هنوز نمره‌ای برای شما اعلام نشده است.",
        "unknown_command": "این دستور را نمی‌شناسم. /start، /submit، /status یا /grade را امتحان کنید.",
        "grade_title": "نمره اعلام شد",
        "review_title": "برای بازبینی نگه داشته شد",
        "completed_title": "ارزیابی تمام شد",
        "score": "نمره: <b>{points}/{max_points}</b> ({percent}){letter}",
        "outcome_pass": "نتیجه: قبول",
        "outcome_fail": "نتیجه: قبول نشد",
        "confidence": "اطمینان: {value}",
        "criteria": "معیارها",
        "feedback": "بازخورد",
        "reasons": "دلیل بازبینی انسانی",
        "report": "مشاهدهٔ گزارش کامل",
    },
}


def _language(connection) -> str:
    language = str((connection.config or {}).get("language", "en")).lower()
    return language if language in _STRINGS else "en"


def _say(language: str, key: str, **kwargs) -> str:
    return _STRINGS[language][key].format(**kwargs)


def _file_slug(media: dict) -> str:
    return str(media.get("file_unique_id") or media.get("file_id") or "attachment")


def _number(value: float, language: str, *, digits: int = 1) -> str:
    text = f"{value:.{digits}f}"
    if digits:
        text = text.rstrip("0").rstrip(".")
    if language != "fa":
        return text
    return to_persian_digits(text).replace(".", "\u066b")


def _percent(value: float, language: str) -> str:
    text = f"{value:.0%}"
    return to_persian_digits(text).replace("%", "٪") if language == "fa" else text


def escape(text: object) -> str:
    return html.escape(str(text), quote=False)


def split_message(text: str, limit: int = MESSAGE_LIMIT) -> list[str]:
    if len(text) <= limit:
        return [text]

    chunks: list[str] = []
    current = ""
    for line in text.split("\n"):
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit and current:
            chunks.append(current)
            current = line
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


@dataclass(slots=True)
class RunContext:
    assignment: str = ""
    learner_id: str = ""
    external_learner_id: str = ""
    criteria: list[tuple[str, float, float]] = field(default_factory=list)
    summary: str = ""
    submitted_at: object | None = None


def load_run_context(payload: dict, *, tenant_id=None) -> RunContext:
    from gradellm.evaluation.models import EvaluationRun

    run_id = payload.get("run_id")
    if not run_id:
        return RunContext()

    runs = EvaluationRun.objects.filter(id=run_id)
    if tenant_id is not None:
        runs = runs.filter(tenant_id=tenant_id, grade__released_at__isnull=False)
    run = runs.select_related("submission__assignment", "submission__learner").first()
    if run is None:
        return RunContext()

    learner = run.submission.learner
    external_ids = (learner.external_ids or {}) if learner else {}
    context = RunContext(
        assignment=run.submission.assignment.title,
        learner_id=str(learner.id) if learner else "",
        external_learner_id=external_ids.get("telegram_bot", ""),
        submitted_at=run.submission.submitted_at,
        criteria=[
            (score.criterion.title, score.points, score.max_points)
            for score in run.criterion_scores.select_related("criterion").all()[:12]
        ],
    )
    report = getattr(run, "feedback_report", None)
    if report is not None:
        context.summary = report.summary
    return context


def format_event(event: str, payload: dict, *, language: str, context: RunContext) -> str:
    titles = {
        "grade.released": "grade_title",
        "run.needs_review": "review_title",
        "run.completed": "completed_title",
    }
    lines = [f"<b>{escape(_say(language, titles.get(event, 'completed_title')))}</b>"]
    if context.assignment:
        lines.append(escape(context.assignment))

    points = float(payload.get("points") or 0.0)
    max_points = float(payload.get("max_points") or 0.0)
    if max_points:
        letter = payload.get("letter") or ""
        lines.append(
            _say(
                language,
                "score",
                points=_number(points, language),
                max_points=_number(max_points, language, digits=0),
                percent=_percent(points / max_points, language),
                letter=f" · {escape(letter)}" if letter else "",
            )
        )
        if "passed" in payload:
            lines.append(
                _say(language, "outcome_pass" if payload.get("passed") else "outcome_fail")
            )

    if event == "run.needs_review" and payload.get("confidence") is not None:
        lines.append(
            _say(
                language,
                "confidence",
                value=_percent(float(payload.get("confidence") or 0.0), language),
            )
        )

    reasons = [str(reason) for reason in payload.get("reasons") or []][:5]
    if reasons:
        lines += ["", f"<b>{escape(_say(language, 'reasons'))}</b>"]
        lines += [f"• {escape(reason)}" for reason in reasons]

    if context.criteria:
        lines += ["", f"<b>{escape(_say(language, 'criteria'))}</b>"]
        lines += [
            f"• {escape(title)} — {_number(got, language)}/"
            f"{_number(possible, language, digits=0)}"
            for title, got, possible in context.criteria
        ]

    if context.summary:
        lines += [
            "",
            f"<b>{escape(_say(language, 'feedback'))}</b>",
            escape(context.summary[:1500]),
        ]

    if language == "fa" and context.submitted_at is not None:
        lines += ["", escape(format_jalali(context.submitted_at))]

    url = payload.get("report_url")
    if url:
        lines += ["", f'<a href="{escape(url)}">{escape(_say(language, "report"))}</a>']

    return "\n".join(lines)


@register_connector
class TelegramBotConnector(BaseConnector):
    name = "telegram_bot"
    title = "Telegram bot (conversational)"
    version = "1.0.0"
    is_source = True
    is_sink = True
    events = ("run.completed", "run.needs_review", "grade.released", "submission.received")
    required_config = ("bot_token",)
    secret_config = ("bot_token", "webhook_secret")
    supports_webhook = True
    webhook_scheme = "shared_secret"
    webhook_secret_key = "webhook_secret"
    webhook_signature_header = "X-Telegram-Bot-Api-Secret-Token"

    def check(self, connection) -> dict:
        me = BotApi.for_connection(connection).get_me()
        return {"id": me.get("id"), "username": me.get("username")}

    def configure_webhook(self, connection, url: str, *, drop_pending: bool = False) -> bool:
        api = BotApi.for_connection(connection)
        secret = (connection.credentials or {}).get("webhook_secret", "")
        result = api.set_webhook(url, secret=secret, drop_pending=drop_pending)
        connection.config = {**(connection.config or {}), "use_webhook": True}
        connection.save(update_fields=["config", "updated_at"])
        return result

    def remove_webhook(self, connection, *, drop_pending: bool = False) -> bool:
        result = BotApi.for_connection(connection).delete_webhook(drop_pending=drop_pending)
        connection.config = {**(connection.config or {}), "use_webhook": False}
        connection.save(update_fields=["config", "updated_at"])
        return result

    def fetch(self, connection, *, since=None) -> list[FetchedSubmission]:
        api = BotApi.for_connection(connection)
        if not api.token:
            logger.warning("telegram.no_token", connection=str(connection.id))
            return []

        config = connection.config or {}
        state = dict(connection.sync_state or {})
        updates = api.get_updates(
            offset=int(state.get("offset", 0)),
            limit=int(config.get("poll_limit", 100)),
            poll_seconds=int(config.get("long_poll_timeout", 0)),
        )
        if not updates:
            return []

        state["offset"] = max(int(update.get("update_id", 0)) for update in updates) + 1
        connection.sync_state = state
        connection.save(update_fields=["sync_state", "updated_at"])
        return self._process(connection, updates, api=api)

    def handle_webhook(
        self, connection, *, headers: dict, body: bytes
    ) -> list[FetchedSubmission]:
        secret = (connection.credentials or {}).get(self.webhook_secret_key, "")
        if secret:
            verification = signatures.verify(
                self.webhook_scheme,
                secret=secret,
                headers=headers,
                body=body,
                header=self.webhook_signature_header,
            )
            if not verification.valid:
                logger.warning(
                    "telegram.webhook_rejected",
                    connection=str(connection.id),
                    reason=verification.reason,
                )
                return []

        try:
            update = json.loads(body or b"{}")
        except json.JSONDecodeError:
            logger.warning("telegram.webhook_bad_json", connection=str(connection.id))
            return []
        if not isinstance(update, dict):
            return []
        return self._process(connection, [update], api=BotApi.for_connection(connection))

    def deliver(self, connection, *, event: str, payload: dict) -> DeliveryResult:
        api = BotApi.for_connection(connection)
        if not api.token:
            return DeliveryResult(delivered=False, detail="no bot token configured")

        context = (
            load_run_context(payload, tenant_id=connection.tenant_id)
            if event == "grade.released"
            else RunContext()
        )
        chat_id = self._chat_for(connection, payload, context)
        if not chat_id:
            return DeliveryResult(
                delivered=False, detail="no Telegram chat is bound to this learner"
            )

        text = format_event(event, payload, language=_language(connection), context=context)
        policy = RetryPolicy.from_config(connection.config or {})
        breaker = CircuitBreaker.for_connection(connection)

        external_id = ""
        for chunk in split_message(text):
            outcome = deliver_with_retry(
                lambda _attempt, body=chunk: api.send_message(chat_id, body),
                policy=policy,
                breaker=breaker,
                label="telegram_bot",
            )
            if not outcome.ok:
                return DeliveryResult(delivered=False, detail=outcome.detail)
            external_id = outcome.external_id
        return DeliveryResult(delivered=True, external_id=external_id)

    def _process(self, connection, updates: list, *, api: BotApi) -> list[FetchedSubmission]:
        language = _language(connection)
        state = dict(connection.sync_state or {})
        dirty = False

        groups: dict[str, list[dict]] = {}
        singles: list[dict] = []

        for update in updates:
            message = (
                update.get("message")
                or update.get("edited_message")
                or update.get("channel_post")
            )
            if not isinstance(message, dict):
                continue

            sender = message.get("from") or {}
            chat_id = (message.get("chat") or {}).get("id")
            if sender.get("id") and chat_id is not None:
                chats = dict(state.get("chats") or {})
                if chats.get(str(sender["id"])) != chat_id:
                    chats[str(sender["id"])] = chat_id
                    state["chats"] = chats
                    dirty = True

            text = message.get("text") or ""
            if text.startswith("/"):
                if self._handle_command(connection, message, api=api, state=state):
                    dirty = True
                continue

            group_id = message.get("media_group_id")
            if group_id:
                groups.setdefault(str(group_id), []).append(message)
            else:
                singles.append(message)

        fetched: list[FetchedSubmission] = []
        for message in singles:
            built = self._build(connection, [message], api=api, state=state)
            if built:
                fetched.append(built)
        for messages in groups.values():
            built = self._build(connection, messages, api=api, state=state)
            if built:
                fetched.append(built)

        if fetched and connection.config.get("acknowledge_receipt", True):
            for submission in fetched:
                api.send_message(
                    submission.metadata["chat_id"],
                    _say(language, "received", files=len(submission.files)),
                )

        if dirty:
            connection.sync_state = state
            connection.save(update_fields=["sync_state", "updated_at"])
        return fetched

    def _build(
        self, connection, messages: list[dict], *, api: BotApi, state: dict
    ) -> FetchedSubmission | None:
        first = messages[0]
        sender = first.get("from") or {}
        chat_id = (first.get("chat") or {}).get("id")

        files: list[IncomingFile] = []
        for message in messages:
            files.extend(self._files_from(message, api=api))
        if not files:
            return None

        active = (state.get("active") or {}).get(str(chat_id), "")
        caption = first.get("caption") or ""
        return FetchedSubmission(
            external_ref=f"tgbot:{chat_id}:{first.get('message_id')}",
            files=files,
            learner_name=_display_name(sender),
            external_learner_id=str(sender.get("id", "")),
            assignment_ref=active or connection.config.get("default_assignment", ""),
            metadata={
                "chat_id": chat_id,
                "caption": caption,
                "telegram_username": sender.get("username", ""),
                "media_group": first.get("media_group_id", ""),
            },
        )

    def _files_from(self, message: dict, *, api: BotApi) -> list[IncomingFile]:
        files: list[IncomingFile] = []

        document = message.get("document")
        if document:
            data = api.download(document["file_id"])
            if data is not None:
                files.append(IncomingFile(path=document.get("file_name", "upload"), data=data))

        photos = message.get("photo") or []
        if photos:
            data = api.download(photos[-1]["file_id"])
            if data is not None:
                files.append(
                    IncomingFile(path=f"photo-{_file_slug(photos[-1])}.jpg", data=data)
                )

        for key, extension in _MEDIA_KINDS:
            media = message.get(key)
            if not media:
                continue
            data = api.download(media["file_id"])
            if data is not None:
                name = media.get("file_name") or f"{key}-{_file_slug(media)}.{extension}"
                files.append(IncomingFile(path=name, data=data))

        text = message.get("text") or message.get("caption") or ""
        if text.strip() and not files:
            files.append(
                IncomingFile(path=_pasted_name(text), data=_strip_fence(text).encode())
            )
        return files

    def _handle_command(self, connection, message: dict, *, api: BotApi, state: dict) -> bool:
        match = _COMMAND.match((message.get("text") or "").strip())
        if not match:
            return False

        name = match.group("name").lower()
        args = (match.group("args") or "").strip()
        chat_id = (message.get("chat") or {}).get("id")
        sender = message.get("from") or {}
        language = _language(connection)

        handlers = {
            "start": self._command_start,
            "submit": self._command_submit,
            "status": self._command_status,
            "grade": self._command_grade,
        }
        handler = handlers.get(name)
        if handler is None:
            api.send_message(chat_id, _say(language, "unknown_command"))
            return False

        reply, dirty = handler(
            connection, state=state, sender=sender, chat_id=chat_id, args=args
        )
        if reply:
            for chunk in split_message(reply):
                api.send_message(chat_id, chunk, reply_to=message.get("message_id"))
        return dirty

    def _command_start(self, connection, *, state, sender, chat_id, args) -> tuple[str, bool]:
        language = _language(connection)
        if not args:
            learner = self._learner_for(connection, sender)
            if learner is not None:
                return _say(language, "bound", learner=escape(learner.display_name)), False
            return (
                _say(language, "welcome", name=escape(sender.get("first_name", ""))).strip(),
                False,
            )

        codes = dict((connection.config or {}).get("bind_codes") or {})
        entry = codes.pop(args.strip(), None)
        if entry is None:
            return _say(language, "bad_code"), False

        details = entry if isinstance(entry, dict) else {"email": str(entry)}
        learner = resolve_learner(
            tenant=connection.tenant,
            display_name=details.get("name", "") or _display_name(sender),
            email=details.get("email", ""),
            external_id=str(sender.get("id", "")),
            source="telegram_bot",
        )
        if learner is not None and str(sender.get("id", "")):
            external_ids = dict(learner.external_ids or {})
            if external_ids.get("telegram_bot") != str(sender["id"]):
                external_ids["telegram_bot"] = str(sender["id"])
                learner.external_ids = external_ids
                learner.save(update_fields=["external_ids", "updated_at"])

        connection.config = {**(connection.config or {}), "bind_codes": codes}
        connection.save(update_fields=["config", "updated_at"])
        chats = dict(state.get("chats") or {})
        chats[str(sender.get("id", ""))] = chat_id
        state["chats"] = chats
        name = learner.display_name if learner else _display_name(sender)
        return _say(language, "bound", learner=escape(name)), True

    def _command_submit(self, connection, *, state, sender, chat_id, args) -> tuple[str, bool]:
        language = _language(connection)
        config = connection.config or {}
        choices = sorted(
            {
                *(connection.assignment_map or {}),
                *({config.get("default_assignment")} - {None, ""}),
            }
        )
        if not choices:
            return _say(language, "no_assignments"), False

        rendered = ", ".join(f"<code>{escape(choice)}</code>" for choice in choices)
        if not args:
            return _say(language, "submit_missing", choices=rendered), False
        if args not in choices:
            return (
                _say(language, "submit_unknown", assignment=escape(args), choices=rendered),
                False,
            )

        active = dict(state.get("active") or {})
        active[str(chat_id)] = args
        state["active"] = active
        return _say(language, "submit_set", assignment=escape(args)), True

    def _command_status(self, connection, *, state, sender, chat_id, args) -> tuple[str, bool]:
        from gradellm.submissions.models import Submission

        language = _language(connection)
        learner = self._learner_for(connection, sender)
        if learner is None:
            return _say(language, "not_bound"), False

        submission = (
            Submission.objects.filter(tenant=connection.tenant, learner=learner)
            .select_related("assignment")
            .order_by("-submitted_at")
            .first()
        )
        if submission is None:
            return _say(language, "status_none"), False

        run = submission.runs.order_by("-created_at").first()
        when = (
            format_jalali(submission.submitted_at)
            if language == "fa"
            else submission.submitted_at.strftime("%Y-%m-%d %H:%M UTC")
        )
        return (
            _say(
                language,
                "status",
                assignment=escape(submission.assignment.title),
                attempt=_number(submission.attempt, language, digits=0),
                files=_number(submission.assets.count(), language, digits=0),
                when=escape(when),
                status=escape(run.status if run else "-"),
            ),
            False,
        )

    def _command_grade(self, connection, *, state, sender, chat_id, args) -> tuple[str, bool]:
        from gradellm.scoring.models import Grade

        language = _language(connection)
        learner = self._learner_for(connection, sender)
        if learner is None:
            return _say(language, "not_bound"), False

        grade = (
            Grade.objects.filter(
                tenant=connection.tenant,
                run__submission__learner=learner,
                released_at__isnull=False,
            )
            .select_related("run")
            .order_by("-released_at")
            .first()
        )
        if grade is None:
            return _say(language, "grade_none"), False

        payload = {
            "run_id": str(grade.run_id),
            "points": grade.total_points,
            "max_points": grade.max_points,
            "letter": grade.letter,
            "passed": grade.passed,
        }
        return (
            format_event(
                "grade.released",
                payload,
                language=language,
                context=load_run_context(payload),
            ),
            False,
        )

    def _learner_for(self, connection, sender: dict):
        from gradellm.submissions.models import Learner

        user_id = str(sender.get("id", ""))
        if not user_id:
            return None
        return Learner.objects.filter(
            tenant=connection.tenant, external_ids__telegram_bot=user_id
        ).first()

    def _chat_for(self, connection, payload: dict, context: RunContext):
        if payload.get("chat_id"):
            return payload["chat_id"]

        chats = (connection.sync_state or {}).get("chats") or {}
        for candidate in (payload.get("external_learner_id"), context.external_learner_id):
            if candidate and str(candidate) in chats:
                return chats[str(candidate)]
        return (connection.config or {}).get("notify_chat_id")


def _display_name(sender: dict) -> str:
    parts = [sender.get("first_name"), sender.get("last_name")]
    return " ".join(part for part in parts if part) or sender.get("username", "")


def _strip_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith("```"):
        return text
    lines = stripped.splitlines()
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    return "\n".join(lines[1:])


def _pasted_name(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        tag = stripped.splitlines()[0][3:].strip().lower()
        extensions = {
            "python": "py",
            "py": "py",
            "javascript": "js",
            "js": "js",
            "typescript": "ts",
            "java": "java",
            "c": "c",
            "cpp": "cpp",
            "c++": "cpp",
            "go": "go",
            "rust": "rs",
            "sql": "sql",
            "html": "html",
            "css": "css",
            "json": "json",
        }
        if tag in extensions:
            return f"submission.{extensions[tag]}"
    return "submission.txt"


__all__ = [
    "ALLOWED_UPDATES",
    "BotApi",
    "RunContext",
    "TelegramBotConnector",
    "TelegramError",
    "escape",
    "format_event",
    "load_run_context",
    "split_message",
]
