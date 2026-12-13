from __future__ import annotations

from django.db import models

from gradellm.core.models import TenantBaseModel


class FeedbackItem(TenantBaseModel):
    class Sentiment(models.TextChoices):
        STRENGTH = "strength", "Strength"
        WEAKNESS = "weakness", "Weakness"
        SUGGESTION = "suggestion", "Suggestion"
        RESOURCE = "resource", "Learning resource"
        NOTE = "note", "Note"

    run = models.ForeignKey(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="feedback"
    )
    criterion = models.ForeignKey(
        "rubrics.Criterion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="feedback",
    )
    sentiment = models.CharField(max_length=16, choices=Sentiment.choices)
    body = models.TextField()
    citations = models.JSONField(default=list, blank=True)
    importance = models.FloatField(default=0.5)
    points_impact = models.FloatField(default=0.0)
    language = models.CharField(max_length=16, default="en")
    is_edited = models.BooleanField(default=False)

    class Meta:
        ordering = ("-importance", "criterion__order")
        indexes = [models.Index(fields=("run", "sentiment"))]

    def __str__(self) -> str:
        return f"[{self.sentiment}] {self.body[:60]}"


class FeedbackReport(TenantBaseModel):
    run = models.OneToOneField(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="report"
    )
    summary = models.TextField(blank=True)
    body = models.JSONField(default=dict, blank=True)
    language = models.CharField(max_length=16, default="en")
    is_rtl = models.BooleanField(default=False)
    released_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"report for run {self.run_id}"
