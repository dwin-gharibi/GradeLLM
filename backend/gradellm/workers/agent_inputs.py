from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import WorkerContext

EXCERPT_BUDGET = 24_000
AGENT_FLAGS = {"agent.langgraph": "langgraph", "judge.agentic": "agentic"}


def agent_review_enabled(worker: str, ctx: WorkerContext) -> bool:
    flag = AGENT_FLAGS[worker]
    return bool(ctx.criterion) and (
        bool(ctx.option(flag, False))
        or any(
            check.get("type") == "judge" and (check.get("config") or {}).get(flag)
            for check in ctx.criterion.checks or []
        )
    )


def configured_agents(names: list[str]) -> list:
    from gradellm.judges.base import judge_registry, sandbox_capable

    return [judge_registry.get(name) for name in sandbox_capable(names)]


def available_agents(names: list[str], evidence: EvidenceBuilder, key: str) -> list:
    from gradellm.judges.base import judge_available

    agents = [agent for agent in configured_agents(names) if judge_available(agent)]
    selected = {agent.name for agent in agents}
    missing = [name for name in names if name not in selected]
    if missing or not agents:
        evidence.error(
            key,
            "One or more requested agent reviewers are unavailable.",
            detail={"requested": names, "unavailable": missing},
        )
    return agents


def agent_excerpts(ctx: WorkerContext) -> list[dict]:
    kinds = set(getattr(ctx.criterion, "applies_to_kinds", []) or [])
    assets = [asset for asset in ctx.assets if not kinds or asset.kind in kinds]
    excerpts = []
    remaining = EXCERPT_BUDGET
    for asset in sorted(assets, key=lambda asset: -asset.size_bytes):
        if remaining <= 0:
            break
        text = (asset.text or "")[:remaining]
        if not text.strip():
            continue
        remaining -= len(text)
        excerpts.append({"path": asset.path, "language": asset.language, "content": text})
    return excerpts
