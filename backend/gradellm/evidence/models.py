from __future__ import annotations

from django.db import models

from gradellm.core.enums import EvidenceKind, Modality, Severity
from gradellm.core.models import TenantBaseModel


class EvidenceQuerySet(models.QuerySet):
    def for_run(self, run) -> EvidenceQuerySet:
        return self.filter(run=run)

    def for_criterion(self, criterion) -> EvidenceQuerySet:
        return self.filter(criterion=criterion)

    def violations(self) -> EvidenceQuerySet:
        return self.filter(kind=EvidenceKind.VIOLATION)

    def judgments(self) -> EvidenceQuerySet:
        return self.filter(kind=EvidenceKind.JUDGMENT)

    def scoring(self) -> EvidenceQuerySet:
        return self.exclude(
            kind__in=(EvidenceKind.ERROR, EvidenceKind.ARTIFACT, EvidenceKind.ANNOTATION)
        )

    def superseded_excluded(self) -> EvidenceQuerySet:
        return self.filter(superseded_by__isnull=True)

    def with_suite_facts(self, criterion_key: str) -> EvidenceQuerySet:
        return self.filter(
            ~models.Q(producer="tests.defined")
            | models.Q(
                criterion__key=criterion_key,
                key__startswith="tests.defined.pass_ratio.",
                normalized_value__isnull=False,
                weight__gt=0,
                confidence__gt=0,
                superseded_by__isnull=True,
            )
        )


class Evidence(TenantBaseModel):
    run = models.ForeignKey(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="evidence"
    )
    step = models.ForeignKey(
        "evaluation.EvaluationStep",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evidence",
    )
    asset = models.ForeignKey(
        "submissions.Asset",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="evidence",
    )
    criterion = models.ForeignKey(
        "rubrics.Criterion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evidence",
    )

    kind = models.CharField(max_length=32, choices=EvidenceKind.choices, db_index=True)
    modality = models.CharField(max_length=32, choices=Modality.choices, db_index=True)
    severity = models.CharField(max_length=16, choices=Severity.choices, default=Severity.INFO)

    key = models.CharField(max_length=255, db_index=True)
    summary = models.TextField(blank=True)
    value = models.JSONField(default=dict, blank=True)

    normalized_value = models.FloatField(null=True, blank=True)
    confidence = models.FloatField(default=1.0)
    weight = models.FloatField(default=1.0)

    producer = models.CharField(max_length=128, db_index=True)
    producer_version = models.CharField(max_length=32, default="0.0.0")

    judge = models.CharField(max_length=128, blank=True, db_index=True)

    locator = models.JSONField(default=dict, blank=True)

    artifacts = models.JSONField(default=dict, blank=True)

    input_hash = models.CharField(max_length=64, blank=True, db_index=True)

    duration_ms = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    tokens_used = models.PositiveIntegerField(default=0)

    cache_hit = models.BooleanField(default=False)

    superseded_by = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="supersedes",
    )

    objects = EvidenceQuerySet.as_manager()

    class Meta:
        ordering = ("created_at", "key", "id")
        verbose_name_plural = "evidence"
        indexes = [
            models.Index(fields=("run", "kind")),
            models.Index(fields=("run", "criterion")),
            models.Index(fields=("tenant", "key", "-created_at")),
            models.Index(fields=("producer", "producer_version")),
            models.Index(
                fields=("tenant", "judge", "criterion"),
                name="evidence_judge_criterion_idx",
                condition=models.Q(kind="judgment"),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.key}={self.value!r} ({self.kind}/{self.modality})"

    @property
    def hidden_test(self) -> bool:
        if not self.key.startswith("tests.defined.case."):
            return False
        case = self.value or {}
        return bool(case.get("hidden") or ("stdout" not in case and "stderr" not in case))

    @property
    def display_summary(self) -> str:
        if not self.hidden_test:
            return self.summary
        case = self.value or {}
        status = (
            "skipped" if case.get("skipped") else "passed" if case.get("passed") else "failed"
        )
        return f"Hidden test {status}."

    @property
    def severity_weight(self) -> float:
        from gradellm.core.enums import SEVERITY_WEIGHT

        return SEVERITY_WEIGHT.get(self.severity, 0.0)

    @property
    def effective_weight(self) -> float:
        return max(0.0, self.weight) * max(0.0, min(1.0, self.confidence))

    @property
    def reported_usage(self) -> dict:
        if self.step_id and self.step.cache_hit:
            return {"cache_hit": True, "tokens_used": 0, "cost_usd": 0, "duration_ms": 0}
        return {
            "cache_hit": self.cache_hit,
            "tokens_used": self.tokens_used,
            "cost_usd": self.cost_usd,
            "duration_ms": self.duration_ms,
        }

    def as_citation(self) -> dict:
        return {
            "id": str(self.id),
            "key": self.key,
            "summary": self.display_summary,
            "kind": self.kind,
            "modality": self.modality,
            "severity": self.severity,
            "locator": self.locator,
            "producer": f"{self.producer}@{self.producer_version}",
        }


class EvidenceLink(TenantBaseModel):
    class Relation(models.TextChoices):
        CITES = "cites", "Cites"
        DERIVED_FROM = "derived_from", "Derived from"
        CONTRADICTS = "contradicts", "Contradicts"
        CORROBORATES = "corroborates", "Corroborates"
        OVERRIDES = "overrides", "Overrides"

    source = models.ForeignKey(
        Evidence, on_delete=models.CASCADE, related_name="outgoing_links"
    )
    target = models.ForeignKey(
        Evidence, on_delete=models.CASCADE, related_name="incoming_links"
    )
    relation = models.CharField(max_length=32, choices=Relation.choices)
    note = models.TextField(blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("source", "target", "relation"), name="uniq_evidence_link"
            )
        ]

    def __str__(self) -> str:
        return f"{self.source_id} -{self.relation}-> {self.target_id}"
