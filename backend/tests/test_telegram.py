from __future__ import annotations

import json
import re

import pytest

from gradellm.integrations.base import connector_registry
from gradellm.integrations.models import Connection
from gradellm.integrations.providers import register_all
from gradellm.integrations.providers.telegram import (
    BotApi,
    TelegramError,
    format_event,
    split_message,
)
from gradellm.submissions.models import Learner
from tests.test_connectors import VendorServer

register_all()

pytestmark = pytest.mark.django_db

TOKEN = "123456:TEST-BOT-TOKEN"
WEBHOOK_SECRET = "telegram-webhook-secret"


class BotApiFake:
    def __init__(self, token: str = TOKEN) -> None:
        self.token = token
        self.updates: list[dict] = []
        self.files: dict[str, tuple[str, bytes]] = {}
        self.sent: list[dict] = []
        self.webhook: dict | None = None
        self.rate_limit_once = False
        self._message_id = 1000

    def add_file(self, file_id: str, path: str, data: bytes) -> str:
        self.files[file_id] = (path, data)
        return file_id

    def push(self, update: dict) -> dict:
        update.setdefault("update_id", 500 + len(self.updates))
        self.updates.append(update)
        return update

    def messages_to(self, chat_id) -> list[str]:
        return [item["text"] for item in self.sent if item["chat_id"] == chat_id]

    def routes(self):
        return [
            ("POST", r"/bot(?P<token>[^/]+)/(?P<method>\w+)", self._method),
            ("GET", r"/file/bot(?P<token>[^/]+)/(?P<path>.+)", self._download),
        ]

    def _method(self, request):
        if request.match.group("token") != self.token:
            return 401, {"ok": False, "error_code": 401, "description": "Unauthorized"}

        handler = getattr(self, f"_{request.match.group('method')}", None)
        if handler is None:
            return 404, {
                "ok": False,
                "error_code": 404,
                "description": "Not Found: method not found",
            }
        return handler(request.json())

    def _download(self, request):
        if request.match.group("token") != self.token:
            return 401, {"ok": False, "error_code": 401, "description": "Unauthorized"}
        wanted = request.match.group("path")
        for path, data in self.files.values():
            if path == wanted:
                return 200, data
        return 404, {"ok": False, "error_code": 404, "description": "Not Found"}

    def _getMe(self, params):  # noqa: N802
        return 200, {
            "ok": True,
            "result": {"id": 123456, "is_bot": True, "username": "gradellm_test_bot"},
        }

    def _getUpdates(self, params):  # noqa: N802
        offset = int(params.get("offset") or 0)
        pending = [update for update in self.updates if int(update["update_id"]) >= offset][
            : int(params.get("limit") or 100)
        ]
        return 200, {"ok": True, "result": pending}

    def _getFile(self, params):  # noqa: N802
        entry = self.files.get(params.get("file_id"))
        if entry is None:
            return 400, {
                "ok": False,
                "error_code": 400,
                "description": "Bad Request: file not found",
            }
        path, data = entry
        return 200, {
            "ok": True,
            "result": {
                "file_id": params["file_id"],
                "file_unique_id": params["file_id"][:8],
                "file_size": len(data),
                "file_path": path,
            },
        }

    def _sendMessage(self, params):  # noqa: N802
        if self.rate_limit_once:
            self.rate_limit_once = False
            return 429, {
                "ok": False,
                "error_code": 429,
                "description": "Too Many Requests: retry after 1",
                "parameters": {"retry_after": 0.01},
            }
        self._message_id += 1
        self.sent.append(params)
        return 200, {
            "ok": True,
            "result": {
                "message_id": self._message_id,
                "chat": {"id": params["chat_id"]},
                "text": params["text"],
            },
        }

    def _setWebhook(self, params):  # noqa: N802
        self.webhook = params
        return 200, {"ok": True, "result": True, "description": "Webhook was set"}

    def _deleteWebhook(self, params):  # noqa: N802
        self.webhook = None
        return 200, {"ok": True, "result": True}

    def _getWebhookInfo(self, params):  # noqa: N802
        return 200, {
            "ok": True,
            "result": {
                "url": (self.webhook or {}).get("url", ""),
                "has_custom_certificate": False,
                "pending_update_count": 0,
            },
        }


def message(
    text: str = "",
    *,
    message_id: int = 1,
    chat_id: int = 4242,
    user_id: int = 77,
    first_name: str = "Reza",
    **extra,
) -> dict:
    body = {
        "message_id": message_id,
        "date": 1770000000,
        "chat": {"id": chat_id, "type": "private"},
        "from": {
            "id": user_id,
            "is_bot": False,
            "first_name": first_name,
            "username": "reza",
        },
        **extra,
    }
    if text:
        body["text"] = text
    return body


@pytest.fixture
def bot():
    return BotApiFake()


@pytest.fixture
def telegram(tenant, assignment, bot):
    with VendorServer(bot.routes()) as server:
        connection = Connection.objects.create(
            tenant=tenant,
            connector="telegram_bot",
            label="course-bot",
            config={
                "api_base": server.url,
                "default_assignment": assignment.slug,
                "auto_evaluate": False,
                "long_poll_timeout": 1,
                "retry_base_delay": 0.001,
            },
            credentials={"bot_token": TOKEN, "webhook_secret": WEBHOOK_SECRET},
        )
        yield connection, bot, server


@pytest.fixture
def connector():
    return connector_registry.get("telegram_bot")


class TestBotApi:
    def test_get_me_confirms_the_token(self, telegram, connector):
        connection, _bot, _server = telegram
        assert connector.check(connection) == {
            "id": 123456,
            "username": "gradellm_test_bot",
        }

    def test_a_wrong_token_raises_with_the_api_error_code(self, telegram, connector):
        connection, _bot, _server = telegram
        connection.credentials = {"bot_token": "nope"}
        with pytest.raises(TelegramError) as raised:
            connector.check(connection)
        assert raised.value.code == 401

    def test_a_file_is_resolved_then_downloaded(self, telegram):
        connection, bot, _server = telegram
        bot.add_file("F-1", "documents/file_7.py", b"print('hi')\n")
        api = BotApi.for_connection(connection)
        assert api.download("F-1") == b"print('hi')\n"
        assert api.download("missing") is None

    def test_the_long_poll_timeout_is_sent_to_telegram(self, telegram, connector):
        connection, bot, server = telegram
        bot.push({"message": message("hello")})
        connector.fetch(connection)
        sent = json.loads(server.received("getUpdates")[0].body)
        assert sent["timeout"] == 1
        assert sent["allowed_updates"] == ["message", "edited_message", "channel_post"]


class TestLongPolling:
    def test_documents_photos_and_voice_all_become_submissions(self, telegram, connector):
        connection, bot, _server = telegram
        bot.add_file("D-1", "documents/solution.py", b"def add(a, b):\n    return a + b\n")
        bot.add_file("P-1", "photos/page.jpg", b"\xff\xd8\xff\xe0jpeg")
        bot.add_file("V-1", "voice/note.ogg", b"OggS...")

        bot.push(
            {
                "message": message(
                    message_id=11,
                    document={"file_id": "D-1", "file_name": "solution.py", "file_size": 32},
                    caption="my answer",
                )
            }
        )
        bot.push(
            {
                "message": message(
                    message_id=12,
                    photo=[
                        {"file_id": "P-0", "file_unique_id": "small", "width": 90},
                        {"file_id": "P-1", "file_unique_id": "large", "width": 1280},
                    ],
                )
            }
        )
        bot.push({"message": message(message_id=13, voice={"file_id": "V-1", "duration": 4})})

        fetched = connector.fetch(connection)

        assert [item.external_ref for item in fetched] == [
            "tgbot:4242:11",
            "tgbot:4242:12",
            "tgbot:4242:13",
        ]
        assert fetched[0].files[0].path == "solution.py"
        assert b"def add" in fetched[0].files[0].data
        assert fetched[0].metadata["caption"] == "my answer"
        assert fetched[1].files[0].path == "photo-large.jpg"
        assert fetched[2].files[0].path.endswith(".ogg")
        assert fetched[0].learner_name == "Reza"
        assert fetched[0].external_learner_id == "77"

    def test_the_offset_advances_so_updates_are_not_replayed(self, telegram, connector):
        connection, bot, _server = telegram
        bot.push({"update_id": 900, "message": message("x = 1")})

        assert len(connector.fetch(connection)) == 1
        connection.refresh_from_db()
        assert connection.sync_state["offset"] == 901
        assert connector.fetch(connection) == []

    def test_a_pasted_fenced_block_is_named_after_its_language(self, telegram, connector):
        connection, bot, _server = telegram
        bot.push({"message": message("```python\ndef add(a, b):\n    return a + b\n```")})
        fetched = connector.fetch(connection)

        assert fetched[0].files[0].path == "submission.py"
        content = fetched[0].files[0].data.decode()
        assert content.startswith("def add")
        assert "```" not in content

    def test_an_album_arrives_as_one_submission(self, telegram, connector):
        connection, bot, _server = telegram
        bot.add_file("A-1", "photos/p1.jpg", b"one")
        bot.add_file("A-2", "photos/p2.jpg", b"two")
        for index, file_id in enumerate(("A-1", "A-2"), start=20):
            bot.push(
                {
                    "message": message(
                        message_id=index,
                        media_group_id="9911",
                        photo=[{"file_id": file_id, "file_unique_id": file_id, "width": 800}],
                    )
                }
            )

        fetched = connector.fetch(connection)
        assert len(fetched) == 1
        assert [item.data for item in fetched[0].files] == [b"one", b"two"]
        assert fetched[0].metadata["media_group"] == "9911"

    def test_receipt_is_acknowledged_in_the_chat(self, telegram, connector):
        connection, bot, _server = telegram
        bot.push({"message": message("x = 1")})
        connector.fetch(connection)
        assert "1 file(s) received" in bot.messages_to(4242)[0]


class TestCommands:
    def test_start_without_a_code_explains_the_bot(self, telegram, connector):
        connection, bot, _server = telegram
        bot.push({"message": message("/start")})
        assert connector.fetch(connection) == []
        assert "/submit" in bot.messages_to(4242)[0]

    def test_start_with_a_code_binds_the_telegram_account_to_a_learner(
        self, telegram, connector, learner
    ):
        connection, bot, _server = telegram
        connection.config = {**connection.config, "bind_codes": {"JOIN-77": learner.email}}
        connection.save()

        bot.push({"message": message("/start JOIN-77")})
        connector.fetch(connection)

        learner.refresh_from_db()
        assert learner.external_ids["telegram_bot"] == "77"
        assert "Ada Lovelace" in bot.messages_to(4242)[0]

        connection.refresh_from_db()
        assert connection.config["bind_codes"] == {}
        assert connection.sync_state["chats"]["77"] == 4242

    def test_an_unknown_code_is_refused_without_creating_a_learner(self, telegram, connector):
        connection, bot, _server = telegram
        before = Learner.objects.count()
        bot.push({"message": message("/start WRONG")})
        connector.fetch(connection)

        assert Learner.objects.count() == before
        assert "not valid" in bot.messages_to(4242)[0]

    def test_submit_chooses_the_assignment_for_the_next_file(
        self, telegram, connector, assignment
    ):
        connection, bot, _server = telegram
        connection.assignment_map = {"week-2": assignment.slug}
        connection.save()

        bot.push({"message": message(f"/submit@gradellm_test_bot {assignment.slug}")})
        connector.fetch(connection)
        connection.refresh_from_db()
        assert connection.sync_state["active"]["4242"] == assignment.slug

        bot.push({"message": message("x = 1", message_id=31)})
        fetched = connector.fetch(connection)
        assert fetched[0].assignment_ref == assignment.slug

    def test_submit_offers_only_the_assignments_that_resolve(self, telegram, connector):
        connection, bot, _server = telegram
        bot.push({"message": message("/submit not-a-real-assignment")})
        connector.fetch(connection)
        reply = bot.messages_to(4242)[0]
        assert "I do not know" in reply
        assert "inventory" in reply

    def test_status_reports_the_latest_submission(
        self, telegram, connector, learner, assignment
    ):
        from gradellm.integrations.tasks import ingest_fetched

        connection, bot, _server = telegram
        learner.external_ids = {"telegram_bot": "77"}
        learner.save()

        bot.push({"message": message("x = 1", message_id=41)})
        ingest_fetched(connection, connector.fetch(connection))

        bot.push({"message": message("/status", message_id=42)})
        connector.fetch(connection)

        status = [text for text in bot.messages_to(4242) if "Latest submission" in text]
        assert status, bot.messages_to(4242)
        assert "Inventory tracker" in status[0]

    def test_status_asks_an_unknown_sender_to_sign_in(self, telegram, connector):
        connection, bot, _server = telegram
        bot.push({"message": message("/status")})
        connector.fetch(connection)
        assert "/start" in bot.messages_to(4242)[0]

    def test_an_unknown_command_is_answered_rather_than_ignored(self, telegram, connector):
        connection, bot, _server = telegram
        bot.push({"message": message("/dance")})
        connector.fetch(connection)
        assert "do not know that command" in bot.messages_to(4242)[0]


class TestWebhookMode:
    def test_configure_and_remove_register_with_telegram(self, telegram, connector):
        connection, bot, _server = telegram
        assert connector.configure_webhook(connection, "https://grade.example/hook/1") is True
        assert bot.webhook["url"] == "https://grade.example/hook/1"
        assert bot.webhook["secret_token"] == WEBHOOK_SECRET
        assert bot.webhook["allowed_updates"] == ["message", "edited_message", "channel_post"]
        connection.refresh_from_db()
        assert connection.config["use_webhook"] is True

        assert connector.remove_webhook(connection) is True
        assert bot.webhook is None
        connection.refresh_from_db()
        assert connection.config["use_webhook"] is False

    def test_a_pushed_update_with_the_right_secret_is_processed(self, telegram, connector):
        connection, _bot, _server = telegram
        body = json.dumps({"update_id": 1, "message": message("x = 1")}).encode()
        fetched = connector.handle_webhook(
            connection,
            headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
            body=body,
        )
        assert len(fetched) == 1
        assert fetched[0].files[0].data == b"x = 1"

    def test_a_wrong_secret_is_dropped_even_on_the_older_route(self, telegram, connector):
        connection, _bot, _server = telegram
        body = json.dumps({"update_id": 1, "message": message("x = 1")}).encode()
        assert (
            connector.handle_webhook(
                connection,
                headers={"X-Telegram-Bot-Api-Secret-Token": "guessed"},
                body=body,
            )
            == []
        )

    def test_the_framework_refuses_a_bad_secret_and_audits_it(self, telegram):
        from gradellm.integrations.webhooks import errors
        from gradellm.integrations.webhooks.framework import receive
        from gradellm.integrations.webhooks.models import WebhookDelivery

        connection, _bot, _server = telegram
        body = json.dumps({"update_id": 2, "message": message("x = 1")}).encode()

        refused = receive(
            connection.id,
            headers={"X-Telegram-Bot-Api-Secret-Token": "guessed"},
            body=body,
        )
        assert refused.http_status == 401
        assert refused.body["error"]["code"] == errors.INVALID_SIGNATURE

        accepted = receive(
            connection.id,
            headers={"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET},
            body=body,
        )
        assert accepted.http_status == 200
        assert accepted.body["ingested"] == 1
        assert (
            WebhookDelivery.objects.filter(status=WebhookDelivery.Status.REJECTED).count() == 1
        )

    def test_a_redelivered_update_does_not_ingest_twice(self, telegram):
        from gradellm.integrations.webhooks.framework import receive
        from gradellm.submissions.models import Submission

        connection, _bot, _server = telegram
        body = json.dumps({"update_id": 3, "message": message("x = 1", message_id=99)}).encode()
        headers = {"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET}

        first = receive(connection.id, headers=headers, body=body)
        second = receive(connection.id, headers=headers, body=body)

        assert first.body["ingested"] == 1
        assert second.body["duplicate"] is True
        assert Submission.objects.filter(external_ref="tgbot:4242:99").count() == 1


class TestFormatting:
    def test_html_is_escaped_so_a_learner_name_cannot_inject_markup(self):
        from gradellm.integrations.providers.telegram import RunContext

        text = format_event(
            "grade.released",
            {"points": 50, "max_points": 100, "letter": "<b>C</b>"},
            language="en",
            context=RunContext(assignment="A & B <script>"),
        )
        assert "A &amp; B &lt;script&gt;" in text
        assert "&lt;b&gt;C&lt;/b&gt;" in text

    def test_persian_output_uses_persian_digits_and_a_jalali_date(self):
        from gradellm.integrations.providers.persian import parse_datetime
        from gradellm.integrations.providers.telegram import RunContext

        text = format_event(
            "grade.released",
            {"points": 87.5, "max_points": 100, "letter": "B+", "passed": True},
            language="fa",
            context=RunContext(
                assignment="تمرین اول",
                criteria=[("درستی", 36.0, 40.0)],
                submitted_at=parse_datetime("۱۴۰۴/۰۵/۲۱ ۱۴:۳۰"),
            ),
        )
        assert "نمره اعلام شد" in text
        assert "۸۷٫۵/۱۰۰" in text
        assert "۸۸٪" in text
        assert "نتیجه: قبول" in text
        assert "مرداد ۱۴۰۴" in text
        assert "درستی" in text

    def test_review_escalations_carry_their_reasons(self):
        from gradellm.integrations.providers.telegram import RunContext

        text = format_event(
            "run.needs_review",
            {"points": 40, "confidence": 0.41, "reasons": ["judges disagreed"]},
            language="en",
            context=RunContext(),
        )
        assert "Held for review" in text
        assert "Confidence: 41%" in text
        assert "• judges disagreed" in text

    def test_long_messages_split_on_line_boundaries(self):
        text = "\n".join(f"<b>line {index}</b>" for index in range(600))
        chunks = split_message(text, limit=500)

        assert len(chunks) > 1
        assert all(len(chunk) <= 500 for chunk in chunks)
        assert "\n".join(chunks) == text
        assert all(chunk.count("<b>") == chunk.count("</b>") for chunk in chunks)


class TestDelivery:
    def test_a_grade_reaches_the_chat_the_learner_spoke_from(
        self, telegram, connector, learner
    ):
        connection, bot, _server = telegram
        learner.external_ids = {"telegram_bot": "77"}
        learner.save()
        connection.sync_state = {"chats": {"77": 4242}}
        connection.save()

        result = connector.deliver(
            connection,
            event="grade.released",
            payload={
                "external_learner_id": "77",
                "points": 91.0,
                "max_points": 100,
                "letter": "A-",
                "passed": True,
            },
        )
        assert result.delivered is True
        text = bot.messages_to(4242)[0]
        assert "Grade released" in text
        assert "91/100 (91%)" in re.sub(r"</?[a-z]+>", "", text)
        assert bot.sent[0]["parse_mode"] == "HTML"

    def test_delivery_without_a_bound_chat_is_reported_not_silently_dropped(
        self, telegram, connector
    ):
        connection, _bot, _server = telegram
        result = connector.deliver(
            connection, event="grade.released", payload={"points": 1, "max_points": 10}
        )
        assert result.delivered is False
        assert "no Telegram chat" in result.detail

    def test_a_rate_limit_is_honoured_and_the_message_still_arrives(self, telegram, connector):
        connection, bot, _server = telegram
        connection.config = {**connection.config, "notify_chat_id": 555}
        connection.save()
        bot.rate_limit_once = True

        result = connector.deliver(
            connection,
            event="run.completed",
            payload={"points": 70, "max_points": 100},
        )
        assert result.delivered is True
        assert len(bot.messages_to(555)) == 1

    def test_a_revoked_bot_is_not_retried(self, telegram, connector, monkeypatch):
        from gradellm.integrations.providers import telegram as telegram_module

        connection, bot, server = telegram
        connection.config = {**connection.config, "notify_chat_id": 555}
        connection.save()

        attempts = {"n": 0}
        original = telegram_module.BotApi.request

        def counted(self, method, params=None, *, http_timeout=None):
            if method == "sendMessage":
                attempts["n"] += 1
            return original(self, method, params, http_timeout=http_timeout)

        monkeypatch.setattr(telegram_module.BotApi, "request", counted)
        monkeypatch.setattr(
            BotApiFake,
            "_sendMessage",
            lambda self, params: (
                403,
                {"ok": False, "error_code": 403, "description": "Forbidden: bot was blocked"},
            ),
        )

        result = connector.deliver(
            connection, event="grade.released", payload={"points": 1, "max_points": 10}
        )
        assert result.delivered is False
        assert attempts["n"] == 1
        assert "blocked" in result.detail


class TestEndToEnd:
    def test_update_to_submission_to_run_to_grade_to_message(
        self, tenant, assignment, connector, bot, capsys
    ):
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.integrations.registry import notify_connectors
        from gradellm.integrations.tasks import ingest_fetched
        from gradellm.scoring.models import Grade
        from gradellm.submissions.models import Submission

        source = (
            "def total(items):\n"
            '    """Sum the quantities of every item."""\n'
            "    return sum(item.quantity for item in items)\n"
        )
        bot.add_file("E-1", "documents/inventory.py", source.encode())

        with VendorServer(bot.routes()) as server:
            connection = Connection.objects.create(
                tenant=tenant,
                connector="telegram_bot",
                label="e2e-bot",
                config={
                    "api_base": server.url,
                    "default_assignment": assignment.slug,
                    "auto_evaluate": True,
                    "retry_base_delay": 0.001,
                },
                credentials={"bot_token": TOKEN},
                subscribed_events=["grade.released"],
            )

            bot.push(
                {
                    "update_id": 7000,
                    "message": message(
                        message_id=501,
                        chat_id=8899,
                        user_id=31337,
                        first_name="Sara",
                        document={"file_id": "E-1", "file_name": "inventory.py"},
                    ),
                }
            )

            fetched = connector.fetch(connection)
            assert len(fetched) == 1

            created = ingest_fetched(connection, fetched)
            submission = created[0]
            run = EvaluationRun.objects.get(submission=submission)
            grade = Grade.objects.get(run=run)

            grade.released_at = run.finished_at
            grade.save(update_fields=["released_at", "updated_at"])
            delivered = notify_connectors(
                tenant,
                event="grade.released",
                payload={
                    "run_id": str(run.id),
                    "points": grade.total_points,
                    "max_points": grade.max_points,
                    "letter": grade.letter,
                    "passed": grade.passed,
                },
            )

        assert Submission.objects.filter(external_ref="tgbot:8899:501").count() == 1
        assert submission.learner.display_name == "Sara"
        assert submission.learner.external_ids == {"telegram_bot": "31337"}
        assert run.status in ("completed", "needs_review")
        assert delivered == 1

        graded = [text for text in bot.messages_to(8899) if "Grade released" in text]
        assert graded, bot.messages_to(8899)
        report = graded[0]
        assert assignment.title in report
        assert re.search(r"Score: <b>[\d.]+/100</b>", report)
        assert "Criteria" in report
        assert "Correctness" in report

        with capsys.disabled():
            print("\n--- delivered to Telegram chat 8899 ---")
            print(report)
            print("--- end ---")
