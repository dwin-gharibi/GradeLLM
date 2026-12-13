from unittest.mock import MagicMock

import pytest

from gradellm.evaluation.orchestrator import criterion_view, run_evaluation
from gradellm.evaluation.services import create_run
from gradellm.evidence.models import Evidence
from gradellm.sandbox.base import ExecResult
from gradellm.scoring.aggregator import aggregate_run
from gradellm.testing.worker import DefinedTestWorker
from gradellm.tools.actions import ToolContext, read_evidence, run_tests
from gradellm.workers.base import WorkerContext, worker_registry
from gradellm.workers.meta import JudgePanelWorker
from tests.test_grading_selection import make_suite

pytestmark = pytest.mark.django_db

AGENTS = ("agent.langgraph", "judge.agentic")


def tool_context(run):
    session = MagicMock()
    session.exec.side_effect = lambda command, **kwargs: ExecResult(
        command=command, exit_code=0
    )
    return ToolContext(
        run_id=str(run.pk),
        tenant_slug=run.tenant.slug,
        criterion_key="correctness",
        session=session,
    )


@pytest.mark.parametrize("legacy", [False, True], ids=["new", "persisted"])
def test_zero_weight_suite_is_reported_but_never_scored_or_sent_to_reviewers(
    assignment, rubric, submission, monkeypatch, legacy
):
    criterion = rubric.criteria.get(key="correctness")
    criterion.modality_weights = {"execution": 0.6, "static": 0.4}
    criterion.save()
    suite = make_suite(assignment, "diagnostic", weight=0)
    run = create_run(
        submission=submission,
        options={"workers": ["tests.defined"], "test_suite_ids": [str(suite.pk)]},
    )
    Evidence.objects.create(
        tenant=run.tenant,
        run=run,
        criterion=criterion,
        producer="code.metrics",
        key="syntax.valid",
        kind="metric",
        modality="static",
        normalized_value=1,
    )
    ctx = tool_context(run)
    key = "tests.defined.pass_ratio.diagnostic"
    if legacy:
        Evidence.objects.create(
            tenant=run.tenant,
            run=run,
            criterion=criterion,
            producer="tests.defined",
            key=key,
            kind="metric",
            modality="execution",
            normalized_value=1,
            weight=0,
        )
        aggregate_run(run)
    else:
        monkeypatch.setattr(
            "gradellm.sandbox.providers.session_for_worker", lambda _: ctx.session
        )
        run_evaluation(run)
        ctx.session.exec.assert_called_once()
        assert run.evidence.get(key="tests.defined.case.diagnostic.case").value["passed"]
        ratio = run.evidence.get(key=key)
        assert ratio.value["value"] == 1
        assert ratio.normalized_value is None
    score = run.criterion_scores.get(criterion=criterion)
    assert score.points == criterion.weight
    assert [m["modality"] for m in score.breakdown["modalities"]] == ["static"]
    ctx.criterion = criterion_view(criterion)
    for facts in [
        JudgePanelWorker()._facts(ctx, criterion.key),
        *(worker_registry.get(name)._facts(ctx) for name in AGENTS),
    ]:
        assert [fact["key"] for fact in facts] == ["syntax.valid"]
    assert "diagnostic" not in read_evidence(ctx)
    ctx.session.exec.reset_mock()
    assert "diagnostic" not in run_tests(ctx)
    ctx.session.exec.assert_not_called()


@pytest.mark.parametrize("selected", [True, False], ids=["subset", "none"])
def test_agent_test_tool_respects_selection_for_all_named_and_missing_suites(
    submission, assignment, selected
):
    first = make_suite(assignment, "first")
    make_suite(assignment, "excluded")
    run = create_run(
        submission=submission,
        options={"test_suite_ids": [str(first.pk)] if selected else []},
    )
    make_suite(assignment, "later")
    ctx = tool_context(run)
    for slug in ("", "first", "excluded", "later", "unknown"):
        ctx.session.exec.reset_mock()
        output = run_tests(ctx, slug)
        if selected and slug in ("", "first"):
            assert [call.args[0] for call in ctx.session.exec.call_args_list] == ["first"]
            assert "1 passed" in output
        else:
            ctx.session.exec.assert_not_called()
            assert "no active suite" in output
        if slug == "unknown":
            assert "excluded" not in output and "later" not in output
            assert ("first" in output) is selected


@pytest.mark.parametrize("change", ["edit", "delete", "disable", "unpin"])
def test_one_changed_suite_blocks_the_entire_selection_for_worker_and_tools(
    submission, assignment, change
):
    first = make_suite(assignment, "first")
    second = make_suite(assignment, "second")
    run = create_run(
        submission=submission,
        options={"test_suite_ids": [str(first.pk), str(second.pk)]},
    )
    if change == "edit":
        second.cases.update(command="changed-private-command")
    elif change == "delete":
        second.delete()
    elif change == "disable":
        second.is_active = False
        second.save()
    else:
        del run.options["test_suite_fingerprints"]
        run.save(update_fields=["options"])
    ctx = tool_context(run)
    assert DefinedTestWorker()._suites(ctx) is None
    for slug in ("", "first", "second", "other"):
        output = run_tests(ctx, slug)
        ctx.session.exec.assert_not_called()
        assert "changed" in output
        assert "changed-private-command" not in output


@pytest.mark.parametrize("worker", AGENTS)
def test_agent_cache_tracks_only_selected_test_definitions(
    submission, assignment, rubric, worker
):
    first = make_suite(assignment, "first")
    second = make_suite(assignment, "second")
    pinned = create_run(submission=submission, options={"test_suite_ids": [str(first.pk)]})
    empty = create_run(submission=submission, options={"test_suite_ids": []})
    ctx = WorkerContext(
        run_id=str(pinned.pk),
        tenant_slug=pinned.tenant.slug,
        assets=[],
        criteria=[],
        criterion=criterion_view(rubric.criteria.get(key="correctness")),
        config={
            "agentic": True,
            "langgraph": True,
            "agentic_judges": [],
            "langgraph_judges": [],
        },
    )
    key = worker_registry.get(worker).cache_key
    before = key(ctx)
    second.cases.update(command="other")
    assert key(ctx) == before
    first.cases.update(command="changed")
    changed = key(ctx)
    ctx.run_id = str(empty.pk)
    assert len({before, changed, key(ctx)}) == 3
