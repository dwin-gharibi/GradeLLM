from __future__ import annotations

from django.db import models
from django.utils import timezone

from gradellm.core.models import TenantBaseModel
from gradellm.spend.windows import BudgetWindow


class CallOutcome(models.TextChoices):
    OK = "ok", "Completed"
    ERROR = "error", "Provider or parsing error"
    UNAVAILABLE = "unavailable", "Provider unavailable or rate limited"
    REFUSED = "refused", "Refused by a limit before the call"


class CounterScope(models.TextChoices):
    KEY = "key", "Virtual key"
    TENANT = "tenant", "Tenant"
    MODEL_GROUP = "model_group", "Model group"


class VirtualKey(TenantBaseModel):
    api_key = models.OneToOneField(
        "tenancy.ApiKey", on_delete=models.CASCADE, related_name="virtual_key"
    )

    max_budget_usd = models.DecimalField(max_digits=12, decimal_places=4, null=True, blank=True)
    budget_window = models.CharField(
        max_length=8, choices=BudgetWindow.choices, default=BudgetWindow.DAY
    )

    allowed_model_groups = models.JSONField(default=list, blank=True)

    rpm_limit = models.PositiveIntegerField(null=True, blank=True)
    tpm_limit = models.PositiveIntegerField(null=True, blank=True)

    owner = models.CharField(max_length=255, blank=True)
    team = models.CharField(max_length=128, blank=True)
    purpose = models.CharField(max_length=255, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    disabled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("tenant", "team"))]

    def __str__(self) -> str:
        return f"virtual key {self.api_key.name} ({self.api_key.prefix}...)"

    @property
    def name(self) -> str:
        return self.api_key.name

    @property
    def expires_at(self):
        return self.api_key.expires_at

    @property
    def is_enabled(self) -> bool:
        return self.disabled_at is None and self.api_key.is_active

    def allows(self, model_group: str) -> bool:
        allowed = self.allowed_model_groups or []
        return not allowed or model_group in allowed


class SpendRecord(models.Model):
    tenant = models.ForeignKey(
        "tenancy.Tenant",
        on_delete=models.CASCADE,
        related_name="spend_records",
        db_index=False,
    )
    virtual_key = models.ForeignKey(
        VirtualKey,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="spend_records",
        db_index=False,
    )
    run = models.ForeignKey(
        "evaluation.EvaluationRun",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="spend_records",
        db_index=False,
    )

    judge = models.CharField(max_length=64, blank=True)
    model_group = models.CharField(max_length=64, blank=True)
    model = models.CharField(max_length=128, blank=True)

    prompt_tokens = models.PositiveIntegerField(default=0)
    completion_tokens = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=12, decimal_places=6, default=0)
    latency_ms = models.PositiveIntegerField(default=0)

    outcome = models.CharField(
        max_length=16, choices=CallOutcome.choices, default=CallOutcome.OK
    )
    refusal_code = models.CharField(max_length=32, blank=True)

    created_at = models.DateTimeField(default=timezone.now, editable=False)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("virtual_key", "-created_at"), name="spend_key_window_idx"),
            models.Index(
                fields=("tenant", "model_group", "-created_at"), name="spend_model_window_idx"
            ),
            models.Index(fields=("tenant", "-created_at", "-id"), name="spend_recent_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.model or self.judge} ${self.cost_usd} [{self.outcome}]"

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class SpendCounter(models.Model):
    tenant = models.ForeignKey(
        "tenancy.Tenant", on_delete=models.CASCADE, related_name="spend_counters"
    )
    scope = models.CharField(max_length=16, choices=CounterScope.choices)
    subject = models.CharField(max_length=64)
    window = models.CharField(max_length=8, choices=BudgetWindow.choices)
    window_start = models.DateTimeField()

    cost_usd = models.DecimalField(max_digits=14, decimal_places=6, default=0)
    calls = models.BigIntegerField(default=0)
    prompt_tokens = models.BigIntegerField(default=0)
    completion_tokens = models.BigIntegerField(default=0)

    updated_at = models.DateTimeField(auto_now=True)
    reconciled_at = models.DateTimeField(null=True, blank=True)
    last_drift_usd = models.DecimalField(max_digits=14, decimal_places=6, default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "scope", "subject", "window", "window_start"),
                name="uniq_spend_counter_subject_window",
            )
        ]
        indexes = [models.Index(fields=("window", "window_start"))]

    def __str__(self) -> str:
        return f"{self.scope}:{self.subject} {self.window}@{self.window_start:%Y-%m-%d} ${self.cost_usd}"


class RunAttribution(models.Model):
    run = models.OneToOneField(
        "evaluation.EvaluationRun",
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="spend_attribution",
    )
    virtual_key = models.ForeignKey(
        VirtualKey, on_delete=models.CASCADE, related_name="attributed_runs"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"run {self.run_id} -> {self.virtual_key_id}"
