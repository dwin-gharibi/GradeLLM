from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

import structlog

from gradellm.core.exceptions import CyclicDependency
from gradellm.workers.base import BaseWorker, worker_registry

logger = structlog.get_logger(__name__)


@dataclass
class PlannedStep:
    key: str
    worker: BaseWorker
    label: str
    asset_id: str | None = None
    criterion_key: str | None = None
    config: dict = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)

    @property
    def worker_name(self) -> str:
        return self.worker.name


@dataclass
class EvaluationPlan:
    steps: list[PlannedStep]
    missing_workers: list[str] = field(default_factory=list)
    unavailable_workers: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    def order(self) -> list[PlannedStep]:
        return topological_sort(self.steps)

    @property
    def estimated_duration_s(self) -> int:
        return sum(s.worker.estimated_duration_s for s in self.steps)

    def summary(self) -> dict:
        by_worker: dict[str, int] = {}
        for step in self.steps:
            by_worker[step.worker_name] = by_worker.get(step.worker_name, 0) + 1
        return {
            "step_count": len(self.steps),
            "by_worker": by_worker,
            "estimated_duration_s": self.estimated_duration_s,
            "missing_workers": self.missing_workers,
            "unavailable_workers": self.unavailable_workers,
            "notes": self.notes,
        }


def topological_sort(steps: list[PlannedStep]) -> list[PlannedStep]:
    by_key = {step.key: step for step in steps}
    indegree = {step.key: 0 for step in steps}
    dependents: dict[str, list[str]] = {step.key: [] for step in steps}

    for step in steps:
        for dep in step.depends_on:
            if dep not in by_key:
                continue
            indegree[step.key] += 1
            dependents[dep].append(step.key)

    ready = deque(s.key for s in steps if indegree[s.key] == 0)
    ordered: list[PlannedStep] = []

    while ready:
        key = ready.popleft()
        ordered.append(by_key[key])
        for dependent in dependents[key]:
            indegree[dependent] -= 1
            if indegree[dependent] == 0:
                ready.append(dependent)

    if len(ordered) != len(steps):
        stuck = sorted(set(by_key) - {s.key for s in ordered})
        raise CyclicDependency(f"cycle in evaluation graph involving: {stuck}")
    return ordered


def _binaries_available(worker: BaseWorker) -> bool:
    import shutil

    return all(shutil.which(binary) for binary in worker.requires_binaries)


class GraphBuilder:
    def __init__(
        self,
        *,
        assets: list,
        criteria: list,
        options: dict | None = None,
        stages: list[dict] | None = None,
    ) -> None:
        self.stages = stages
        self.assets = assets
        self.criteria = criteria
        self.options = options or {}
        self._allow: set[str] | None = (
            set(self.options["workers"]) if self.options.get("workers") else None
        )
        self._deny: set[str] = set(self.options.get("exclude_workers", []))

    def _is_enabled(self, name: str) -> bool:
        if name in self._deny:
            return False
        return self._allow is None or name in self._allow

    def _requested_workers(self, missing: list[str]) -> set[str]:
        requested: set[str] = set()
        for criterion in self.criteria:
            for check in criterion.checks.all():
                name = (check.config or {}).get("worker")
                if not name:
                    continue
                if name not in worker_registry:
                    if name not in missing:
                        missing.append(name)
                    continue
                requested.add(name)
        return requested

    def _expand_dependencies(self, names: set[str], missing: list[str]) -> set[str]:
        resolved: set[str] = set()
        queue = list(names)
        while queue:
            name = queue.pop()
            if name in resolved:
                continue
            worker = worker_registry.try_get(name)
            if worker is None:
                if name not in missing:
                    missing.append(name)
                continue
            resolved.add(name)
            queue.extend(worker.depends_on)
        return resolved

    def build(self) -> EvaluationPlan:
        missing: list[str] = []
        unavailable: list[str] = []
        notes: list[str] = []

        present_kinds = {asset.kind for asset in self.assets}

        selected: set[str] = set(self._requested_workers(missing))
        for worker in worker_registry.all():
            if worker.scope == "submission":
                selected.add(worker.name)
            elif not worker.accepts or present_kinds & set(worker.accepts):
                selected.add(worker.name)

        selected = self._expand_dependencies(selected, missing)
        selected = {name for name in selected if self._is_enabled(name)}

        runnable: list[BaseWorker] = []
        for name in sorted(selected):
            worker = worker_registry.get(name)
            if worker.scope == "stage" or (
                self.stages and worker.scope == "criterion" and worker.costs_money
            ):
                continue
            if not _binaries_available(worker):
                unavailable.append(name)
                continue
            runnable.append(worker)

        steps: list[PlannedStep] = []
        produced_by: dict[str, list[str]] = {}
        worker_options = {
            "judge.panel": ("judges",),
            "judge.agentic": ("agentic", "agentic_judges"),
            "agent.langgraph": ("langgraph", "langgraph_judges"),
        }

        for worker in runnable:
            worker_config = {
                key: self.options[key]
                for key in worker_options.get(worker.name, ())
                if key in self.options
            }
            worker_config.update(self.options.get("worker_config", {}).get(worker.name, {}))

            if worker.scope == "submission":
                step = PlannedStep(
                    key=f"{worker.name}:*",
                    worker=worker,
                    label=worker.name,
                    config=worker_config,
                )
                steps.append(step)
                produced_by.setdefault(worker.name, []).append(step.key)
                continue

            if worker.scope == "criterion":
                for criterion in self.criteria:
                    wanted = set(criterion.applies_to_kinds or [])
                    if wanted and not (wanted & present_kinds):
                        continue
                    step = PlannedStep(
                        key=f"{worker.name}:{criterion.key}",
                        worker=worker,
                        label=f"{worker.name}:{criterion.key}",
                        criterion_key=criterion.key,
                        config=worker_config,
                    )
                    steps.append(step)
                    produced_by.setdefault(worker.name, []).append(step.key)
                continue

            for asset in self.assets:
                if not worker.matches(asset):
                    continue
                step = PlannedStep(
                    key=f"{worker.name}:{asset.id}",
                    worker=worker,
                    label=f"{worker.name}:{asset.path}",
                    asset_id=str(asset.id),
                    config=worker_config,
                )
                steps.append(step)
                produced_by.setdefault(worker.name, []).append(step.key)

        self._wire_dependencies(steps, produced_by)
        if self.stages:
            dependencies = [step.key for step in steps]
            for number, stage in enumerate(self.stages, start=1):
                key = f"judge.stage:{number}"
                steps.append(
                    PlannedStep(
                        key=key,
                        worker=worker_registry.get("judge.stage"),
                        label=f"Stage {number} · {stage['title']}",
                        config={
                            **self.options.get("worker_config", {}).get("judge.stage", {}),
                            "number": number,
                            "branches": stage["branches"],
                        },
                        depends_on=dependencies,
                    )
                )
                dependencies = [key]

        plan = EvaluationPlan(
            steps=steps,
            missing_workers=missing,
            unavailable_workers=unavailable,
            notes=notes,
        )
        plan.order()
        logger.info("graph.built", **plan.summary())
        return plan

    @staticmethod
    def _wire_dependencies(steps: list[PlannedStep], produced_by: dict[str, list[str]]) -> None:
        by_key = {s.key: s for s in steps}
        for step in steps:
            for dep_name in step.worker.depends_on:
                candidates = produced_by.get(dep_name, [])
                if not candidates:
                    continue
                same_asset = f"{dep_name}:{step.asset_id}" if step.asset_id else None
                if same_asset and same_asset in by_key:
                    step.depends_on.append(same_asset)
                else:
                    step.depends_on.extend(candidates)
