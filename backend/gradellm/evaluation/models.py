from __future__ import annotations

from django.conf import settings
from django.db import models
from django.db.models.functions import Coalesce

from gradellm.core.enums import RunStatus, StepStatus
from gradellm.core.models import TenantBaseModel

STABLE_ORDER = ("-created_at", "-id")


class EvaluationRunQuerySet(models.QuerySet):
    def with_progress(self):
        steps = EvaluationStep.objects.filter(run_id=models.OuterRef("pk")).order_by()

        def count_rows(rows):
            totals = rows.values("run_id").annotate(n=models.Count("*")).values("n")
            return Coalesce(models.Subquery(totals), 0)

        return self.annotate(
            steps_total=count_rows(steps),
            steps_done=count_rows(steps.filter(status__in=StepStatus.terminal())),
        ).order_by(*STABLE_ORDER)


class EvaluationRun(TenantBaseModel):
    submission = models.ForeignKey(
        "submissions.Submission", on_delete=models.CASCADE, related_name="runs"
    )
    rubric = models.ForeignKey("rubrics.Rubric", on_delete=models.PROTECT, related_name="runs")
    status = models.CharField(
        max_length=32, choices=RunStatus.choices, default=RunStatus.PENDING, db_index=True
    )

    manifest = models.JSONField(default=dict, blank=True)
    options = models.JSONField(default=dict, blank=True)

    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    total_cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    total_tokens = models.PositiveIntegerField(default=0)

    error = models.TextField(blank=True)

    celery_task_id = models.CharField(max_length=128, blank=True)
    pending_queue = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001
    pending_followup = models.CharField(max_length=32, null=True, blank=True)  # noqa: DJ001
    cancel_requested_at = models.DateTimeField(null=True, blank=True)

    replay_of = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="replays"
    )
    triggered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_runs",
    )

    class Meta:
        ordering = STABLE_ORDER
        indexes = [
            models.Index(
                fields=("created_at",),
                condition=models.Q(pending_queue__isnull=False),
                name="run_pending_queue_idx",
            ),
            models.Index(
                fields=("created_at",),
                condition=models.Q(pending_followup__isnull=False),
                name="run_pending_followup_idx",
            ),
            models.Index(fields=("tenant", "status", "-created_at")),
            models.Index(fields=("submission", "-created_at")),
            models.Index(fields=("tenant", "-created_at", "-id"), name="run_tenant_recent_idx"),
        ]

    def __str__(self) -> str:
        return f"run {self.id} [{self.status}]"

    @property
    def awaiting_dispatch(self) -> bool:
        return self.pending_queue is not None and self.status == RunStatus.PENDING

    @property
    def is_terminal(self) -> bool:
        return self.status in RunStatus.terminal()

    @property
    def duration_ms(self) -> int | None:
        if not (self.started_at and self.finished_at):
            return None
        return int((self.finished_at - self.started_at).total_seconds() * 1000)

    objects = EvaluationRunQuerySet.as_manager()

    def progress(self) -> dict:
        annotated_total = getattr(self, "steps_total", None)
        if annotated_total is not None:
            done = getattr(self, "steps_done", 0) or 0
            return {
                "total": annotated_total,
                "done": done,
                "ratio": (done / annotated_total) if annotated_total else 0.0,
            }

        counts = dict(self.steps.values_list("status").annotate(n=models.Count("status")))
        total = sum(counts.values())
        done = sum(counts.get(s, 0) for s in StepStatus.terminal())
        return {
            "total": total,
            "done": done,
            "ratio": (done / total) if total else 0.0,
            "by_status": counts,
        }


class EvaluationStep(TenantBaseModel):
    run = models.ForeignKey(EvaluationRun, on_delete=models.CASCADE, related_name="steps")
    worker = models.CharField(max_length=128, db_index=True)
    worker_version = models.CharField(max_length=32, default="0.0.0")
    label = models.CharField(max_length=255, blank=True)

    asset = models.ForeignKey(
        "submissions.Asset",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="steps",
    )
    criterion = models.ForeignKey(
        "rubrics.Criterion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="steps",
    )

    status = models.CharField(
        max_length=16, choices=StepStatus.choices, default=StepStatus.PENDING, db_index=True
    )
    depends_on = models.ManyToManyField(
        "self", symmetrical=False, blank=True, related_name="dependents"
    )

    config = models.JSONField(default=dict, blank=True)
    cache_key = models.CharField(max_length=64, blank=True, db_index=True)
    cache_hit = models.BooleanField(default=False)

    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=2)

    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    tokens_used = models.PositiveIntegerField(default=0)

    error = models.TextField(blank=True)
    output = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=("run", "status")),
            models.Index(fields=("cache_key",)),
        ]

    def __str__(self) -> str:
        return self.label or f"{self.worker} [{self.status}]"

    @property
    def can_retry(self) -> bool:
        return self.attempts < self.max_attempts


class StepCacheEntry(TenantBaseModel):
    cache_key = models.CharField(max_length=64, db_index=True)
    worker = models.CharField(max_length=128)
    worker_version = models.CharField(max_length=32)
    payload = models.JSONField(default=dict, blank=True)
    hits = models.PositiveIntegerField(default=0)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "cache_key"), name="uniq_step_cache_tenant_key"
            )
        ]

    def __str__(self) -> str:
        return f"cache {self.worker} {self.cache_key[:12]}"
