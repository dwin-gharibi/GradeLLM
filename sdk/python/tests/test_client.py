from __future__ import annotations

import json

import httpx
import pytest

from gradellm_client import GradeLLM, GradeLLMError, RateLimited
from gradellm_client.models import Citation, Report, Run

BASE = "http://gradellm.test"


def client_for(handler, **kwargs) -> GradeLLM:
    transport = httpx.MockTransport(handler)
    return GradeLLM(
        base_url=BASE,
        api_key="glm_test",
        tenant="demo",
        client=httpx.Client(transport=transport, follow_redirects=True),
        **kwargs,
    )


def json_response(payload, status=200, headers=None) -> httpx.Response:
    return httpx.Response(status, json=payload, headers=headers or {})


def test_a_rate_limit_waits_as_long_as_the_server_asked(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr("time.sleep", slept.append)

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return json_response({"detail": "throttled"}, 429, {"retry-after": "14"})
        return json_response({"workers": [], "judges": [], "connectors": []})

    client_for(handler).capabilities()

    assert slept == [14.0], f"expected to honour Retry-After, slept {slept}"


def test_a_persistent_rate_limit_surfaces_rather_than_looping(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)

    def handler(request):
        return json_response({"detail": "throttled"}, 429, {"retry-after": "2"})

    with pytest.raises(RateLimited) as excinfo:
        client_for(handler, max_retries=2).capabilities()
    assert excinfo.value.retry_after == 2.0


def test_a_server_error_is_retried_but_a_client_error_is_not(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    seen: list[int] = []

    def flaky(request):
        seen.append(1)
        return json_response({}, 503)

    with pytest.raises(GradeLLMError):
        client_for(flaky, max_retries=2).capabilities()
    assert len(seen) == 3

    seen.clear()

    def bad_request(request):
        seen.append(1)
        return json_response({"detail": "no such assignment"}, 400)

    with pytest.raises(GradeLLMError, match="no such assignment"):
        client_for(bad_request, max_retries=2).capabilities()
    assert len(seen) == 1, "a 400 is not going to become a 200 by asking again"


def test_the_server_message_survives_rather_than_being_replaced():
    def handler(request):
        return json_response({"detail": "this rubric has been used to grade"}, 400)

    with pytest.raises(GradeLLMError) as excinfo:
        client_for(handler).capabilities()
    assert "used to grade" in str(excinfo.value)
    assert excinfo.value.status == 400


def test_every_request_carries_the_credential_and_the_tenant():
    seen = {}

    def handler(request):
        seen.update(request.headers)
        return json_response({"workers": [], "judges": [], "connectors": []})

    client_for(handler).capabilities()

    assert seen["authorization"] == "Bearer glm_test"
    assert seen["x-tenant"] == "demo"


def test_paths_keep_the_trailing_slash_the_api_requires():
    seen = []

    def handler(request):
        seen.append(request.url.path)
        return json_response({"workers": [], "judges": [], "connectors": []})

    client_for(handler).capabilities()
    assert seen == ["/api/v1/capabilities/"]


def test_waiting_backs_off_instead_of_spinning(monkeypatch):
    slept: list[float] = []
    monkeypatch.setattr("time.sleep", slept.append)
    states = ["running", "running", "running", "completed"]

    def handler(request):
        status = states.pop(0)
        return json_response(
            {
                "id": "r1",
                "status": status,
                "grade": {"percentage": 80} if status == "completed" else None,
                "criterion_scores": [],
                "progress": {"ratio": 0.5},
            }
        )

    run = client_for(handler).wait_for("r1")

    assert run.status == "completed"
    assert slept == sorted(slept) and slept[-1] > slept[0], slept


def test_a_run_that_never_finishes_times_out_with_its_progress(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _: None)
    ticks = iter([0.0, 1.0, 999.0, 1000.0])
    monkeypatch.setattr("time.monotonic", lambda: next(ticks))

    def handler(request):
        return json_response(
            {"id": "r1", "status": "running", "grade": None, "progress": {"ratio": 0.25}}
        )

    with pytest.raises(TimeoutError, match="25%"):
        client_for(handler).wait_for("r1", timeout=10)


def test_the_same_bytes_twice_produce_the_same_external_reference(tmp_path):
    refs = []

    def handler(request):
        refs.append(json.loads(request.content)["external_ref"])
        return json_response({"submission": {"id": "s1"}}, 201)

    (tmp_path / "main.py").write_text("print('hello')\n")
    client = client_for(handler)
    client.submit(tmp_path, assignment="a")
    client.submit(tmp_path, assignment="a")

    assert refs[0] == refs[1]

    (tmp_path / "main.py").write_text("print('goodbye')\n")
    client.submit(tmp_path, assignment="a")
    assert refs[2] != refs[0], "different content must not reuse a key"


def test_an_explicit_ref_wins_over_the_content_hash(tmp_path):
    refs = []

    def handler(request):
        refs.append(json.loads(request.content)["external_ref"])
        return json_response({"submission": {"id": "s1"}}, 201)

    (tmp_path / "main.py").write_text("x = 1\n")
    client_for(handler).submit(tmp_path, assignment="a", external_ref="moodle:4821")
    assert refs == ["moodle:4821"]


def test_build_output_is_not_uploaded(tmp_path):
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return json_response({"submission": {"id": "s1"}}, 201)

    (tmp_path / "main.py").write_text("x = 1\n")
    for junk in ("node_modules", ".git", "__pycache__"):
        (tmp_path / junk).mkdir()
        (tmp_path / junk / "noise.bin").write_bytes(b"0" * 1024)

    client_for(handler).submit(tmp_path, assignment="a")

    assert [f["path"] for f in sent["files"]] == ["main.py"]


def test_one_oversized_file_does_not_lose_the_whole_submission(tmp_path):
    sent = {}

    def handler(request):
        sent.update(json.loads(request.content))
        return json_response({"submission": {"id": "s1"}}, 201)

    (tmp_path / "main.py").write_text("x = 1\n")
    (tmp_path / "data.bin").write_bytes(b"0" * 4096)

    client_for(handler).submit(tmp_path, assignment="a", max_bytes=1024)

    assert [f["path"] for f in sent["files"]] == ["main.py"]


def test_an_empty_path_is_refused_before_a_request_is_made(tmp_path):
    def handler(request):  # pragma: no cover
        raise AssertionError("no request should have been sent")

    with pytest.raises(ValueError, match="no gradable files"):
        client_for(handler).submit(tmp_path, assignment="a")


def test_a_submission_accepted_without_a_run_says_why(tmp_path):
    def handler(request):
        return json_response(
            {
                "submission": {"id": "s1"},
                "evaluation": {"started": False, "reason": "assignment has no rubric"},
            },
            201,
        )

    (tmp_path / "main.py").write_text("x = 1\n")
    with pytest.raises(GradeLLMError, match="assignment has no rubric"):
        client_for(handler).grade(tmp_path, assignment="a")


def test_a_list_row_is_marked_as_a_summary():
    summary = Run.from_api({"id": "r1", "status": "completed", "grade": None})
    assert summary.is_summary
    with pytest.raises(ValueError, match="call client.run"):
        summary.require_detail()

    detail = Run.from_api(
        {"id": "r1", "status": "completed", "grade": None, "criterion_scores": []}
    )
    assert not detail.is_summary
    detail.require_detail()


def test_an_unknown_field_does_not_break_an_older_client():
    run = Run.from_api(
        {
            "id": "r1",
            "status": "completed",
            "grade": None,
            "criterion_scores": [],
            "a_field_from_next_year": {"nested": True},
        }
    )
    assert run.id == "r1"
    assert run.raw["a_field_from_next_year"]["nested"] is True


def test_integrity_evidence_is_checkable_but_does_not_score():
    integrity = Citation.from_api({"key": "integrity.exact_duplicate", "modality": "external"})
    assert not integrity.is_deterministic
    assert not integrity.scores

    failing_test = Citation.from_api({"key": "tests.failures", "modality": "execution"})
    assert failing_test.is_deterministic and failing_test.scores


def test_a_report_flags_feedback_with_nothing_behind_it():
    report = Report.from_api(
        {
            "summary": "s",
            "body": {
                "weaknesses": [
                    {"body": "cited", "citations": [{"key": "k", "modality": "rule"}]},
                    {"body": "bare", "citations": []},
                ]
            },
        }
    )
    assert [item.body for item in report.uncited] == ["bare"]


def test_capabilities_separates_registered_from_usable():
    from gradellm_client.models import Capabilities

    caps = Capabilities.from_api(
        {
            "judges": [
                {"name": "heuristic", "available": True},
                {"name": "claude", "available": False},
            ]
        }
    )
    assert caps.usable_judges == ["heuristic"]
    assert caps.missing(["claude", "heuristic"]) == ["claude"]


def test_a_criterion_reports_what_each_modality_contributed():
    from gradellm_client.models import CriterionScore

    score = CriterionScore.from_api(
        {
            "criterion_key": "correctness",
            "points": 34.0,
            "max_points": 45.0,
            "breakdown": {
                "modalities": [
                    {"modality": "execution", "weight": 0.55},
                    {"modality": "static", "weight": 0.2},
                ]
            },
        }
    )
    assert score.contribution("execution") == 0.55
    assert score.contribution("judge") == 0.0
    assert round(score.ratio, 3) == 0.756


def test_the_cli_exit_code_distinguishes_fail_from_held():
    from gradellm_client import cli

    assert cli.EXIT_PASS == 0
    assert cli.EXIT_FAIL == 1
    assert cli.EXIT_REVIEW == 2
    assert cli.EXIT_ERROR == 3


def test_the_cli_parses_its_documented_commands():
    from gradellm_client.cli import build_parser

    parser = build_parser()
    for argv in (
        ["capabilities"],
        ["grade", ".", "--assignment", "a", "--wait"],
        ["report", "r1"],
        ["evidence", "r1", "--deterministic-only"],
        ["queue"],
    ):
        assert parser.parse_args(argv).func is not None


JUDGEMENT = {
    "score": 7.5,
    "max_score": 10.0,
    "ratio": 0.75,
    "confidence": 0.82,
    "disagreement": 0.08,
    "strategy": "weighted",
    "blocked": False,
    "panel": {
        "used": ["heuristic", "opus"],
        "unavailable": [{"judge": "gemini", "reason": "no credentials configured"}],
        "failed": [],
        "refused": [],
    },
    "verdicts": [
        {
            "judge": "heuristic",
            "score": 7.0,
            "max_score": 10.0,
            "confidence": 0.6,
            "reasoning": "The invariant holds but nothing tests it.",
            "strengths": ["clear naming"],
            "weaknesses": ["no test for the eviction path"],
            "citations": ["code.metrics"],
            "tokens_used": 0,
            "cost_usd": 0.0,
            "from_cache": False,
        },
        {
            "judge": "opus",
            "score": 8.0,
            "max_score": 10.0,
            "confidence": 0.9,
            "reasoning": "Correct, and the comments explain why.",
            "strengths": [],
            "weaknesses": [],
            "citations": [],
            "tokens_used": 1200,
            "cost_usd": 0.004,
            "from_cache": True,
        },
    ],
    "guardrails": [],
    "cost_usd": 0.004,
    "tokens_used": 1200,
}


def test_judging_posts_the_criterion_and_the_content():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return json_response(JUDGEMENT)

    judgement = client_for(handler).judge(
        "Does the eviction policy match the brief?",
        text="class LRU: ...",
        judges=["heuristic", "opus"],
        max_score=10,
    )

    assert seen["url"] == f"{BASE}/api/v1/judge/"
    assert seen["body"]["criterion"].startswith("Does the eviction")
    assert seen["body"]["text"] == "class LRU: ..."
    assert seen["body"]["judges"] == ["heuristic", "opus"]

    assert judgement.score == 7.5
    assert judgement.percentage == 75.0
    assert judgement.used == ["heuristic", "opus"]
    assert judgement.verdicts[1].from_cache is True
    assert judgement.verdicts[0].ratio == 0.7


def test_a_panel_that_agrees_says_so_and_one_judge_never_does():
    judgement = client_for(lambda request: json_response(JUDGEMENT)).judge("x", text="y")
    assert judgement.agreed is True
    assert judgement.single_judge is False

    alone = {**JUDGEMENT, "verdicts": JUDGEMENT["verdicts"][:1], "disagreement": 0.0}
    single = client_for(lambda request: json_response(alone)).judge("x", text="y")
    assert single.single_judge is True
    assert single.agreed is False


def test_a_blocked_judgement_comes_back_rather_than_raising():
    blocked = {
        **JUDGEMENT,
        "blocked": True,
        "score": 0.0,
        "verdicts": [],
        "guardrails": [{"rule": "prompt_injection", "detail": "ignore previous instructions"}],
    }

    judgement = client_for(lambda request: json_response(blocked, 422)).judge("x", text="y")

    assert judgement.blocked is True
    assert judgement.guardrails[0]["rule"] == "prompt_injection"


def test_a_real_error_still_raises():
    with pytest.raises(GradeLLMError):
        client_for(lambda request: json_response({"detail": "nope"}, 403)).judge("x", text="y")


def test_judging_without_content_is_refused_before_the_request():
    def handler(request):
        raise AssertionError("no request should have been made")

    with pytest.raises(ValueError, match="text="):
        client_for(handler).judge("a criterion")


def test_judging_a_file_sends_its_bytes_so_the_server_can_read_the_format(tmp_path):
    import base64

    target = tmp_path / "lru.py"
    target.write_bytes(b"class LRU:\n    pass\n")
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return json_response(JUDGEMENT)

    client_for(handler).judge_file(target, "Is this readable?")

    assert seen["body"]["files"] == [
        {
            "path": "lru.py",
            "content_base64": base64.b64encode(b"class LRU:\n    pass\n").decode(),
        }
    ]


def test_judging_a_binary_file_does_not_try_to_decode_it(tmp_path):
    target = tmp_path / "budget.xlsx"
    target.write_bytes(b"PK\x03\x04\x00\xff\xfe binary bytes")
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        return json_response(JUDGEMENT)

    client_for(handler).judge_file(target, "Is this careful?")

    assert seen["body"]["files"][0]["path"] == "budget.xlsx"
    assert "content" not in seen["body"]


def test_the_judge_catalogue_unwraps_the_envelope():
    payload = {"judges": [{"name": "heuristic", "available": True}]}
    judges = client_for(lambda request: json_response(payload)).judges()
    assert judges == payload["judges"]


def test_the_tool_catalogue_unwraps_the_envelope():
    payload = {"tools": [{"name": "run_command", "risk": "elevated"}]}
    tools = client_for(lambda request: json_response(payload)).tools()
    assert tools == payload["tools"]


def test_test_suites_follow_the_paginated_shape():
    payload = {"results": [{"slug": "acceptance", "case_count": 3}], "next": None}
    suites = client_for(lambda request: json_response(payload)).test_suites()
    assert suites[0]["slug"] == "acceptance"


def test_defining_a_suite_requires_something_to_attach_it_to():
    def handler(request):
        raise AssertionError("no request should have been made")

    with pytest.raises(ValueError, match="never runs"):
        client_for(handler).create_test_suite(slug="x", title="X", cases=[])


def test_defining_a_suite_posts_its_cases():
    seen = {}

    def handler(request):
        seen["method"] = request.method
        seen["body"] = json.loads(request.content)
        return json_response({"id": "1", "slug": "acceptance"}, 201)

    client_for(handler).create_test_suite(
        slug="acceptance",
        title="Acceptance",
        assignment="assignment-id",
        criterion_key="correctness",
        cases=[{"key": "builds", "command": "make build", "points": 2}],
    )

    assert seen["method"] == "POST"
    assert seen["body"]["assignment"] == "assignment-id"
    assert seen["body"]["criterion_key"] == "correctness"
    assert seen["body"]["cases"][0]["key"] == "builds"


def test_inspecting_posts_the_bytes_and_unwraps_the_reading(tmp_path):
    import base64

    target = tmp_path / "budget.xlsx"
    target.write_bytes(b"PK\x03\x04 pretend workbook")
    seen = {}

    payload = {
        "read": [
            {
                "path": "budget.xlsx",
                "kind": "spreadsheet",
                "workers": ["sheet.inspect"],
                "findings": [{"key": "sheet.sheets", "summary": "1 sheet"}],
            }
        ]
    }

    def handler(request):
        seen["url"] = str(request.url)
        seen["body"] = json.loads(request.content)
        return json_response(payload)

    readings = client_for(handler).inspect(target)

    assert seen["url"] == f"{BASE}/api/v1/inspect/"
    assert (
        seen["body"]["files"][0]["content_base64"]
        == base64.b64encode(b"PK\x03\x04 pretend workbook").decode()
    )
    assert readings[0]["kind"] == "spreadsheet"


def test_inspecting_nothing_is_refused_before_the_request():
    def handler(request):
        raise AssertionError("no request should have been made")

    with pytest.raises(ValueError, match="at least one file"):
        client_for(handler).inspect()


class TestWhatIsSafeToSendTwice:
    def test_a_post_the_server_may_have_carried_out_is_not_repeated(self):
        attempts: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(request.method)
            return httpx.Response(500)

        client = client_for(handler, max_retries=3)
        client._backoff = staticmethod(lambda attempt: 0)

        with pytest.raises(GradeLLMError):
            client.request("POST", "runs/", json={"submission": "s1"})

        assert attempts == ["POST"], (
            "a run the server created before it failed would be created again "
            "by every retry, and charged for again"
        )

    def test_a_get_is_still_retried(self):
        attempts: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(request.method)
            return httpx.Response(503)

        client = client_for(handler, max_retries=3)
        client._backoff = staticmethod(lambda attempt: 0)

        with pytest.raises(GradeLLMError):
            client.request("GET", "runs/")

        assert len(attempts) == 4

    def test_a_transport_failure_mid_post_is_not_repeated_either(self):
        attempts: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(request.method)
            raise httpx.ConnectError("connection reset", request=request)

        client = client_for(handler, max_retries=3)
        client._backoff = staticmethod(lambda attempt: 0)

        with pytest.raises(GradeLLMError, match="not retried"):
            client.request("POST", "runs/", json={})

        assert len(attempts) == 1

    def test_a_rejected_request_is_retried_whatever_the_verb(self):
        attempts: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            attempts.append(request.method)
            return httpx.Response(429, headers={"Retry-After": "0"})

        client = client_for(handler, max_retries=2)
        client._backoff = staticmethod(lambda attempt: 0)

        with pytest.raises(RateLimited):
            client.request("POST", "runs/", json={})

        assert len(attempts) == 3, "The client should retry after a 429 response"


class TestWhereTheClientIsWillingToEnd_Up:
    def test_a_redirect_to_another_host_is_refused(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "gradellm.test":
                return httpx.Response(
                    302, headers={"Location": "http://elsewhere.test/api/v1/runs/"}
                )
            pytest.fail("An out-of-origin request reached the transport")

        client = client_for(handler)

        with pytest.raises(GradeLLMError, match="elsewhere.test"):
            client.request("GET", "runs/")

    def test_an_upgrade_to_https_on_the_same_host_is_followed(self):
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.scheme == "http":
                return httpx.Response(
                    301, headers={"Location": "https://gradellm.test/api/v1/runs/"}
                )
            return httpx.Response(200, json={"ok": True})

        client = client_for(handler)

        assert client.request("GET", "runs/") == {"ok": True}


@pytest.mark.parametrize("method", ["review_queue", "graders", "test_suites"])
@pytest.mark.parametrize("paginated", [True, False])
def test_collection_response_shapes(method, paginated):
    rows = [{"id": "fixture"}]
    payload = {"results": rows} if paginated else rows
    with client_for(lambda request: json_response(payload)) as client:
        assert getattr(client, method)() == rows


def test_release_sends_the_instructors_reason():
    def handle(request):
        assert request.url.path == "/api/v1/runs/fixture/release/"
        assert json.loads(request.content) == {"reason": "Reviewed the feedback"}
        return json_response({"released_at": "2026-12-11T10:00:00Z"})

    with client_for(handle) as client:
        assert client.release("fixture", reason="Reviewed the feedback")["released_at"]


def test_publish_revise_and_run_pipeline():
    stages = [
        {
            "title": "Review",
            "branches": [
                {
                    "title": "Structure",
                    "judge": "heuristic",
                    "criterion": "Check structure.",
                    "points": 10,
                }
            ],
        }
    ]
    expected = iter(
        [
            ("POST", "pipelines/", {"title": "Demo", "stages": stages}, {"id": "first"}),
            (
                "POST",
                "pipelines/first/versions/",
                {"title": "Demo", "stages": stages},
                {"id": "second"},
            ),
            ("GET", "pipelines/second/", None, {"id": "second", "version": 2}),
            (
                "GET",
                "pipelines/",
                None,
                {"results": [{"id": "second"}], "next": BASE + "/api/v1/pipelines/?page=2"},
            ),
            ("GET", "pipelines/?page=2", None, {"results": [{"id": "first"}]}),
            (
                "POST",
                "runs/",
                {"rubric": "second", "submission": "sub"},
                {"run": {"id": "r", "status": "pending"}},
            ),
            ("GET", "runs/r/", None, {"id": "r", "status": "completed", "rubric": "second"}),
        ]
    )

    def handle(request):
        method, path, payload, result = next(expected)
        assert request.method == method
        assert str(request.url) == BASE + "/api/v1/" + path
        if payload is not None:
            assert json.loads(request.content) == payload
        return json_response(result)

    with client_for(handle) as client:
        first = client.publish_pipeline(title="Demo", stages=stages)
        second = client.publish_pipeline(title="Demo", stages=stages, parent_id=first["id"])
        assert client.pipeline(second["id"])["version"] == 2
        assert [p["id"] for p in client.pipelines()] == ["second", "first"]
        run = client.run_pipeline(second["id"], submission="sub", wait=True)
        assert run.status == "completed" and run.rubric == "second"
    assert next(expected, None) is None


def test_submit_with_pipeline_slug(tmp_path):
    source = tmp_path / "answer.md"
    source.write_text("Hello")

    def handle(request):
        assert json.loads(request.content)["rubric_slug"] == "pipeline-123"
        return json_response({"submission": {"id": "sub"}})

    with client_for(handle) as client:
        client.submit(source, assignment="a", rubric_slug="pipeline-123")


def test_compare_pipeline_uses_an_earlier_version_number():
    def handle(request):
        assert request.method == "GET"
        assert request.url.path == "/api/v1/pipelines/current/comparison/"
        assert request.url.params["baseline"] == "3"
        return json_response({"matched": 7})

    with client_for(handle) as client:
        assert client.compare_pipeline("current", baseline=3)["matched"] == 7


def test_pipeline_policy_preserves_zero_and_scoped_evidence_follows_pages():
    def handle(request):
        if request.method == "POST":
            assert json.loads(request.content) == {
                "title": "Review",
                "stages": [],
                "judge_mode": "balanced",
                "pass_threshold": 0,
                "review_confidence_threshold": 0.8,
            }
            return json_response({"id": "v1"})
        assert request.url.params["criterion"] == "correctness"
        assert request.url.params["group"] == "tests"
        assert request.url.path.endswith("/runs/r1/evidence/")
        if request.url.params.get("page") == "2":
            return json_response({"results": [{"id": "second"}]})
        return json_response(
            {"results": [{"id": "first"}], "next": str(request.url) + "&page=2"}
        )

    with client_for(handle) as client:
        client.publish_pipeline(
            title="Review",
            stages=[],
            pass_threshold=0,
            review_confidence_threshold=0.8,
            judge_mode="balanced",
        )
        assert [
            row["id"] for row in client.run_evidence("r1", "tests", criterion="correctness")
        ] == ["first", "second"]
