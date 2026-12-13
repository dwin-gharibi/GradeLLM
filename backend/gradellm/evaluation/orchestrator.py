from __future__ import annotations

import time
import traceback
from dataclasses import asdict, replace
from decimal import Decimal

import structlog
from django.db import InterfaceError, OperationalError, transaction
from django.db.models import F, Sum
from django.utils import timezone

from gradellm.core.enums import Modality, RunStatus, StepStatus
from gradellm.core.exceptions import BudgetExceeded, RunCancelled, TransientError, WorkerError
from gradellm.core.hashing import stable_hash
from gradellm.evaluation.graph import EvaluationPlan, GraphBuilder
from gradellm.evaluation.locking import run_lock
from gradellm.evaluation.models import EvaluationRun, EvaluationStep, StepCacheEntry
from gradellm.evidence.builder import EvidenceDraft
from gradellm.evidence.models import Evidence
from gradellm.observability import metrics
from gradellm.workers.base import AssetView, CriterionView, WorkerContext, WorkerResult

logger = structlog.get_logger(__name__)

DEFAULT_STEP_TIMEOUT_S = 120


def asset_view(asset, *, tenant=None) -> AssetView:
    tenant = tenant or asset.submission.tenant
    if asset.tenant_id != tenant.pk:
        raise WorkerError("asset", "A submission file is unavailable in this workspace.")
    return AssetView(
        id=str(asset.id),
        path=asset.path,
        kind=asset.kind,
        mime_type=asset.mime_type,
        language=asset.language,
        size_bytes=asset.size_bytes,
        content_hash=asset.content_hash,
        detected=dict(asset.detected or {}),
        metadata=dict(asset.metadata or {}),
        text=asset.text_content or "",
        storage_key=asset.storage_key,
        tenant_slug=tenant.slug,
    )


def criterion_view(criterion) -> CriterionView:
    return CriterionView(
        key=criterion.key,
        title=criterion.title,
        description=criterion.description,
        weight=criterion.weight,
        judge_prompt=criterion.judge_prompt,
        score_anchors=list(criterion.score_anchors or []),
        is_critical=criterion.is_critical,
        applies_to_kinds=list(criterion.applies_to_kinds or []),
        checks=[
            {
                "key": c.key,
                "type": c.check_type,
                "config": c.config,
                "weight": c.weight,
                "penalty": c.penalty,
                "bonus": c.bonus,
                "is_blocking": c.is_blocking,
            }
            for c in criterion.checks.all()
        ],
    )


_ESCALATION_BUCKETS = (
    ("confidence", "low_confidence"),
    ("disagree", "judge_disagreement"),
    ("spread", "judge_disagreement"),
    ("execution", "missing_execution_evidence"),
    ("evidence", "thin_evidence"),
    ("failed", "worker_failure"),
    ("integrity", "integrity_flag"),
)


def _escalation_bucket(reason: str) -> str:
    lowered = (reason or "").lower()
    for needle, bucket in _ESCALATION_BUCKETS:
        if needle in lowered:
            return bucket
    return "other"


class Orchestrator:
    def __init__(self, run: EvaluationRun, *, option_overrides: dict | None = None) -> None:
        self.run = run
        self.tenant = run.tenant
        self.submission = run.submission
        self.rubric = run.rubric
        self.options = {**dict(run.options or {}), **(option_overrides or {})}
        self._assets = list(self.submission.assets.all())
        self._criteria = list(self.rubric.criteria.prefetch_related("checks"))
        self._asset_views = {str(a.id): asset_view(a, tenant=self.tenant) for a in self._assets}
        self._criterion_views = {c.key: criterion_view(c) for c in self._criteria}
        self._asset_by_path = {a.path: a for a in self._assets}
        self._criterion_by_key = {c.key: c for c in self._criteria}
        self._spent_usd = Decimal("0")
        self._budget_usd = self.options.get("budget_usd")

    def plan(self) -> EvaluationPlan:
        return GraphBuilder(
            assets=self._assets,
            criteria=self._criteria,
            options=self.options,
            stages=self.rubric.metadata.get("grading_stages"),
        ).build()

    def execute(self, *, queue_followup: bool = False) -> EvaluationRun:
        from gradellm.observability import logging as obs_logging

        run = self.run
        with obs_logging.context(
            run_id=str(run.id),
            tenant=self.tenant.slug,
            rubric=f"{self.rubric.slug}@{self.rubric.version}",
        ):
            return self._execute(run, queue_followup)

    def _execute(self, run, queue_followup: bool) -> EvaluationRun:
        from gradellm.evaluation.services import reviewed_input_error

        if run.started_at is None:
            run.status = RunStatus.RUNNING
            run.started_at = timezone.now()
            run.manifest = self._build_manifest()
            claimed = (
                EvaluationRun.objects.filter(pk=run.pk, started_at__isnull=True)
                .exclude(status__in=RunStatus.terminal())
                .update(
                    status=run.status,
                    started_at=run.started_at,
                    manifest=run.manifest,
                    updated_at=run.started_at,
                )
            )
            if not claimed:
                run.refresh_from_db()
                return run

        if problem := reviewed_input_error(run):
            run.status = RunStatus.FAILED
            run.error = problem
            run.finished_at = timezone.now()
            run.pending_followup = None
            run.save(
                update_fields=[
                    "status",
                    "error",
                    "finished_at",
                    "pending_followup",
                    "updated_at",
                ]
            )
            metrics.runs_total.labels(status=RunStatus.FAILED).inc()
            self._notify_finished()
            return run

        try:
            steps = self._persist_plan()
            self._execute_steps(steps)
            incomplete = next(
                (
                    step
                    for step in steps
                    if step.worker == "judge.stage" and step.status != StepStatus.SUCCEEDED
                ),
                None,
            )
            if incomplete is not None:
                run.status = RunStatus.FAILED
                run.error = f"{incomplete.label}: {incomplete.error}"
                run.finished_at = timezone.now()
                run.total_cost_usd = sum(step.cost_usd for step in steps)
                run.total_tokens = sum(step.tokens_used for step in steps)
                run.save(
                    update_fields=[
                        "status",
                        "error",
                        "finished_at",
                        "total_cost_usd",
                        "total_tokens",
                        "updated_at",
                    ]
                )
                metrics.runs_total.labels(status=run.status).inc()
                self._notify_finished()
                return run
            self._finalise(queue_followup=queue_followup)
        except RunCancelled:
            self._mark_cancelled()
            metrics.runs_total.labels(status=RunStatus.CANCELLED).inc()
            return run
        except (InterfaceError, OperationalError):
            raise
        except Exception as exc:
            logger.exception("run.failed", run_id=str(run.id))
            self._mark_failed(exc)
            metrics.runs_total.labels(status=RunStatus.FAILED).inc()
            self._notify_finished()
            raise

        metrics.runs_total.labels(status=run.status).inc()
        metrics.run_duration.observe(
            max(0.0, (run.finished_at - run.started_at).total_seconds())
        )
        grade = getattr(run, "grade", None)
        if grade is not None:
            metrics.run_confidence.observe(float(grade.confidence))
            for reason in grade.review_reasons or []:
                metrics.escalations_total.labels(reason=_escalation_bucket(reason)).inc()

        return run

    def _mark_cancelled(self) -> None:
        now = timezone.now()
        EvaluationRun.objects.filter(pk=self.run.pk).update(
            status=RunStatus.CANCELLED, finished_at=now, updated_at=now
        )
        self.run.status = RunStatus.CANCELLED
        self.run.finished_at = now
        logger.info("run.cancelled", run_id=str(self.run.id))

    def _mark_failed(self, exc: Exception) -> None:
        from django.db import connection, transaction

        detail = f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=8)}"

        try:
            if connection.needs_rollback:
                transaction.set_rollback(False)
        except transaction.TransactionManagementError:
            pass

        try:
            with transaction.atomic():
                EvaluationRun.objects.filter(pk=self.run.pk).update(
                    status=RunStatus.FAILED,
                    error=detail[:8000],
                    finished_at=timezone.now(),
                    updated_at=timezone.now(),
                )
        except Exception:
            logger.warning(
                "run.failure_not_recorded",
                run_id=str(self.run.id),
                reason="the database was unusable when the run failed",
            )
            return

        self.run.status = RunStatus.FAILED
        self.run.error = detail[:8000]

    def _build_manifest(self) -> dict:
        from gradellm.judges.base import judge_registry
        from gradellm.workers.base import worker_registry

        return {
            "schema": 1,
            "rubric": {
                "id": str(self.rubric.id),
                "slug": self.rubric.slug,
                "version": self.rubric.version,
                "fingerprint": self.rubric.fingerprint or self.rubric.compute_fingerprint(),
            },
            "submission": {
                "id": str(self.submission.id),
                "assets": sorted(
                    [{"path": a.path, "hash": a.content_hash} for a in self._assets],
                    key=lambda item: item["path"],
                ),
            },
            "workers": {r.name: r.version for r in worker_registry.registrations()},
            "judges": {r.name: r.version for r in judge_registry.registrations()},
            "options": self.options,
            "seed": self.options.get("seed", 0),
            "created_at": timezone.now().isoformat(),
        }

    @transaction.atomic
    def _persist_plan(self, plan: EvaluationPlan | None = None) -> list[EvaluationStep]:
        existing = list(self.run.steps.select_related("criterion").order_by("created_at", "id"))
        if existing:
            return existing

        plan = plan or self.plan()
        ordered = plan.order()
        by_key = {
            planned.key: EvaluationStep(
                tenant=self.tenant,
                run=self.run,
                worker=planned.worker_name,
                worker_version=planned.worker.version,
                label=planned.label,
                asset_id=planned.asset_id,
                criterion=self._criterion_by_key.get(planned.criterion_key or ""),
                config=planned.config,
                status=StepStatus.PENDING,
            )
            for planned in ordered
        }
        EvaluationStep.objects.bulk_create(by_key.values(), batch_size=500)
        edge = EvaluationStep.depends_on.through
        edge.objects.bulk_create(
            [
                edge(from_evaluationstep=by_key[planned.key], to_evaluationstep=by_key[key])
                for planned in ordered
                for key in dict.fromkeys(planned.depends_on)
                if key in by_key
            ],
            batch_size=1000,
        )

        if plan.missing_workers or plan.unavailable_workers:
            self.run.manifest = {
                **self.run.manifest,
                "missing_workers": plan.missing_workers,
                "unavailable_workers": plan.unavailable_workers,
            }
            self.run.save(update_fields=["manifest", "updated_at"])

        return list(by_key.values())

    def _execute_steps(self, steps: list[EvaluationStep]) -> None:
        outputs: dict[str, dict] = {}
        cancelled = False
        by_id = {step.pk: step for step in steps}
        dependencies = {step.pk: [] for step in steps}
        edges = EvaluationStep.depends_on.through.objects.filter(
            from_evaluationstep__run=self.run
        ).values_list("from_evaluationstep_id", "to_evaluationstep_id")
        for child, parent in edges:
            dependencies[child].append(by_id[parent])
        satisfied = StepStatus.satisfied()

        for step in steps:
            if step.status in StepStatus.terminal():
                if step.status in (StepStatus.SUCCEEDED, StepStatus.CACHED):
                    self._remember_output(step, outputs)
                    self._spent_usd += step.cost_usd
                continue
            if cancelled or self._cancellation_requested():
                cancelled = True
                self._skip(step, "the run was cancelled before this step started")
                continue
            if any(
                dep.status not in satisfied
                or (dep.worker == "judge.stage" and dep.status == StepStatus.SKIPPED)
                for dep in dependencies[step.pk]
            ):
                self._skip(step, "an upstream step failed")
                continue
            try:
                if step.status == StepStatus.RUNNING and not step.can_retry:
                    raise TransientError("Worker stopped during the final permitted attempt")
                self._execute_step(step, outputs)
            except BudgetExceeded as exc:
                self._skip(step, str(exc))
            except (InterfaceError, OperationalError):
                raise
            except Exception as exc:
                self._fail_step(step, exc)

        if cancelled or self._cancellation_requested():
            raise RunCancelled(f"run {self.run.id} was cancelled")

    def _cancellation_requested(self) -> bool:
        return EvaluationRun.objects.filter(
            pk=self.run.pk, cancel_requested_at__isnull=False
        ).exists()

    def execute_step(
        self, step: EvaluationStep, *, outputs: dict[str, dict] | None = None
    ) -> EvaluationStep:
        try:
            self._execute_step(step, outputs if outputs is not None else {})
        except BudgetExceeded as exc:
            self._skip(step, str(exc))
        except Exception as exc:
            self._fail_step(step, exc)
        step.refresh_from_db()
        return step

    @staticmethod
    def _remember_output(step: EvaluationStep, outputs: dict[str, dict]) -> None:
        if step.asset_id:
            group = outputs.setdefault(step.worker, {})
            group[str(step.asset_id)] = step.output
            group.update(step.output)
        else:
            outputs[step.worker] = step.output

    def _execute_step(self, step: EvaluationStep, outputs: dict[str, dict]) -> None:
        from gradellm.workers.base import worker_registry

        worker = worker_registry.get(step.worker)
        ctx = self._context_for(step, outputs)
        step.cache_key = worker.cache_key(ctx)

        reuse = worker.reuse_step_output and not self.options.get("no_cache")
        cached = self._cache_lookup(step.cache_key) if reuse else None
        if cached is not None:
            metrics.cache_lookups.labels(worker=step.worker, result="hit").inc()
            self._replay_cached(step, cached)
            self._remember_output(step, outputs)
            return
        metrics.cache_lookups.labels(worker=step.worker, result="miss").inc()

        step.status = StepStatus.RUNNING
        step.attempts += 1
        step.started_at = timezone.now()
        step.save(update_fields=["status", "attempts", "started_at", "cache_key", "updated_at"])

        started = time.perf_counter()
        builder = worker.builder(ctx)
        try:
            result = worker.run(ctx, builder) or WorkerResult()
        except TransientError as exc:
            if step.can_retry:
                logger.warning(
                    "step.retrying", step=step.label, attempt=step.attempts, error=str(exc)
                )
                time.sleep(min(2**step.attempts, 8))
                return self._execute_step(step, outputs)
            raise

        duration_ms = int((time.perf_counter() - started) * 1000)
        if not reuse:
            result = replace(result, cacheable=False)
        self._commit_step(step, builder.drafts, result, duration_ms)
        self._remember_output(step, outputs)

    def _context_for(self, step: EvaluationStep, outputs: dict[str, dict]) -> WorkerContext:
        from gradellm.workers.base import worker_registry

        worker = worker_registry.get(step.worker)
        upstream = {}
        for name in worker.depends_on:
            group = outputs.get(name, {})
            if step.asset_id and worker_registry.get(name).scope == "asset":
                group = group.get(str(step.asset_id), {})
            upstream[name] = group
        if worker.scope == "stage":
            upstream[step.worker] = outputs.get(step.worker, {})
        remaining = None
        if self._budget_usd is not None:
            remaining = max(0.0, float(self._budget_usd) - float(self._spent_usd))

        return WorkerContext(
            run_id=str(self.run.id),
            tenant_slug=self.tenant.slug,
            assets=list(self._asset_views.values()),
            criteria=list(self._criterion_views.values()),
            asset=self._asset_views.get(str(step.asset_id)) if step.asset_id else None,
            criterion=(
                self._criterion_views.get(step.criterion.key) if step.criterion else None
            ),
            config=dict(step.config or {}),
            sandbox=self.options.get("sandbox", {}),
            upstream=upstream,
            instructions=self.submission.assignment.instructions or "",
            judge_mode=self.options.get("judge_mode") or self.rubric.judge_mode,
            timeout_s=int(
                step.config.get("timeout_s")
                or self.options.get("step_timeout_s")
                or DEFAULT_STEP_TIMEOUT_S
            ),
            budget_usd=remaining,
            seed=int(self.options.get("seed", 0)),
            cache_salt=str(self.options.get("cache_salt") or ""),
        )

    @transaction.atomic
    def _commit_step(
        self,
        step: EvaluationStep,
        drafts: list[EvidenceDraft],
        result: WorkerResult,
        duration_ms: int,
    ) -> None:
        self._write_evidence(step, drafts)

        metrics.step_duration.labels(worker=step.worker).observe(duration_ms / 1000)
        step.status = StepStatus.FAILED if result.error else StepStatus.SUCCEEDED
        step.error = result.error
        metrics.step_outcomes.labels(worker=step.worker, outcome=step.status).inc()
        step.finished_at = timezone.now()
        step.duration_ms = duration_ms
        step.output = result.output
        step.cost_usd = Decimal(str(result.cost_usd))
        step.tokens_used = result.tokens_used
        step.save(
            update_fields=[
                "status",
                "finished_at",
                "duration_ms",
                "error",
                "output",
                "cost_usd",
                "tokens_used",
                "updated_at",
            ]
        )

        self._spent_usd += step.cost_usd
        if result.cacheable and not result.error:
            self._cache_store(step, drafts)

    def _write_evidence(
        self, step: EvaluationStep, drafts: list[EvidenceDraft]
    ) -> list[Evidence]:
        from gradellm.workers.base import worker_registry

        worker = worker_registry.get(step.worker)
        rows = [
            Evidence(
                tenant=self.tenant,
                run=self.run,
                step=step,
                asset=self._asset_by_path.get(draft.asset_path or ""),
                criterion=self._criterion_by_key.get(draft.criterion_key or ""),
                kind=draft.kind,
                modality=draft.modality,
                severity=draft.severity,
                key=draft.key,
                summary=draft.summary,
                value=draft.value if isinstance(draft.value, dict) else {"value": draft.value},
                normalized_value=draft.normalized_value,
                confidence=draft.confidence,
                weight=draft.weight,
                producer=worker.name,
                producer_version=worker.version,
                judge=draft.judge,
                locator=draft.locator,
                artifacts=draft.artifacts,
                input_hash=step.cache_key,
                duration_ms=draft.duration_ms,
                cost_usd=draft.cost_usd,
                tokens_used=draft.tokens_used,
                cache_hit=draft.cache_hit,
            )
            for draft in drafts
        ]
        created = Evidence.objects.bulk_create(rows)

        counts: dict[str, int] = {}
        for row in created:
            counts[row.modality] = counts.get(row.modality, 0) + 1
        for modality, count in counts.items():
            metrics.evidence_written.labels(modality=modality).inc(count)

        return created

    @transaction.atomic
    def _skip(self, step: EvaluationStep, reason: str) -> None:
        from gradellm.workers.agent_inputs import AGENT_FLAGS, agent_review_enabled
        from gradellm.workers.base import worker_registry

        if step.worker in AGENT_FLAGS:
            ctx = self._context_for(step, {})
            if agent_review_enabled(step.worker, ctx):
                builder = worker_registry.get(step.worker).builder(ctx)
                builder.error(
                    "agent.skipped", f"The requested agent review was skipped: {reason}"
                )
                self._write_evidence(step, builder.drafts)
        step.status = StepStatus.SKIPPED
        step.error = reason
        step.finished_at = timezone.now()
        step.save(update_fields=["status", "error", "finished_at", "updated_at"])
        logger.info("step.skipped", step=step.label, reason=reason)

    @transaction.atomic
    def _fail_step(self, step: EvaluationStep, exc: Exception) -> None:
        outcome = "unavailable" if isinstance(exc, TransientError) else "failed"
        metrics.step_outcomes.labels(worker=step.worker, outcome=outcome).inc()

        step.status = StepStatus.FAILED
        step.error = f"{type(exc).__name__}: {exc}"
        step.finished_at = timezone.now()
        step.save(update_fields=["status", "error", "finished_at", "updated_at"])

        Evidence.objects.create(
            tenant=self.tenant,
            run=self.run,
            step=step,
            asset_id=step.asset_id,
            criterion=step.criterion,
            kind="error",
            modality=Modality.DERIVED,
            severity="high",
            key=f"worker.{step.worker}.failed",
            summary=f"Worker {step.worker} failed: {exc}",
            value={"error": str(exc), "type": type(exc).__name__},
            weight=0.0,
            producer=step.worker,
            producer_version=step.worker_version,
            input_hash=step.cache_key,
        )
        logger.warning("step.failed", step=step.label, error=str(exc))

    def _cache_lookup(self, cache_key: str) -> StepCacheEntry | None:
        if not cache_key:
            return None
        entry = StepCacheEntry.objects.filter(tenant=self.tenant, cache_key=cache_key).first()
        if entry is None:
            return None
        if entry.expires_at and entry.expires_at < timezone.now():
            entry.delete()
            return None
        return entry

    def _cache_store(self, step: EvaluationStep, drafts: list[EvidenceDraft]) -> None:
        if not step.cache_key or self.options.get("no_cache"):
            return
        entry = StepCacheEntry(
            tenant=self.tenant,
            cache_key=step.cache_key,
            worker=step.worker,
            worker_version=step.worker_version,
            payload={"drafts": [_draft_to_json(d) for d in drafts], "output": step.output},
        )
        StepCacheEntry.objects.bulk_create(
            [entry],
            update_conflicts=True,
            unique_fields=["tenant", "cache_key"],
            update_fields=["worker", "worker_version", "payload", "updated_at"],
        )

    @transaction.atomic
    def _replay_cached(self, step: EvaluationStep, entry: StepCacheEntry) -> None:
        drafts = [_draft_from_cache(d) for d in entry.payload.get("drafts", [])]
        self._write_evidence(step, drafts)

        step.status = StepStatus.CACHED
        step.cache_hit = True
        step.output = entry.payload.get("output", {})
        step.started_at = step.started_at or timezone.now()
        step.finished_at = timezone.now()
        step.save(
            update_fields=[
                "status",
                "cache_hit",
                "output",
                "started_at",
                "finished_at",
                "cache_key",
                "updated_at",
            ]
        )
        StepCacheEntry.objects.filter(pk=entry.pk).update(hits=F("hits") + 1)
        logger.info("step.cache_hit", step=step.label)

    @transaction.atomic
    def _finalise(self, *, queue_followup: bool) -> None:
        from gradellm.feedback.generator import generate_feedback
        from gradellm.integrity.services import raise_flags
        from gradellm.scoring.aggregator import aggregate_run

        cancel_requested = (
            EvaluationRun.objects.select_for_update()
            .values_list("cancel_requested_at", flat=True)
            .get(pk=self.run.pk)
        )
        if cancel_requested:
            raise RunCancelled(f"run {self.run.id} was cancelled")
        self.run.status = RunStatus.AGGREGATING
        self.run.save(update_fields=["status", "updated_at"])

        result = aggregate_run(self.run)
        raise_flags(self.run)
        generate_feedback(self.run, result)

        totals = self.run.steps.aggregate(cost=Sum("cost_usd"), tokens=Sum("tokens_used"))
        self.run.total_cost_usd = totals["cost"] or Decimal("0")
        self.run.total_tokens = totals["tokens"] or 0
        self.run.status = (
            RunStatus.NEEDS_REVIEW if result.needs_human_review else RunStatus.COMPLETED
        )
        self.run.finished_at = timezone.now()
        self.run.pending_followup = self.run.status if queue_followup else None
        self.run.save(
            update_fields=[
                "status",
                "pending_followup",
                "finished_at",
                "total_cost_usd",
                "total_tokens",
                "updated_at",
            ]
        )
        logger.info(
            "run.completed",
            run_id=str(self.run.id),
            status=self.run.status,
            score=result.total_score,
            confidence=result.confidence,
        )
        self._notify_finished()

    def _notify_finished(self) -> None:
        from gradellm.notifications import emitters

        emitters.run_finished(self.run)


def _draft_to_json(draft: EvidenceDraft) -> dict:
    payload = asdict(draft)
    payload["cost_usd"] = str(draft.cost_usd)
    return payload


def _draft_from_cache(payload: dict) -> EvidenceDraft:
    data = dict(payload)
    data.update(cache_hit=True, duration_ms=0, cost_usd=Decimal("0"), tokens_used=0)
    return EvidenceDraft(**data)


def run_evaluation(run: EvaluationRun, *, queue_followup: bool = False) -> EvaluationRun:
    with run_lock(run.pk):
        run.refresh_from_db()
        if run.is_terminal:
            return run
        return Orchestrator(run).execute(queue_followup=queue_followup)


def plan_cache_key(run: EvaluationRun) -> str:
    return stable_hash(
        {
            "rubric": run.rubric.fingerprint,
            "assets": sorted(run.submission.assets.values_list("content_hash", flat=True)),
            "options": run.options,
        }
    )
