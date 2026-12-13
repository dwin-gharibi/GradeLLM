import pytest

from gradellm.actions.base import ActionRefused
from gradellm.actions.rejudge import _resolve_panel
from gradellm.configuration.services import save_configuration
from gradellm.core.exceptions import ConfigurationError
from gradellm.evaluation.models import EvaluationRun
from gradellm.evaluation.orchestrator import Orchestrator, criterion_view
from gradellm.evaluation.services import create_run
from gradellm.judges.base import judge_registry
from gradellm.workers.base import WorkerContext, worker_registry

pytestmark = pytest.mark.django_db

SELECTORS = [
    ("judge.panel", "judges"),
    ("judge.agentic", "agentic_judges"),
    ("agent.langgraph", "langgraph_judges"),
]


@pytest.mark.parametrize(("worker", "field"), SELECTORS)
@pytest.mark.parametrize("nested", [False, True])
def test_invalid_selections_never_start_a_run(tenant, submission, worker, field, nested):
    save_configuration(tenant, {"judges": {"max_panel_size": 2}})
    for value in (
        "langgraph-free",
        None,
        [],
        [" "],
        [1],
        ["langgraph-free", " langgraph-free "],
        ["langgraph-free", "langgraph-agentic", "claude-agentic"],
    ):
        options = {"worker_config": {worker: {field: value}}} if nested else {field: value}
        options["max_panel_size"] = 100
        with pytest.raises(ConfigurationError, match=field):
            create_run(submission=submission, options=options)
    assert not EvaluationRun.objects.filter(submission=submission).exists()


@pytest.mark.parametrize(("worker", "field"), SELECTORS)
def test_worker_selection_wins_and_is_pinned_in_saved_options(submission, worker, field):
    run = create_run(
        submission=submission,
        options={
            field: ["langgraph-agentic"],
            "worker_config": {worker: {field: [" langgraph-free "]}},
        },
    )
    run.refresh_from_db()
    step = next(s for s in Orchestrator(run).plan().steps if s.worker_name == worker)
    assert step.config[field] == run.options[field] == ["langgraph-free"]


def test_sandbox_alias_obeys_the_same_limit(tenant, submission):
    save_configuration(tenant, {"judges": {"max_panel_size": 1}})
    options = {"worker_config": {"judge.agentic": {"judges": ["langgraph-free"]}}}
    run = create_run(submission=submission, options=options)
    assert run.options["agentic_judges"] == ["langgraph-free"]
    options["worker_config"]["judge.agentic"]["judges"].append("claude-agentic")
    with pytest.raises(ConfigurationError, match="at most 1"):
        create_run(submission=submission, options=options)


@pytest.mark.parametrize(("worker", "field"), SELECTORS)
def test_omitted_and_explicitly_empty_worker_selections_differ(settings, mocker, worker, field):
    judge = judge_registry.get("langgraph-free")
    mocker.patch.object(judge, "is_available", return_value=True)
    settings.GRADELLM = {
        **settings.GRADELLM,
        "DEFAULT_JUDGES": [judge.name],
        "AGENTIC_JUDGES": [judge.name],
        "LANGGRAPH_JUDGES": [judge.name],
    }
    ctx = WorkerContext(run_id="", tenant_slug="", assets=[], criteria=[])
    selected = worker_registry.get(worker)._judge_names
    assert selected(ctx) == [judge.name]
    ctx.config[field] = []
    assert selected(ctx) == []
    ctx.config[field] = [judge.name, judge.name]
    assert selected(ctx) == [judge.name]


@pytest.mark.parametrize("probe_raises", [False, True])
def test_unavailable_agents_never_start_a_sandbox_or_rejudge(rubric, mocker, probe_raises):
    judge = judge_registry.get("langgraph-free")
    mocker.patch.object(
        judge,
        "is_available",
        return_value=(False, "offline"),
        side_effect=RuntimeError("failed to probe") if probe_raises else None,
    )
    mocker.patch.object(judge, "unavailable_reason", return_value="unavailable")
    start = mocker.patch("gradellm.sandbox.providers.session_for_worker")
    criterion = criterion_view(rubric.criteria.get(key="quality"))
    for worker_name, field in SELECTORS[1:]:
        worker = worker_registry.get(worker_name)
        ctx = WorkerContext(
            run_id="",
            tenant_slug=rubric.tenant.slug,
            assets=[],
            criteria=[criterion],
            criterion=criterion,
            config={"agentic": True, "langgraph": True, field: [judge.name]},
        )
        assert worker.cache_fields(ctx)["judges"][0][3] is False
        result = worker.run(ctx, worker.builder(ctx))
        assert result.output["available"] is False
        assert not result.cacheable
    start.assert_not_called()
    with pytest.raises(ActionRefused, match=judge.name):
        _resolve_panel([judge.name])
