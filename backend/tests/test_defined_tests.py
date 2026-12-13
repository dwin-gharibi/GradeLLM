from __future__ import annotations

import pytest
from rest_framework.test import APIClient

from gradellm.sandbox.base import ExecResult, SandboxLimits, SandboxSession
from gradellm.tenancy.models import Membership, Role
from gradellm.testing.models import Expectation, TestCase, TestSuite
from gradellm.testing.runner import run_suite

pytestmark = pytest.mark.django_db


class FakeBackend:
    def __init__(self, responses):
        self.responses = responses
        self.commands: list[str] = []

    def exec(self, session, command, *, timeout_s=None):
        self.commands.append(command)
        for needle, result in self.responses.items():
            if needle in command:
                return ExecResult(command=command, **result)
        return ExecResult(command=command, exit_code=127, stderr="command not found")

    def destroy(self, session):
        return None


def fake_session(responses) -> SandboxSession:
    backend = FakeBackend(responses)
    return SandboxSession(
        id="fake", provider="fake", workdir="/work", limits=SandboxLimits(), _backend=backend
    )


def build_suite(tenant, assignment, **extra):
    return TestSuite.objects.create(
        tenant=tenant,
        assignment=assignment,
        slug=extra.pop("slug", "acceptance"),
        title=extra.pop("title", "Acceptance"),
        criterion_key=extra.pop("criterion_key", "correctness"),
        **extra,
    )


def add_case(suite, key, command, **extra):
    return TestCase.objects.create(
        tenant=suite.tenant, suite=suite, key=key, command=command, **extra
    )


def _instructor(tenant, username="test-author", role=Role.INSTRUCTOR):
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(username=username, password="x" * 20)
    Membership.objects.create(tenant=tenant, user=user, role=role)
    return user


@pytest.fixture
def api(tenant):
    client = APIClient()
    client.force_authenticate(user=_instructor(tenant))
    client.credentials(HTTP_X_TENANT=tenant.slug)
    return client


class TestRunner:
    def test_an_exit_code_case_passes_when_the_command_succeeds(self, tenant, assignment):
        suite = build_suite(tenant, assignment)
        add_case(suite, "builds", "make build", points=2.0)

        outcome = run_suite(suite, fake_session({"make build": {"exit_code": 0}}))

        assert outcome.awarded == 2.0
        assert outcome.ratio == 1.0
        assert outcome.outcomes[0].detail == "exited 0 as expected"

    def test_a_failing_command_awards_nothing_and_says_why(self, tenant, assignment):
        suite = build_suite(tenant, assignment)
        add_case(suite, "builds", "make build", points=2.0)

        outcome = run_suite(
            suite,
            fake_session({"make build": {"exit_code": 2, "stderr": "missing header"}}),
        )

        assert outcome.awarded == 0.0
        assert outcome.failed[0].key == "builds"
        assert "missing header" in outcome.failed[0].detail

    def test_output_matching_compares_what_was_printed(self, tenant, assignment):
        suite = build_suite(tenant, assignment)
        add_case(
            suite,
            "greets",
            "./greet",
            expectation=Expectation.STDOUT_EQUALS,
            expected="hello",
        )

        passing = run_suite(
            suite, fake_session({"./greet": {"exit_code": 0, "stdout": "hello\n"}})
        )
        failing = run_suite(
            suite, fake_session({"./greet": {"exit_code": 0, "stdout": "hi\n"}})
        )

        assert passing.outcomes[0].passed
        assert not failing.outcomes[0].passed
        assert "'hi'" in failing.outcomes[0].detail

    def test_a_regular_expression_expectation_reports_where_it_matched(
        self, tenant, assignment
    ):
        suite = build_suite(tenant, assignment)
        add_case(
            suite,
            "version",
            "./app --version",
            expectation=Expectation.STDOUT_MATCHES,
            expected=r"v\d+\.\d+\.\d+",
        )

        outcome = run_suite(
            suite, fake_session({"--version": {"exit_code": 0, "stdout": "app v2.11.3"}})
        )
        assert outcome.outcomes[0].passed

    def test_a_json_expectation_ignores_key_order(self, tenant, assignment):
        suite = build_suite(tenant, assignment)
        add_case(
            suite,
            "shape",
            "./dump",
            expectation=Expectation.JSON_EQUALS,
            expected='{"a": 1, "b": 2}',
        )

        outcome = run_suite(
            suite, fake_session({"./dump": {"exit_code": 0, "stdout": '{"b":2,"a":1}'}})
        )
        assert outcome.outcomes[0].passed

    def test_a_timeout_is_a_failure_that_names_the_limit(self, tenant, assignment):
        suite = build_suite(tenant, assignment, timeout_s=30)
        add_case(suite, "slow", "./slow")

        outcome = run_suite(
            suite, fake_session({"./slow": {"exit_code": 124, "timed_out": True}})
        )
        assert outcome.outcomes[0].detail == "timed out after 30s"

    def test_a_failed_setup_skips_every_case_rather_than_failing_them(self, tenant, assignment):
        suite = build_suite(tenant, assignment, setup_command="pip install -r requirements.txt")
        add_case(suite, "one", "./a")
        add_case(suite, "two", "./b")

        outcome = run_suite(
            suite,
            fake_session({"pip install": {"exit_code": 1, "stderr": "no such package"}}),
        )

        assert outcome.setup_failed
        assert len(outcome.skipped) == 2
        assert outcome.failed == []
        assert "no such package" in outcome.setup_detail

    def test_stop_on_failure_leaves_the_rest_unrun(self, tenant, assignment):
        suite = build_suite(tenant, assignment, stop_on_failure=True)
        add_case(suite, "one", "./a", order=0)
        add_case(suite, "two", "./b", order=1)

        outcome = run_suite(
            suite, fake_session({"./a": {"exit_code": 1}, "./b": {"exit_code": 0}})
        )

        assert not outcome.outcomes[0].passed
        assert outcome.outcomes[1].skipped
        assert "stops on failure" in outcome.outcomes[1].detail

    def test_the_working_directory_and_environment_reach_the_command(self, tenant, assignment):
        suite = build_suite(
            tenant,
            assignment,
            working_directory="src",
            environment={"MODE": "grading", "BAD NAME": "1"},
        )
        add_case(suite, "one", "./a")

        session = fake_session({"./a": {"exit_code": 0}})
        run_suite(suite, session)

        command = session._backend.commands[0]
        assert command.startswith("cd src && ")
        assert "export MODE=grading" in command
        assert "export BAD_NAME=1" in command

    def test_stdin_is_piped_rather_than_interpolated(self, tenant, assignment):
        suite = build_suite(tenant, assignment)
        add_case(suite, "one", "./a", stdin="1 2 3; rm -rf /")

        session = fake_session({"./a": {"exit_code": 0}})
        run_suite(suite, session)

        command = session._backend.commands[0]
        assert "printf %s '1 2 3; rm -rf /'" in command

    def test_an_inactive_case_never_runs(self, tenant, assignment):
        suite = build_suite(tenant, assignment)
        add_case(suite, "one", "./a", is_active=False)

        session = fake_session({"./a": {"exit_code": 0}})
        outcome = run_suite(suite, session)

        assert outcome.outcomes == []
        assert session._backend.commands == []


class TestApi:
    def test_a_suite_is_created_with_its_cases_in_one_request(self, api, tenant, assignment):
        response = api.post(
            "/api/v1/test-suites/",
            {
                "assignment": str(assignment.id),
                "slug": "acceptance",
                "title": "Acceptance",
                "criterion_key": "correctness",
                "cases": [
                    {"key": "builds", "command": "make build", "points": 2},
                    {
                        "key": "greets",
                        "command": "./greet",
                        "expectation": "stdout_contains",
                        "expected": "hello",
                    },
                ],
            },
            format="json",
        )

        assert response.status_code == 201, response.data
        assert response.data["case_count"] == 2
        assert response.data["total_points"] == 3.0

    def test_a_suite_attached_to_nothing_is_refused(self, api):
        response = api.post(
            "/api/v1/test-suites/",
            {"slug": "orphan", "title": "Orphan", "cases": []},
            format="json",
        )
        assert response.status_code == 400
        assert "never reached" in str(response.data)

    def test_an_expectation_that_needs_a_value_is_refused_without_one(self, api, assignment):
        response = api.post(
            "/api/v1/test-suites/",
            {
                "assignment": str(assignment.id),
                "slug": "acceptance",
                "title": "Acceptance",
                "cases": [
                    {"key": "greets", "command": "./greet", "expectation": "stdout_contains"}
                ],
            },
            format="json",
        )
        assert response.status_code == 400
        assert "expected" in str(response.data)

    def test_a_broken_pattern_is_refused_before_it_reaches_a_submission(self, api, assignment):
        response = api.post(
            "/api/v1/test-suites/",
            {
                "assignment": str(assignment.id),
                "slug": "acceptance",
                "title": "Acceptance",
                "cases": [
                    {
                        "key": "version",
                        "command": "./app",
                        "expectation": "stdout_matches",
                        "expected": "v(\\d+",
                    }
                ],
            },
            format="json",
        )
        assert response.status_code == 400
        assert "not a valid pattern" in str(response.data)

    def test_duplicate_case_keys_are_refused(self, api, assignment):
        response = api.post(
            "/api/v1/test-suites/",
            {
                "assignment": str(assignment.id),
                "slug": "acceptance",
                "title": "Acceptance",
                "cases": [
                    {"key": "one", "command": "./a"},
                    {"key": "one", "command": "./b"},
                ],
            },
            format="json",
        )
        assert response.status_code == 400
        assert "duplicate case key" in str(response.data)

    def test_updating_a_suite_replaces_its_cases(self, api, tenant, assignment):
        suite = build_suite(tenant, assignment)
        add_case(suite, "old", "./old")

        response = api.patch(
            f"/api/v1/test-suites/{suite.id}/",
            {"cases": [{"key": "new", "command": "./new", "points": 5}]},
            format="json",
        )

        assert response.status_code == 200
        assert [case.key for case in suite.cases.all()] == ["new"]
        assert suite.total_points == 5.0

    def test_the_plan_shows_the_exact_commands_that_will_run(self, api, tenant, assignment):
        suite = build_suite(tenant, assignment, working_directory="src", setup_command="npm ci")
        add_case(suite, "one", "npm test", points=3)
        add_case(suite, "two", "./skip", is_active=False)

        response = api.get(f"/api/v1/test-suites/{suite.id}/plan/")

        assert response.status_code == 200
        assert response.data["setup"] == "cd src && npm ci"
        assert response.data["commands"][0]["command"] == "cd src && npm test"
        assert response.data["commands"][0]["points"] == 3.0
        assert response.data["inactive_cases"] == ["two"]

    def test_a_viewer_can_read_suites_but_not_write_them(self, tenant, assignment):
        client = APIClient()
        client.force_authenticate(user=_instructor(tenant, "watcher", Role.VIEWER))
        client.credentials(HTTP_X_TENANT=tenant.slug)

        assert client.get("/api/v1/test-suites/").status_code == 200
        assert (
            client.post(
                "/api/v1/test-suites/",
                {"assignment": str(assignment.id), "slug": "x", "title": "X"},
                format="json",
            ).status_code
            == 403
        )

    def test_suites_do_not_leak_across_tenants(self, api, tenant, assignment):
        from gradellm.tenancy.models import Tenant

        other = Tenant.objects.create(name="Elsewhere", slug="elsewhere")
        TestSuite.objects.create(
            tenant=other, rubric=None, assignment=assignment, slug="theirs", title="Theirs"
        )
        build_suite(tenant, assignment, slug="ours")

        response = api.get("/api/v1/test-suites/")
        assert [row["slug"] for row in response.data["results"]] == ["ours"]

    def test_the_catalogue_says_which_expectations_need_a_value(self, api):
        response = api.get("/api/v1/test-catalogue/")
        assert response.status_code == 200

        by_name = {row["name"]: row for row in response.data["expectations"]}
        assert by_name["exit_code"]["needs_expected"] is False
        assert by_name["stdout_contains"]["needs_expected"] is True
        assert response.data["limits"]["case_timeout_s"] == 600


class TestWorker:
    def _run(self, monkeypatch, tenant, submission, rubric, session):
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.evaluation.orchestrator import asset_view
        from gradellm.workers.base import WorkerContext, worker_registry

        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        monkeypatch.setattr(
            "gradellm.sandbox.providers.session_for_assets", lambda assets, **kw: session
        )

        worker = worker_registry.get("tests.defined")
        ctx = WorkerContext(
            run_id=str(run.id),
            tenant_slug=tenant.slug,
            assets=[asset_view(a) for a in submission.assets.all()],
            criteria=[],
        )
        evidence = worker.builder(ctx)
        return worker.run(ctx, evidence), evidence.drafts

    def test_a_defined_suite_becomes_execution_evidence_on_the_right_criterion(
        self, monkeypatch, tenant, assignment, rubric, submission
    ):
        suite = build_suite(tenant, assignment, criterion_key="correctness")
        add_case(suite, "builds", "make build", points=2)
        add_case(suite, "greets", "./greet", points=1)

        session = fake_session({"make build": {"exit_code": 0}, "./greet": {"exit_code": 1}})
        result, drafts = self._run(monkeypatch, tenant, submission, rubric, session)

        assert result.output["suites"] == 1
        assert result.output["awarded"] == 2.0
        assert result.output["points"] == 3.0

        keys = {draft.key for draft in drafts}
        assert "tests.defined.case.acceptance.builds" in keys
        assert "tests.defined.case.acceptance.greets" in keys

        ratio = next(d for d in drafts if d.key == "tests.defined.pass_ratio.acceptance")
        assert ratio.normalized_value == pytest.approx(2 / 3)
        assert ratio.modality == "execution"
        assert ratio.criterion_key == "correctness"
        assert ratio.confidence == 1.0

    def test_a_blocking_failure_is_critical(
        self, monkeypatch, tenant, assignment, rubric, submission
    ):
        suite = build_suite(tenant, assignment)
        add_case(suite, "builds", "make build", is_blocking=True)

        session = fake_session({"make build": {"exit_code": 1}})
        _, drafts = self._run(monkeypatch, tenant, submission, rubric, session)

        blocked = next(d for d in drafts if d.key == "tests.defined.blocked.acceptance")
        assert blocked.severity == "critical"

    def test_a_hidden_case_keeps_its_output_out_of_the_evidence(
        self, monkeypatch, tenant, assignment, rubric, submission
    ):
        suite = build_suite(tenant, assignment)
        add_case(suite, "secret", "./secret", hidden=True)

        session = fake_session(
            {
                "./secret": {
                    "exit_code": 1,
                    "stdout": "the answer is 42",
                    "stderr": "private expected answer",
                }
            }
        )
        _, drafts = self._run(monkeypatch, tenant, submission, rubric, session)

        case = next(d for d in drafts if d.key.endswith("case.acceptance.secret"))
        assert "stdout" not in case.value
        assert "42" not in str(case.value)
        assert "private expected answer" not in case.summary
        assert case.summary == "Hidden test failed."

    def test_no_suites_means_no_sandbox_is_opened(
        self, monkeypatch, tenant, submission, rubric
    ):
        opened = []

        def _fail(assets, **kwargs):
            opened.append(assets)
            raise AssertionError("a sandbox must not be opened when nothing is defined")

        result, drafts = self._run(monkeypatch, tenant, submission, rubric, None)
        monkeypatch.setattr("gradellm.sandbox.providers.session_for_assets", _fail)

        assert result.output == {"suites": 0}
        assert drafts == []
        assert opened == []

    def test_without_a_sandbox_nothing_is_assumed_either_way(
        self, monkeypatch, tenant, assignment, rubric, submission
    ):
        suite = build_suite(tenant, assignment)
        add_case(suite, "builds", "make build")

        result, drafts = self._run(monkeypatch, tenant, submission, rubric, None)

        assert result.output["available"] is False
        assert [d.key for d in drafts] == ["tests.defined.unavailable"]
        assert not any(d.kind == "violation" for d in drafts)

    def test_the_cache_key_changes_when_a_case_changes(
        self, monkeypatch, tenant, assignment, rubric, submission
    ):
        from gradellm.evaluation.models import EvaluationRun
        from gradellm.evaluation.orchestrator import asset_view
        from gradellm.workers.base import WorkerContext, worker_registry

        suite = build_suite(tenant, assignment)
        case = add_case(suite, "builds", "make build")

        run = EvaluationRun.objects.create(tenant=tenant, submission=submission, rubric=rubric)
        worker = worker_registry.get("tests.defined")
        ctx = WorkerContext(
            run_id=str(run.id),
            tenant_slug=tenant.slug,
            assets=[asset_view(a) for a in submission.assets.all()],
            criteria=[],
        )

        before = worker.cache_key(ctx)
        case.command = "make build --release"
        case.save()
        after = worker.cache_key(ctx)

        assert before != after


def test_no_seeded_suite_tries_to_reach_the_network_to_set_itself_up():
    import re
    from pathlib import Path

    from django.conf import settings

    commands = Path(settings.BASE_DIR) / "gradellm/core/management/commands"
    reaching = ("pip install", "pip3 install", "npm install", "apt-get", "curl ", "wget ")

    for path in commands.glob("seed_*.py"):
        source = path.read_text()
        for match in re.finditer(r'setup_command=("""|")(.*?)\1', source, re.S):
            command = match.group(2)
            offenders = [word for word in reaching if word in command]
            assert not offenders, (
                f"{path.name} sets up a suite with {offenders}, and a sandbox runs "
                "with --network none - the setup fails and every case in the suite "
                "is skipped without ever running"
            )


def test_the_demo_acceptance_suite_passes_against_the_demo_submission():
    import subprocess
    import sys
    import tempfile
    from pathlib import Path

    module = __import__("gradellm.core.management.commands.seed_demo", fromlist=["Command"])
    with tempfile.TemporaryDirectory() as workdir:
        root = Path(workdir)
        (root / "lru.py").write_text(module.SOLUTION)
        (root / "test_lru.py").write_text(module.TESTS)

        for key, _title, command, _expectation, expected, _points, _blocking in _demo_cases(
            module
        ):
            if "pytest" in command:
                continue
            result = subprocess.run(
                command, shell=True, cwd=root, capture_output=True, text=True
            )
            assert result.returncode == 0, (
                f"the demo's {key!r} case cannot pass against the submission the "
                f"demo ships: {result.stderr.strip()[:200]}"
            )
            if expected:
                assert expected in result.stdout, (
                    f"the demo's {key!r} case expects {expected!r} and the shipped "
                    f"solution prints {result.stdout.strip()!r}"
                )
    assert sys.executable


def _demo_cases(module):
    import ast
    from pathlib import Path

    source = Path(module.__file__).read_text()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Assign)
            and getattr(node.targets[0], "id", "") == "cases"
            and isinstance(node.value, ast.List)
        ):
            return [
                tuple(
                    ast.literal_eval(element) if not isinstance(element, ast.Attribute) else ""
                    for element in item.elts
                )
                for item in node.value.elts
            ]
    raise AssertionError("seed_demo defines no cases list")
