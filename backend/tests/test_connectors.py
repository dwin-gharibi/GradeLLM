from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import re
import threading
import time
import zipfile
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, parse_qsl, quote, urlparse

import pytest

from gradellm.integrations.base import BaseConnector, connector_registry
from gradellm.integrations.models import Connection
from gradellm.integrations.providers import register_all

register_all()

pytestmark = pytest.mark.django_db

NEW_CONNECTORS = {
    "telegram_bot",
    "quera_judge",
    "juniora_classroom",
    "brightspace",
    "schoology",
    "slack_blocks",
    "discord_bot",
    "teams_adaptive",
}


@dataclass
class Recorded:
    method: str
    path: str
    query: dict
    headers: dict
    body: bytes
    match: re.Match | None = None

    def json(self):
        return json.loads(self.body or b"{}")

    def param(self, name: str, default: str = "") -> str:
        values = self.query.get(name)
        return values[0] if values else default


class VendorServer:
    def __init__(self, routes) -> None:
        self.routes = [
            (method, re.compile(pattern), handler) for method, pattern, handler in routes
        ]
        self.requests: list[Recorded] = []
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler_class())
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}"

    def __enter__(self) -> VendorServer:
        self._thread.start()
        return self

    def __exit__(self, *_exc) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)

    def received(self, pattern: str) -> list[Recorded]:
        compiled = re.compile(pattern)
        return [request for request in self.requests if compiled.search(request.path)]

    def _handler_class(server_self):  # noqa: N805
        outer = server_self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args) -> None:
                pass

            def _dispatch(self, method: str) -> None:
                parsed = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else b""
                request = Recorded(
                    method=method,
                    path=parsed.path,
                    query=parse_qs(parsed.query),
                    headers={key.lower(): value for key, value in self.headers.items()},
                    body=body,
                )
                outer.requests.append(request)

                for route_method, pattern, handler in outer.routes:
                    matched = pattern.fullmatch(parsed.path)
                    if route_method == method and matched:
                        request.match = matched
                        status, payload = handler(request)
                        self._respond(status, payload)
                        return
                self._respond(404, {"detail": f"no route for {method} {parsed.path}"})

            def _respond(self, status: int, payload) -> None:
                if isinstance(payload, bytes):
                    data, content_type = payload, "application/octet-stream"
                else:
                    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                    content_type = "application/json"
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:  # noqa: N802
                self._dispatch("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._dispatch("POST")

            def do_PUT(self) -> None:  # noqa: N802
                self._dispatch("PUT")

            def do_PATCH(self) -> None:  # noqa: N802
                self._dispatch("PATCH")

        return Handler


def scratch_archive(project: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("project.json", json.dumps(project, ensure_ascii=False))
        archive.writestr("cd21514d0531fdffb22204e0ec5ed84a.svg", "<svg/>")
    return buffer.getvalue()


class TestRegistry:
    def test_every_new_connector_is_registered(self):
        missing = NEW_CONNECTORS - set(connector_registry.names())
        assert not missing, f"not registered: {sorted(missing)}"

    def test_registering_twice_is_a_no_op(self):
        before = set(connector_registry.names())
        register_all()
        assert set(connector_registry.names()) == before

    def test_each_declares_a_direction_and_a_version(self):
        for name in NEW_CONNECTORS:
            connector = connector_registry.get(name)
            assert connector.is_source or connector.is_sink, name
            assert connector.version != "0.1.0", f"{name} did not set a version"

    def test_each_sink_declares_its_events(self):
        for name in NEW_CONNECTORS:
            connector = connector_registry.get(name)
            if connector.is_sink:
                assert connector.events, name

    def test_webhook_connectors_implement_the_handler(self):
        for name in NEW_CONNECTORS:
            connector = connector_registry.get(name)
            if connector.supports_webhook:
                assert type(connector).handle_webhook is not BaseConnector.handle_webhook

    def test_required_config_is_validated(self):
        brightspace = connector_registry.get("brightspace")
        assert brightspace.validate_config({}) == ["base_url", "org_unit_id", "folder_id"]
        assert (
            brightspace.validate_config({"base_url": "x", "org_unit_id": "1", "folder_id": "2"})
            == []
        )

    def test_secrets_are_masked_for_the_new_connectors(self, tenant):
        connection = Connection.objects.create(
            tenant=tenant,
            connector="quera_judge",
            label="main",
            config={"api_token": "secret", "base_url": "https://quera.example"},
        )
        safe = connection.safe_config()
        assert safe["api_token"] == "********"
        assert safe["base_url"] == "https://quera.example"


class TestPersianCalendar:
    def test_known_conversions(self):
        from datetime import date

        from gradellm.integrations.providers.persian import gregorian_to_jalali

        assert gregorian_to_jalali(date(1979, 2, 11)) == (1357, 11, 22)
        assert gregorian_to_jalali(date(1979, 3, 21)) == (1358, 1, 1)
        assert gregorian_to_jalali(date(2000, 1, 1)) == (1378, 10, 11)
        assert gregorian_to_jalali(date(2024, 3, 20)) == (1403, 1, 1)
        assert gregorian_to_jalali(date(2025, 3, 21)) == (1404, 1, 1)

    def test_round_trips_every_day_for_forty_years(self):
        from datetime import date, timedelta

        from gradellm.integrations.providers.persian import (
            gregorian_to_jalali,
            jalali_to_gregorian,
        )

        day = date(1990, 1, 1)
        while day < date(2030, 1, 1):
            assert jalali_to_gregorian(*gregorian_to_jalali(day)) == day, day
            day += timedelta(days=1)

    def test_leap_years_follow_the_thirty_three_year_cycle(self):
        from gradellm.integrations.providers.persian import is_jalali_leap

        assert is_jalali_leap(1403) is True
        assert is_jalali_leap(1399) is True
        assert is_jalali_leap(1404) is False

    def test_persian_digits_and_jalali_strings_parse(self):
        from gradellm.integrations.providers.persian import parse_datetime

        parsed = parse_datetime("۱۴۰۴/۰۵/۲۱ ۱۴:۳۰")
        assert (parsed.year, parsed.month, parsed.day) == (2025, 8, 12)
        assert parsed.hour == 14
        assert parsed.utcoffset().total_seconds() == 3.5 * 3600

    def test_iso_timestamps_still_parse(self):
        from gradellm.integrations.providers.persian import parse_datetime

        parsed = parse_datetime("2025-08-12T10:00:00Z")
        assert parsed.utcoffset().total_seconds() == 0
        assert parse_datetime("nonsense") is None
        assert parse_datetime(None) is None

    def test_formatting_renders_persian_month_and_digits(self):
        from gradellm.integrations.providers.persian import format_jalali, parse_datetime

        rendered = format_jalali(parse_datetime("۱۴۰۴/۰۵/۲۱ ۱۴:۳۰"))
        assert "مرداد" in rendered
        assert "۱۴۰۴" in rendered
        assert not any(character.isdigit() and character.isascii() for character in rendered)


QUERA_TOKEN = "quera-token-value"


def quera_routes(state: dict):
    def guard(request):
        return request.headers.get("authorization") == f"Token {QUERA_TOKEN}"

    def submissions(request):
        if not guard(request):
            return 401, {"detail": "Invalid token."}
        state["calls"] += 1
        if state.get("fail_first") and state["calls"] == 1:
            return 503, {"detail": "judge is busy"}

        page = int(request.param("page", "1"))
        if page == 1:
            return 200, {
                "count": 3,
                "next": f"{state['url']}/api/v1/submissions/?page=2",
                "previous": None,
                "results": state["page_one"],
            }
        return 200, {
            "count": 3,
            "next": None,
            "previous": f"{state['url']}/api/v1/submissions/",
            "results": state["page_two"],
        }

    def attachment(request):
        return 200, b"print('report')\n"

    return [
        ("GET", r"/api/v1/submissions/", submissions),
        ("GET", r"/media/report\.py", attachment),
    ]


def quera_submission(identifier: int, **overrides) -> dict:
    entry = {
        "id": identifier,
        "code": "def solve():\n    return 42\n",
        "language": "Python 3",
        "verdict": "قبول شده",
        "score": 100,
        "submitted_at": "۱۴۰۴/۰۵/۲۱ ۱۴:۳۰",
        "user": {"id": 900 + identifier, "display_name": "زهرا محمدی", "email": ""},
        "problem": {"id": 77, "title": "مرتب‌سازی درجی"},
        "contest": {"id": 5, "title": "کانتست مقدماتی"},
        "tests": [
            {"number": 1, "verdict": "Accepted", "time_ms": 12},
            {"number": 2, "verdict": "پاسخ اشتباه", "time_ms": 31},
        ],
    }
    entry.update(overrides)
    return entry


class TestQuera:
    def _connection(self, tenant, url, **config):
        return Connection.objects.create(
            tenant=tenant,
            connector="quera_judge",
            label="contest",
            config={"base_url": url, "retry_base_delay": 0.001, **config},
            credentials={"api_token": QUERA_TOKEN},
        )

    def test_fetches_every_page_and_normalises_persian_fields(self, tenant):
        state = {
            "calls": 0,
            "page_one": [quera_submission(101), quera_submission(102)],
            "page_two": [
                quera_submission(
                    103,
                    verdict="Wrong Answer on test 3",
                    language="C++",
                    files=[{"name": "report.py", "url": "/media/report.py"}],
                )
            ],
        }
        with VendorServer(quera_routes(state)) as server:
            state["url"] = server.url
            connection = self._connection(tenant, server.url)
            fetched = connector_registry.get("quera_judge").fetch(connection)

        assert [item.external_ref for item in fetched] == [
            "quera:101",
            "quera:102",
            "quera:103",
        ]
        first = fetched[0]
        assert first.files[0].path == "solution.py"
        assert first.learner_name == "زهرا محمدی"
        assert first.assignment_ref == "77"
        assert (first.submitted_at.year, first.submitted_at.month) == (2025, 8)
        assert first.metadata["quera_verdict"] == "accepted"
        assert first.metadata["quera_verdict_raw"] == "قبول شده"
        assert first.metadata["quera_problem"] == "مرتب‌سازی درجی"
        assert [test["verdict"] for test in first.metadata["quera_tests"]] == [
            "accepted",
            "wrong_answer",
        ]

        third = fetched[2]
        assert third.metadata["quera_verdict"] == "wrong_answer"
        assert third.files[0].path == "solution.cpp"
        assert third.files[1].path == "report.py"
        assert third.files[1].data == b"print('report')\n"

        connection.refresh_from_db()
        assert connection.sync_state["cursor"] == 103

    def test_the_cursor_stops_the_same_submission_arriving_twice(self, tenant):
        state = {"calls": 0, "page_one": [quera_submission(101)], "page_two": []}
        with VendorServer(quera_routes(state)) as server:
            state["url"] = server.url
            connection = self._connection(tenant, server.url)
            connector = connector_registry.get("quera_judge")
            assert len(connector.fetch(connection)) == 1
            assert connector.fetch(connection) == []

    def test_a_busy_judge_is_retried_rather_than_dropped(self, tenant):
        state = {
            "calls": 0,
            "fail_first": True,
            "page_one": [quera_submission(101)],
            "page_two": [],
        }
        with VendorServer(quera_routes(state)) as server:
            state["url"] = server.url
            connection = self._connection(tenant, server.url)
            fetched = connector_registry.get("quera_judge").fetch(connection)

        assert len(fetched) == 1
        assert state["calls"] >= 2, "the 503 should have been retried"

    def test_a_bad_token_fails_loudly(self, tenant):
        state = {"calls": 0, "page_one": [], "page_two": []}
        with VendorServer(quera_routes(state)) as server:
            state["url"] = server.url
            connection = self._connection(tenant, server.url)
            connection.credentials = {"api_token": "wrong"}
            connection.save()
            with pytest.raises(RuntimeError, match="401"):
                connector_registry.get("quera_judge").fetch(connection)

    def test_verdict_vocabulary_covers_both_languages(self):
        from gradellm.integrations.providers.quera import canonical_verdict, extension_for

        assert canonical_verdict("Time Limit Exceeded") == "time_limit"
        assert canonical_verdict("محدودیت حافظه") == "memory_limit"
        assert canonical_verdict("خطای کامپایل") == "compile_error"
        assert canonical_verdict("something new") == "unknown"
        assert extension_for("Python 3.11") == "py"
        assert extension_for("GNU C++ 17") == "cpp"


class TestJuniora:
    def test_a_scratch_project_yields_both_the_archive_and_its_program(self, tenant):
        project = {
            "targets": [
                {"isStage": True, "name": "Stage"},
                {"isStage": False, "name": "بازیگر"},
            ],
            "meta": {"semver": "3.0.0"},
        }
        archive = scratch_archive(project)

        def submissions(request):
            return 200, {
                "count": 1,
                "next": None,
                "results": [
                    {
                        "id": "8f2a",
                        "language": "Scratch",
                        "created_at": "۱۴۰۴/۰۳/۰۱ ۰۹:۰۰",
                        "student": {"id": 412, "name": "امیر رضایی"},
                        "exercise": {"id": 31, "title": "حرکت گربه"},
                        "class": {"id": 3, "title": "کلاس پایه پنجم"},
                        "files": [{"name": "cat.sb3", "url": "/media/cat.sb3"}],
                    }
                ],
            }

        routes = [
            ("GET", r"/api/v1/submissions/", submissions),
            ("GET", r"/media/cat\.sb3", lambda request: (200, archive)),
        ]
        with VendorServer(routes) as server:
            connection = Connection.objects.create(
                tenant=tenant,
                connector="juniora_classroom",
                label="class-5",
                config={"base_url": server.url},
                credentials={"api_token": "t"},
            )
            fetched = connector_registry.get("juniora_classroom").fetch(connection)

        assert len(fetched) == 1
        paths = [item.path for item in fetched[0].files]
        assert paths == ["cat.sb3", "cat.project.json"]
        program = json.loads(fetched[0].files[1].data)
        assert program["targets"][1]["name"] == "بازیگر"
        assert fetched[0].files[1].metadata["targets"] == 2
        assert fetched[0].learner_name == "امیر رضایی"
        assert fetched[0].learner_email == ""
        assert fetched[0].metadata["juniora_class"] == "کلاس پایه پنجم"
        assert fetched[0].submitted_at.year == 2025

        connection.refresh_from_db()
        assert connection.sync_state["seen"] == ["8f2a"]

    def test_a_corrupt_archive_keeps_the_submission_and_drops_the_program(self):
        from gradellm.integrations.providers.juniora import scratch_program

        assert scratch_program("broken.sb3", b"not a zip") == []
        assert scratch_program("essay.pdf", b"%PDF") == []


BRIGHTSPACE = {
    "app_id": "app-1",
    "app_key": "app-key-secret",
    "user_id": "user-9",
    "user_key": "user-key-secret",
}


def valence_routes(state: dict):
    def check(request) -> bool:
        expected_timestamp = request.param("x_t")
        if not expected_timestamp:
            return False
        if abs(int(expected_timestamp) - int(time.time())) > 300:
            return False
        for param, key in (("x_c", BRIGHTSPACE["app_key"]), ("x_d", BRIGHTSPACE["user_key"])):
            base = f"{request.method}&{request.path.lower()}&{expected_timestamp}".encode()
            digest = hmac.new(key.encode(), base, hashlib.sha256).digest()
            expected = base64.urlsafe_b64encode(digest).decode().rstrip("=")
            if not hmac.compare_digest(expected, request.param(param)):
                return False
        return request.param("x_a") == BRIGHTSPACE["app_id"]

    def guarded(handler):
        def wrapped(request):
            if not check(request):
                return 403, {"detail": "Invalid token."}
            return handler(request)

        return wrapped

    def submissions(request):
        return 200, [
            {
                "Entity": {
                    "EntityType": "User",
                    "EntityId": 5150,
                    "DisplayName": "Ada Lovelace",
                },
                "Status": 1,
                "Submissions": [
                    {
                        "Id": 42,
                        "SubmittedBy": {"Identifier": "5150", "DisplayName": "Ada Lovelace"},
                        "SubmissionDate": "2026-02-01T09:15:00.000Z",
                        "Comment": {"Text": "second attempt", "Html": ""},
                        "Files": [{"FileId": 7, "FileName": "analysis.py", "Size": 22}],
                    }
                ],
            }
        ]

    def file_content(request):
        return 200, b"import statistics\n"

    def grade(request):
        state["grade"] = request.json()
        return 200, {}

    return [
        ("GET", r"/d2l/api/time", lambda request: (200, int(time.time()) * 1000)),
        (
            "GET",
            r"/d2l/api/le/[^/]+/\d+/dropbox/folders/\d+/submissions/",
            guarded(submissions),
        ),
        (
            "GET",
            r"/d2l/api/le/[^/]+/\d+/dropbox/folders/\d+/submissions/\d+/files/\d+",
            guarded(file_content),
        ),
        ("PUT", r"/d2l/api/le/[^/]+/\d+/grades/\d+/values/\d+", guarded(grade)),
    ]


class TestBrightspace:
    def _connection(self, tenant, url, **credentials):
        return Connection.objects.create(
            tenant=tenant,
            connector="brightspace",
            label="cs101",
            config={
                "base_url": url,
                "org_unit_id": "6613",
                "folder_id": "88",
                "grade_object_id": "1234",
            },
            credentials={**BRIGHTSPACE, **credentials},
        )

    def test_signed_requests_are_accepted_and_files_come_back(self, tenant):
        state: dict = {}
        with VendorServer(valence_routes(state)) as server:
            connection = self._connection(tenant, server.url)
            fetched = connector_registry.get("brightspace").fetch(connection)

        assert len(fetched) == 1
        assert fetched[0].external_ref == "d2l:88:42"
        assert fetched[0].learner_name == "Ada Lovelace"
        assert fetched[0].external_learner_id == "5150"
        assert fetched[0].files[0].path == "analysis.py"
        assert fetched[0].files[0].data == b"import statistics\n"
        assert fetched[0].submitted_at.year == 2026

    def test_the_server_clock_is_used_not_ours(self, tenant):
        state: dict = {}
        with VendorServer(valence_routes(state)) as server:
            connection = self._connection(tenant, server.url)
            connector_registry.get("brightspace").fetch(connection)
            connection.refresh_from_db()
            assert "clock_skew" in connection.sync_state
            before = len(server.received(r"/d2l/api/time"))
            connector_registry.get("brightspace").fetch(connection)
            assert len(server.received(r"/d2l/api/time")) == before

    def test_a_wrong_key_is_rejected_by_the_server(self, tenant):
        import httpx

        state: dict = {}
        with VendorServer(valence_routes(state)) as server:
            connection = self._connection(tenant, server.url, user_key="not-the-key")
            with pytest.raises(httpx.HTTPStatusError):
                connector_registry.get("brightspace").fetch(connection)

    def test_a_grade_is_written_as_a_numeric_grade_value(self, tenant):
        state: dict = {}
        with VendorServer(valence_routes(state)) as server:
            connection = self._connection(tenant, server.url)
            result = connector_registry.get("brightspace").deliver(
                connection,
                event="grade.released",
                payload={
                    "external_learner_id": "5150",
                    "points": 87.5,
                    "summary": "Strong analysis, thin tests.",
                },
            )

        assert result.delivered is True
        assert state["grade"]["GradeObjectType"] == 1
        assert state["grade"]["PointsNumerator"] == 87.5
        assert state["grade"]["Comments"]["Content"] == "Strong analysis, thin tests."


SCHOOLOGY_KEY = "consumer-key"
SCHOOLOGY_SECRET = "consumer-secret"


def _oauth_fields(header: str) -> dict:
    return dict(
        re.findall(r'(oauth_[a-z_]+)="([^"]*)"', header),
    )


def schoology_routes(state: dict):
    def check(request) -> bool:
        header = request.headers.get("authorization", "")
        fields = {key: _unquote(value) for key, value in _oauth_fields(header).items()}
        if fields.get("oauth_consumer_key") != SCHOOLOGY_KEY:
            return False
        if fields.get("oauth_signature_method") != "HMAC-SHA1":
            return False

        signed = {key: value for key, value in fields.items() if key != "oauth_signature"}
        query = parse_qsl(
            "&".join(
                f"{key}={value}" for key, values in request.query.items() for value in values
            ),
            keep_blank_values=True,
        )
        collected = sorted(
            (quote(str(key), safe="-._~"), quote(str(value), safe="-._~"))
            for key, value in [*query, *signed.items()]
        )
        normalised = "&".join(f"{key}={value}" for key, value in collected)
        base = "&".join(
            [
                request.method,
                quote(f"{state['url']}{request.path}", safe="-._~"),
                quote(normalised, safe="-._~"),
            ]
        )
        expected = base64.b64encode(
            hmac.new(
                f"{quote(SCHOOLOGY_SECRET, safe='-._~')}&".encode(), base.encode(), hashlib.sha1
            ).digest()
        ).decode()
        return hmac.compare_digest(expected, fields.get("oauth_signature", ""))

    def submissions(request):
        if not check(request):
            return 401, {"message": "Signature invalid"}
        return 200, {
            "revision": [
                {
                    "revision_id": 3,
                    "uid": 1024,
                    "created": 1770000000,
                    "late": 0,
                    "draft": 0,
                    "body": "<p>My essay</p>",
                    "attachments": {
                        "files": {
                            "file": [
                                {
                                    "id": 9,
                                    "filename": "essay.md",
                                    "download_path": f"{state['url']}/v1/download/9",
                                }
                            ]
                        }
                    },
                }
            ]
        }

    def download(request):
        if not check(request):
            return 401, {"message": "Signature invalid"}
        return 200, b"# Essay\n\nOn nested loops.\n"

    def grades(request):
        if not check(request):
            return 401, {"message": "Signature invalid"}
        state["grades"] = request.json()
        return 200, {"grades": {"grade": []}}

    return [
        ("GET", r"/v1/sections/\d+/submissions/\d+", submissions),
        ("GET", r"/v1/download/\d+", download),
        ("PUT", r"/v1/sections/\d+/grades", grades),
    ]


def _unquote(value: str) -> str:
    from urllib.parse import unquote

    return unquote(value)


class TestSchoology:
    def _connection(self, tenant, url, **overrides):
        return Connection.objects.create(
            tenant=tenant,
            connector="schoology",
            label="period-3",
            config={
                "base_url": f"{url}/v1",
                "section_id": "51",
                "grade_item_id": "77",
                **overrides,
            },
            credentials={"consumer_key": SCHOOLOGY_KEY, "consumer_secret": SCHOOLOGY_SECRET},
        )

    def test_the_signature_base_string_matches_rfc_5849(self):
        from gradellm.integrations.providers.lms import oauth1_base_string

        base = oauth1_base_string(
            "POST",
            "http://example.com/request?b5=%3D%253D&a3=a&c%40=&a2=r%20b",
            {
                "oauth_consumer_key": "9djdj82h48djs9d2",
                "oauth_token": "kkk9d7dh3k39sjv7",
                "oauth_signature_method": "HMAC-SHA1",
                "oauth_timestamp": "137131201",
                "oauth_nonce": "7d8f3e4a",
                "c2": "",
                "a3": "2 q",
            },
        )
        assert base == (
            "POST&http%3A%2F%2Fexample.com%2Frequest&a2%3Dr%2520b%26a3%3D2%2520q%26a3%3Da"
            "%26b5%3D%253D%25253D%26c%2540%3D%26c2%3D%26oauth_consumer_key%3D9djdj82h48djs9d2"
            "%26oauth_nonce%3D7d8f3e4a%26oauth_signature_method%3DHMAC-SHA1"
            "%26oauth_timestamp%3D137131201%26oauth_token%3Dkkk9d7dh3k39sjv7"
        )

    def test_submissions_and_attachments_arrive(self, tenant):
        state: dict = {}
        with VendorServer(schoology_routes(state)) as server:
            state["url"] = server.url
            connection = self._connection(tenant, server.url)
            fetched = connector_registry.get("schoology").fetch(connection)

        assert len(fetched) == 1
        assert fetched[0].external_ref == "schoology:77:3"
        assert fetched[0].external_learner_id == "1024"
        assert fetched[0].files[0].path == "essay.md"
        assert b"nested loops" in fetched[0].files[0].data
        assert fetched[0].submitted_at.year == 2026

    def test_a_wrong_secret_is_rejected(self, tenant):
        import httpx

        state: dict = {}
        with VendorServer(schoology_routes(state)) as server:
            state["url"] = server.url
            connection = self._connection(tenant, server.url)
            connection.credentials = {
                "consumer_key": SCHOOLOGY_KEY,
                "consumer_secret": "wrong",
            }
            connection.save()
            with pytest.raises(httpx.HTTPStatusError):
                connector_registry.get("schoology").fetch(connection)

    def test_a_grade_is_posted_in_the_documented_envelope(self, tenant):
        state: dict = {}
        with VendorServer(schoology_routes(state)) as server:
            state["url"] = server.url
            connection = self._connection(tenant, server.url)
            result = connector_registry.get("schoology").deliver(
                connection,
                event="grade.released",
                payload={
                    "external_learner_id": "1024",
                    "points": 91,
                    "summary": "Well argued.",
                },
            )

        assert result.delivered is True
        entry = state["grades"]["grades"]["grade"][0]
        assert entry == {
            "type": "assignment",
            "assignment_id": "77",
            "enrollment_id": "1024",
            "grade": 91.0,
            "comment": "Well argued.",
        }


class TestDeliveryMachinery:
    def test_backoff_grows_and_stays_inside_the_cap(self):
        from gradellm.integrations.providers.delivery import RetryPolicy

        policy = RetryPolicy(attempts=6, base_delay=1.0, max_delay=8.0, jitter=False)
        assert [policy.backoff(n) for n in range(1, 6)] == [1.0, 2.0, 4.0, 8.0, 8.0]

        jittered = RetryPolicy(attempts=6, base_delay=1.0, max_delay=8.0)
        samples = [jittered.backoff(4) for _ in range(200)]
        assert all(0 <= sample <= 8.0 for sample in samples)
        assert min(samples) < 2.0 < max(samples)

    def test_a_retryable_failure_is_retried_and_a_permanent_one_is_not(self):
        from gradellm.integrations.providers.delivery import (
            Outcome,
            RetryPolicy,
            deliver_with_retry,
        )

        attempts: list[int] = []

        def flaky(attempt):
            attempts.append(attempt)
            if attempt < 3:
                return Outcome(ok=False, detail="502", status=502, retryable=True)
            return Outcome(ok=True)

        policy = RetryPolicy(attempts=4, base_delay=0.001)
        assert deliver_with_retry(flaky, policy=policy).ok is True
        assert attempts == [1, 2, 3]

        permanent: list[int] = []

        def refused(attempt):
            permanent.append(attempt)
            return Outcome(ok=False, detail="channel_not_found", status=404)

        assert deliver_with_retry(refused, policy=policy).ok is False
        assert permanent == [1], "a permanent failure must not be retried"

    def test_a_transport_error_is_treated_as_retryable(self):
        import httpx

        from gradellm.integrations.providers.delivery import (
            Outcome,
            RetryPolicy,
            deliver_with_retry,
        )

        seen: list[int] = []

        def dies(attempt):
            seen.append(attempt)
            if attempt == 1:
                raise httpx.ConnectError("connection refused")
            return Outcome(ok=True)

        result = deliver_with_retry(dies, policy=RetryPolicy(attempts=3, base_delay=0.001))
        assert result.ok is True
        assert seen == [1, 2]

    def test_the_circuit_opens_then_lets_one_probe_through(self):
        from gradellm.integrations.providers.delivery import (
            CircuitBreaker,
            Outcome,
            RetryPolicy,
            deliver_with_retry,
        )

        breaker = CircuitBreaker(f"test:{time.time()}", threshold=2, cooldown_s=0.05)
        policy = RetryPolicy(attempts=1, base_delay=0.0)
        calls: list[int] = []

        def always_fails(attempt):
            calls.append(attempt)
            return Outcome(ok=False, detail="503", status=503, retryable=True)

        for _ in range(2):
            deliver_with_retry(always_fails, policy=policy, breaker=breaker)
        assert breaker.state() == "open"

        before = len(calls)
        result = deliver_with_retry(always_fails, policy=policy, breaker=breaker)
        assert len(calls) == before
        assert "circuit open" in result.detail

        time.sleep(0.06)
        assert breaker.state() == "half-open"
        deliver_with_retry(lambda _attempt: Outcome(ok=True), policy=policy, breaker=breaker)
        assert breaker.state() == "closed"


GRADE_PAYLOAD = {
    "run_id": "6f2c0c1e-0000-4000-8000-000000000001",
    "points": 87.5,
    "max_points": 100,
    "letter": "B+",
    "passed": True,
    "summary": "Clear structure, thin test coverage.",
    "report_url": "https://gradellm.example/reports/1",
}


class TestChatSinks:
    def _sink(self, tenant, connector, url, **kwargs):
        return Connection.objects.create(
            tenant=tenant,
            connector=connector,
            label=f"{connector}-{time.time()}",
            config={"retry_base_delay": 0.001, **kwargs.pop("config", {})},
            credentials=kwargs.pop("credentials", {}),
            subscribed_events=["grade.released"],
        )

    def test_slack_sends_block_kit_and_threads_the_run(self, tenant, monkeypatch):
        posts: list[dict] = []

        def post_message(request):
            posts.append(request.json())
            return 200, {"ok": True, "ts": "1700000000.000100", "channel": "C1"}

        with VendorServer([("POST", r"/api/chat\.postMessage", post_message)]) as server:
            monkeypatch.setattr(
                "gradellm.integrations.providers.sinks.SLACK_API", f"{server.url}/api"
            )
            connection = self._sink(
                tenant,
                "slack_blocks",
                server.url,
                config={"channel": "C1", "retry_base_delay": 0.001},
                credentials={"bot_token": "xoxb-test"},
            )
            connector = connector_registry.get("slack_blocks")
            first = connector.deliver(connection, event="grade.released", payload=GRADE_PAYLOAD)
            connection.refresh_from_db()
            connector.deliver(connection, event="run.completed", payload=GRADE_PAYLOAD)

        assert first.delivered is True
        assert first.external_id == "1700000000.000100"
        blocks = posts[0]["blocks"]
        assert blocks[0]["type"] == "header"
        assert blocks[0]["text"]["text"] == "Grade released"
        fields = blocks[1]["fields"]
        assert any("87.5/100 (88%)" in field["text"] for field in fields)
        assert any(block.get("type") == "actions" for block in blocks)
        assert posts[0].get("thread_ts") is None
        assert posts[1]["thread_ts"] == "1700000000.000100"

    def test_slack_application_errors_are_classified(self, tenant, monkeypatch):
        calls = {"n": 0}

        def post_message(request):
            calls["n"] += 1
            return 200, {"ok": False, "error": "channel_not_found"}

        with VendorServer([("POST", r"/api/chat\.postMessage", post_message)]) as server:
            monkeypatch.setattr(
                "gradellm.integrations.providers.sinks.SLACK_API", f"{server.url}/api"
            )
            connection = self._sink(
                tenant,
                "slack_blocks",
                server.url,
                config={"channel": "C1", "retry_base_delay": 0.001},
                credentials={"bot_token": "xoxb-test"},
            )
            result = connector_registry.get("slack_blocks").deliver(
                connection, event="grade.released", payload=GRADE_PAYLOAD
            )

        assert result.delivered is False
        assert result.detail == "channel_not_found"
        assert calls["n"] == 1

    def test_discord_sends_an_embed_and_honours_its_rate_limit(self, tenant, monkeypatch):
        posts: list[dict] = []
        state = {"limited": True}

        def create_message(request):
            if state["limited"]:
                state["limited"] = False
                return 429, {
                    "message": "You are being rate limited.",
                    "retry_after": 0.01,
                    "global": False,
                }
            posts.append(request.json())
            return 200, {"id": "1150000000000000001"}

        routes = [("POST", r"/api/v10/channels/\d+/messages", create_message)]
        with VendorServer(routes) as server:
            monkeypatch.setattr(
                "gradellm.integrations.providers.sinks.DISCORD_API", f"{server.url}/api/v10"
            )
            connection = self._sink(
                tenant,
                "discord_bot",
                server.url,
                config={"channel_id": "123456", "retry_base_delay": 0.001},
                credentials={"bot_token": "bot-token"},
            )
            result = connector_registry.get("discord_bot").deliver(
                connection,
                event="run.needs_review",
                payload={**GRADE_PAYLOAD, "confidence": 0.42},
            )

        assert result.delivered is True
        assert result.external_id == "1150000000000000001"
        embed = posts[0]["embeds"][0]
        assert embed["title"] == "Held for human review"
        assert embed["color"] == 0xECB22E
        assert {field["name"] for field in embed["fields"]} >= {"Score", "Grade", "Confidence"}
        assert posts[0]["allowed_mentions"] == {"parse": []}
        sent = server.received(r"/messages")[-1]
        assert sent.headers["authorization"] == "Bot bot-token"

    def test_teams_sends_an_adaptive_card_in_a_message_envelope(self, tenant):
        posts: list[dict] = []

        def workflow(request):
            posts.append(request.json())
            return 202, {}

        with VendorServer([("POST", r"/workflows/incoming", workflow)]) as server:
            connection = self._sink(
                tenant,
                "teams_adaptive",
                server.url,
                credentials={"webhook_url": f"{server.url}/workflows/incoming"},
            )
            result = connector_registry.get("teams_adaptive").deliver(
                connection, event="grade.released", payload=GRADE_PAYLOAD
            )

        assert result.delivered is True
        envelope = posts[0]
        assert envelope["type"] == "message"
        attachment = envelope["attachments"][0]
        assert attachment["contentType"] == "application/vnd.microsoft.card.adaptive"
        card = attachment["content"]
        assert card["type"] == "AdaptiveCard"
        assert card["version"] == "1.5"
        assert card["body"][0]["color"] == "Good"
        facts = {fact["title"]: fact["value"] for fact in card["body"][1]["facts"]}
        assert facts["Grade"] == "B+"
        assert card["actions"][0]["url"] == GRADE_PAYLOAD["report_url"]

    def test_a_dead_sink_is_short_circuited_rather_than_hammered(self, tenant):
        attempts = {"n": 0}

        def broken(request):
            attempts["n"] += 1
            return 503, {"detail": "down"}

        with VendorServer([("POST", r"/workflows/incoming", broken)]) as server:
            connection = self._sink(
                tenant,
                "teams_adaptive",
                server.url,
                config={
                    "retry_attempts": 1,
                    "retry_base_delay": 0.001,
                    "circuit_threshold": 2,
                    "circuit_cooldown_s": 30,
                },
                credentials={"webhook_url": f"{server.url}/workflows/incoming"},
            )
            connector = connector_registry.get("teams_adaptive")
            for _ in range(2):
                connector.deliver(connection, event="grade.released", payload=GRADE_PAYLOAD)
            after_trip = attempts["n"]
            result = connector.deliver(
                connection, event="grade.released", payload=GRADE_PAYLOAD
            )

        assert after_trip == 2
        assert attempts["n"] == after_trip, "the open circuit must not make a request"
        assert result.delivered is False
        assert "circuit open" in result.detail

    def test_notify_connectors_routes_through_the_new_sinks(self, tenant, settings):
        from gradellm.integrations.models import SyncLog
        from gradellm.integrations.registry import notify_connectors

        posts: list[dict] = []

        def workflow(request):
            posts.append(request.json())
            return 202, {}

        with VendorServer([("POST", r"/workflows/incoming", workflow)]) as server:
            settings.GRADELLM = {
                **settings.GRADELLM,
                "EGRESS": {
                    "ALLOW_HTTP": True,
                    "ALLOW_HOSTS": ["127.0.0.1"],
                    "PORTS": [urlparse(server.url).port],
                },
            }
            self._sink(
                tenant,
                "teams_adaptive",
                server.url,
                credentials={"webhook_url": f"{server.url}/workflows/incoming"},
            )
            delivered = notify_connectors(tenant, event="grade.released", payload=GRADE_PAYLOAD)

        assert delivered == 1
        assert len(posts) == 1
        assert SyncLog.objects.filter(direction="outbound", succeeded=True).count() == 1


class TestNotificationShape:
    def test_review_reasons_become_the_body(self):
        from gradellm.integrations.providers.sinks import build_notification

        notification = build_notification(
            "run.needs_review",
            {"points": 40, "max_points": 100, "confidence": 0.4, "reasons": ["low agreement"]},
        )
        assert notification.accent == "warn"
        assert "• low agreement" in notification.body
        assert notification.fallback.startswith("Held for human review — Score 40.0/100")

    def test_a_missing_maximum_does_not_divide_by_zero(self):
        from gradellm.integrations.providers.sinks import build_notification

        notification = build_notification("run.completed", {"points": 12})
        assert ("Points", "12.0") in notification.facts


class TestLmsAndChatContracts:
    def test_moodle_fetch_and_auth_failure(self, tenant, settings):
        settings.GRADELLM = {
            **settings.GRADELLM,
            "EGRESS": {
                "ALLOW_HTTP": True,
                "ALLOW_PRIVATE": True,
                "ALLOW_HOSTS": ["127.0.0.1"],
                "PORTS": [80, 443, 8000, 8080, 8443, *range(1024, 65535)],
            },
        }

        def moodle(req):
            form = parse_qs(req.body.decode("utf-8"))
            if (form.get("wstoken") or [""])[0] == "bad":
                return 401, {"error": "invalid token"}
            if (form.get("wsfunction") or [""])[0] == "mod_assign_get_submissions":
                return 200, {
                    "assignments": [
                        {
                            "assignmentid": 42,
                            "submissions": [
                                {
                                    "id": 7,
                                    "userid": 99,
                                    "timemodified": 1700000000,
                                    "plugins": [
                                        {
                                            "type": "file",
                                            "fileareas": [
                                                {
                                                    "files": [
                                                        {
                                                            "filename": "solution.py",
                                                            "fileurl": f"{server_url['u']}/pluginfile.php/1/solution.py",
                                                        }
                                                    ]
                                                }
                                            ],
                                        }
                                    ],
                                }
                            ],
                        }
                    ]
                }
            return 200, {}

        server_url = {"u": ""}
        with VendorServer(
            [
                ("POST", r"/webservice/rest/server\.php", moodle),
                ("GET", r"/pluginfile\.php/1/solution\.py", lambda req: (200, b"print('hi')")),
            ]
        ) as server:
            server_url["u"] = server.url
            conn = Connection.objects.create(
                tenant=tenant,
                connector="moodle",
                label="Moodle",
                config={"base_url": server.url, "assignment_id": "42"},
                credentials={"token": "good"},
            )
            fetched = connector_registry.get("moodle").fetch(conn)
            assert len(fetched) == 1
            assert fetched[0].external_ref == "moodle:42:7"

            import httpx

            conn.credentials = {"token": "bad"}
            conn.save()
            with pytest.raises(httpx.HTTPStatusError):
                connector_registry.get("moodle").fetch(conn)

    def test_canvas_pagination_and_malformed_payload(self, tenant, settings):
        settings.GRADELLM = {
            **settings.GRADELLM,
            "EGRESS": {
                "ALLOW_HTTP": True,
                "ALLOW_PRIVATE": True,
                "ALLOW_HOSTS": ["127.0.0.1"],
                "PORTS": [80, 443, 8000, 8080, 8443, *range(1024, 65535)],
            },
        }
        calls = {"n": 0}

        def canvas(req):
            calls["n"] += 1
            if calls["n"] == 1:
                return 200, [
                    {
                        "id": 101,
                        "user_id": 5,
                        "submitted_at": "2026-01-01T00:00:00Z",
                        "body": "essay body",
                        "user": {"name": "Sara"},
                    }
                ]
            return 200, []

        with VendorServer(
            [("GET", r"/api/v1/courses/10/assignments/20/submissions", canvas)]
        ) as server:
            conn = Connection.objects.create(
                tenant=tenant,
                connector="canvas",
                label="Canvas",
                config={"base_url": server.url, "course_id": "10", "assignment_id": "20"},
                credentials={"access_token": "tok"},
            )
            fetched = connector_registry.get("canvas").fetch(conn)
            assert len(fetched) == 1
            assert fetched[0].external_ref == "canvas:20:101"

        with VendorServer(
            [
                (
                    "GET",
                    r"/api/v1/courses/10/assignments/20/submissions",
                    lambda req: (401, {"errors": [{"message": "Invalid access token."}]}),
                )
            ]
        ) as server:
            conn = Connection.objects.create(
                tenant=tenant,
                connector="canvas",
                label="Canvas bad",
                config={"base_url": server.url, "course_id": "10", "assignment_id": "20"},
                credentials={"access_token": "bad"},
            )
            import httpx

            with pytest.raises(httpx.HTTPStatusError):
                connector_registry.get("canvas").fetch(conn)

    def test_slack_and_discord_sinks_handle_success_and_error(
        self, tenant, settings, monkeypatch
    ):
        import httpx

        settings.GRADELLM = {
            **settings.GRADELLM,
            "EGRESS": {
                "ALLOW_HTTP": True,
                "ALLOW_PRIVATE": True,
                "ALLOW_HOSTS": ["127.0.0.1"],
                "PORTS": [80, 443, 8000, 8080, 8443, *range(1024, 65535)],
            },
        }
        posts: list[dict] = []

        def slack_post(req):
            posts.append(req.json())
            return 200, {"ok": True, "ts": "1700000001.000100"}

        def discord_post(req):
            posts.append(req.json())
            return 204, {}

        with VendorServer(
            [
                ("POST", r"/api/chat\.postMessage", slack_post),
                ("POST", r"/discord", discord_post),
                ("POST", r"/fail", lambda req: (500, {"error": "boom"})),
            ]
        ) as server:
            real_post = httpx.post

            def routed_post(url, *args, **kwargs):
                if str(url).startswith("https://slack.com"):
                    url = str(url).replace("https://slack.com", server.url, 1)
                return real_post(url, *args, **kwargs)

            monkeypatch.setattr(httpx, "post", routed_post)

            slack_conn = Connection.objects.create(
                tenant=tenant,
                connector="slack",
                label="Slack",
                config={"channel": "C1"},
                credentials={"bot_token": "xoxb-test"},
            )
            res1 = connector_registry.get("slack").deliver(
                slack_conn, event="grade.released", payload=GRADE_PAYLOAD
            )
            assert res1.delivered is True
            assert res1.external_id == "1700000001.000100"

            discord_conn = Connection.objects.create(
                tenant=tenant,
                connector="discord",
                label="Discord",
                config={},
                credentials={"webhook_url": f"{server.url}/discord"},
            )
            res2 = connector_registry.get("discord").deliver(
                discord_conn, event="grade.released", payload=GRADE_PAYLOAD
            )
            assert res2.delivered is True
            assert len(posts) == 2

            bad_discord = Connection.objects.create(
                tenant=tenant,
                connector="discord",
                label="Discord fail",
                config={},
                credentials={"webhook_url": f"{server.url}/fail"},
            )
            res3 = connector_registry.get("discord").deliver(
                bad_discord, event="grade.released", payload=GRADE_PAYLOAD
            )
            assert res3.delivered is False
