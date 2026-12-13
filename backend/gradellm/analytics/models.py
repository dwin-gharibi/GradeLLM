from __future__ import annotations

from django.db import models

from gradellm.core.models import TenantBaseModel


class CriterionRollup(TenantBaseModel):
    assignment = models.ForeignKey(
        "submissions.Assignment", on_delete=models.CASCADE, related_name="rollups"
    )
    criterion_key = models.CharField(max_length=128, db_index=True)
    sample_size = models.PositiveIntegerField(default=0)

    mean_ratio = models.FloatField(default=0.0)
    median_ratio = models.FloatField(default=0.0)
    stddev_ratio = models.FloatField(default=0.0)
    mean_confidence = models.FloatField(default=0.0)
    mean_disagreement = models.FloatField(default=0.0)
    review_rate = models.FloatField(default=0.0)

    common_violations = models.JSONField(default=list, blank=True)
    computed_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("assignment", "criterion_key")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "assignment", "criterion_key"),
                name="uniq_rollup_assignment_criterion",
            )
        ]

    def __str__(self) -> str:
        return f"{self.assignment.slug}/{self.criterion_key}"


class LearnerProgress(TenantBaseModel):
    learner = models.ForeignKey(
        "submissions.Learner", on_delete=models.CASCADE, related_name="progress"
    )
    criterion_key = models.CharField(max_length=128, db_index=True)
    samples = models.PositiveIntegerField(default=0)
    first_ratio = models.FloatField(default=0.0)
    latest_ratio = models.FloatField(default=0.0)
    best_ratio = models.FloatField(default=0.0)
    trend = models.FloatField(default=0.0)
    history = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ("learner", "criterion_key")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "learner", "criterion_key"),
                name="uniq_progress_learner_criterion",
            )
        ]

    def __str__(self) -> str:
        return f"{self.learner} / {self.criterion_key}: {self.trend:+.3f}"
