from __future__ import annotations

import pytest

from gradellm.workers.base import AssetView, CriterionView, WorkerContext, worker_registry

pytestmark = pytest.mark.django_db


def asset() -> AssetView:
    return AssetView(
        id="a1",
        path="answer.py",
        kind="code",
        mime_type="text/x-python",
        language="python",
        size_bytes=10,
        content_hash="abc123",
        detected={},
        metadata={},
    )


def criterion(**overrides) -> CriterionView:
    fields = {
        "key": "correctness",
        "title": "Correctness",
        "description": "Does it work",
        "weight": 40.0,
        "judge_prompt": "Grade strictly. Deduct for any missing test.",
        "score_anchors": [{"score": 1, "label": "poor"}],
        "is_critical": False,
        "checks": [],
    }
    fields.update(overrides)
    return CriterionView(**fields)


def key_for(worker_name: str, view: CriterionView) -> str:
    known = asset()
    context = WorkerContext(
        run_id="r1",
        tenant_slug="demo",
        assets=[known],
        criteria=[view],
        asset=known,
        criterion=view,
        config={},
        upstream=[],
    )
    return worker_registry.get(worker_name).cache_key(context)


WORKERS = ["judge.panel", "rules.evaluate", "agent.langgraph"]


def test_judging_cache_tracks_assignment_instructions_and_asset_names():
    from dataclasses import replace

    view = asset()
    ctx = WorkerContext(
        run_id="r", tenant_slug="demo", assets=[view], criteria=[], criterion=criterion()
    )
    key = worker_registry.get("judge.panel").cache_key
    assert (
        len(
            {
                key(ctx),
                key(replace(ctx, instructions="Use the revised design brief")),
                key(replace(ctx, seed=5)),
                key(replace(ctx, assets=[replace(view, path="test_answer.py")])),
            }
        )
        == 4
    )


def test_sandbox_execution_cache_is_bound_to_the_provider_and_image(settings):
    view = criterion()
    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": "local"}
    local = key_for("sandbox.tests", view)

    settings.GRADELLM = {
        **settings.GRADELLM,
        "SANDBOX_PROVIDER": "docker",
        "SANDBOX_IMAGE": "gradellm/sandbox:previous",
    }
    previous_image = key_for("sandbox.tests", view)

    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_IMAGE": "gradellm/sandbox:current"}
    assert len({local, previous_image, key_for("sandbox.tests", view)}) == 3


@pytest.mark.parametrize("worker", WORKERS)
class TestWhatMakesACachedStepStale:
    @pytest.mark.parametrize(
        "change",
        [
            {"judge_prompt": "Grade generously. Reward effort."},
            {"score_anchors": [{"score": 5, "label": "excellent"}]},
            {"description": "Something else entirely"},
            {"title": "Correctness and rigour"},
            {"is_critical": True},
            {"checks": [{"type": "rule", "config": {"id": "has_tests"}}]},
        ],
        ids=["prompt", "anchors", "description", "title", "critical", "checks"],
    )
    def test_editing_the_criterion_invalidates_it(self, worker, change):
        if worker not in worker_registry:
            pytest.skip(f"{worker} is not registered")

        before = key_for(worker, criterion())
        after = key_for(worker, criterion(**change))

        assert before != after, (
            f"changing {sorted(change)} leaves the cache key unchanged, so a "
            "re-run replays the judgement made under the old rubric and the "
            "edit silently has no effect on the grade"
        )

    def test_moving_only_the_weight_does_not(self, worker):
        if worker not in worker_registry:
            pytest.skip(f"{worker} is not registered")

        assert key_for(worker, criterion()) == key_for(worker, criterion(weight=10.0)), (
            "weight is applied when the grade is aggregated, not when the "
            "evidence is produced, so re-judging on a weight change would pay "
            "a model for an answer it already gave"
        )


@pytest.mark.parametrize(
    ("provider", "option"),
    [
        ("opensandbox", "URL"),
        ("opensandbox", "IMAGE"),
        ("kubernetes", "NAMESPACE"),
        ("kubernetes", "IMAGE"),
        ("kubernetes", "RUNTIME_CLASS"),
        ("kubernetes", "ISOLATION_VERIFIED"),
    ],
)
def test_remote_provider_changes_invalidate_cached_evidence(
    settings, monkeypatch, provider, option
):
    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": provider}
    setting = f"GRADELLM_{provider.upper()}_{option}"
    monkeypatch.setenv(setting, "first")
    first = key_for("sandbox.tests", criterion())
    monkeypatch.setenv(setting, "second")
    assert first != key_for("sandbox.tests", criterion())


def test_research_findings_are_specific_to_a_run(tenant):
    from dataclasses import replace

    from gradellm.graders.models import GraderProfile

    ctx = WorkerContext(
        run_id="one",
        tenant_slug=tenant.slug,
        assets=[asset()],
        criteria=[],
        criterion=criterion(),
    )
    key = worker_registry.get("agent.langgraph").cache_key
    assert key(ctx) == key(replace(ctx, run_id="two"))
    GraderProfile.objects.create(
        tenant=tenant, slug="research", title="Research", skills=["read", "web_search"]
    )
    assert key(ctx) != key(replace(ctx, run_id="two"))
