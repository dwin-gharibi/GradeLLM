from __future__ import annotations

from django.conf import settings
from django.db import models

from gradellm.core.models import TenantBaseModel


class CriterionScore(TenantBaseModel):
    run = models.ForeignKey(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="criterion_scores"
    )
    criterion = models.ForeignKey(
        "rubrics.Criterion", on_delete=models.CASCADE, related_name="scores"
    )

    ratio = models.FloatField(default=0.0)
    points = models.FloatField(default=0.0)
    max_points = models.FloatField(default=0.0)

    confidence = models.FloatField(default=0.0)
    interval = models.FloatField(default=0.0)
    disagreement = models.FloatField(default=0.0)

    penalty_applied = models.FloatField(default=0.0)
    bonus_applied = models.FloatField(default=0.0)

    breakdown = models.JSONField(default=dict, blank=True)
    evidence_ids = models.JSONField(default=list, blank=True)

    needs_review = models.BooleanField(default=False)
    review_reason = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ("criterion__order",)
        constraints = [
            models.UniqueConstraint(
                fields=("run", "criterion"), name="uniq_criterion_score_run"
            )
        ]

    def __str__(self) -> str:
        return f"{self.criterion.key}: {self.points:.1f}/{self.max_points:.1f}"

    @property
    def excluded_from_grade(self) -> bool:
        return self.criterion.is_optional and self.breakdown.get("modalities") == []


class Grade(TenantBaseModel):
    run = models.OneToOneField(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="grade"
    )
    total_points = models.FloatField(default=0.0)
    max_points = models.FloatField(default=0.0)
    percentage = models.FloatField(default=0.0)
    letter = models.CharField(max_length=8, blank=True)
    passed = models.BooleanField(default=False)

    confidence = models.FloatField(default=0.0)
    interval_low = models.FloatField(default=0.0)
    interval_high = models.FloatField(default=0.0)

    needs_human_review = models.BooleanField(default=False, db_index=True)
    review_reasons = models.JSONField(default=list, blank=True)

    adjustments = models.JSONField(default=list, blank=True)

    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.total_points:.1f}/{self.max_points:.1f} ({self.letter})"

    @property
    def is_released(self) -> bool:
        return self.released_at is not None

    @property
    def manual_review_reasons(self) -> list[str]:
        return [
            note
            for note in self.review_reasons
            if note.startswith(
                ("held by ", "Score edited after release", "re-judged after release")
            )
        ]


class ScoreOverride(TenantBaseModel):
    run = models.ForeignKey(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="overrides"
    )
    criterion = models.ForeignKey(
        "rubrics.Criterion",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="overrides",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="score_overrides",
    )
    original_points = models.FloatField()
    new_points = models.FloatField()
    reason = models.TextField(blank=True)
    use_for_calibration = models.BooleanField(default=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.original_points} -> {self.new_points} by {self.reviewer}"

    @property
    def delta(self) -> float:
        return self.new_points - self.original_points


class JudgeReliability(TenantBaseModel):
    judge = models.CharField(max_length=128, db_index=True)
    model_id = models.CharField(max_length=128, blank=True)
    criterion_key = models.CharField(max_length=128, blank=True, db_index=True)

    samples = models.PositiveIntegerField(default=0)
    bias = models.FloatField(default=0.0)
    mean_absolute_error = models.FloatField(default=0.0)
    reliability = models.FloatField(default=0.7)

    class Meta:
        verbose_name_plural = "judge reliabilities"
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "judge", "model_id", "criterion_key"),
                name="uniq_judge_reliability",
            )
        ]

    def __str__(self) -> str:
        return f"{self.judge}/{self.criterion_key or '*'}: {self.reliability:.2f}"
