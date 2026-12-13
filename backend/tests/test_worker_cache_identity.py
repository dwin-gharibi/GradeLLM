import pytest

from gradellm.workers.base import WorkerContext
from gradellm.workers.meta import JudgePanelWorker
from gradellm.workers.sandbox import SandboxTestWorker


@pytest.mark.parametrize("provider", ["docker", "opensandbox", "kubernetes"])
@pytest.mark.parametrize(
    "setting,initial,changed",
    [
        ("SANDBOX_CPU_LIMIT", "1", "2"),
        ("SANDBOX_MEMORY_LIMIT", "1g", "2g"),
        ("SANDBOX_TIMEOUT_S", 30, 60),
    ],
)
def test_deployed_resource_ceiling_changes_test_cache_key(
    settings, provider, setting, initial, changed
):
    ctx = WorkerContext("run", "tenant", [], [])
    worker = SandboxTestWorker()
    settings.GRADELLM = {**settings.GRADELLM, "SANDBOX_PROVIDER": provider, setting: initial}
    before = worker.cache_key(ctx)
    settings.GRADELLM[setting] = changed
    assert worker.cache_key(ctx) != before


def test_panel_cache_tracks_native_media_support_for_the_same_model(settings, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "unused-for-cache-key")
    settings.GRADELLM = {
        **settings.GRADELLM,
        "AGENT_MODEL": "openrouter:example/model",
        "AGENT_MEDIA_KINDS": "image,audio",
    }
    ctx = WorkerContext("run", "tenant", [], [], config={"judges": ["langgraph-agentic"]})
    worker = JudgePanelWorker()
    assert worker._judge_names(ctx) == ["langgraph-agentic"]
    before = worker.cache_key(ctx)
    settings.GRADELLM["AGENT_MEDIA_KINDS"] = "audio"
    assert worker.cache_key(ctx) != before
