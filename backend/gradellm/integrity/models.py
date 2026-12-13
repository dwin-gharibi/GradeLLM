from __future__ import annotations

from django.conf import settings
from django.db import models

from gradellm.core.models import TenantBaseModel


class FlagCategory(models.TextChoices):
    AI_AUTHORSHIP = "ai_authorship", "Likely model-written"
    PLAGIARISM = "plagiarism", "Matches another submission"
    MANIPULATION = "manipulation", "Text aimed at the grader"
    SANDBOX = "sandbox", "Suspicious runtime behaviour"
    OTHER = "other", "Other"


class FlagState(models.TextChoices):
    OPEN = "open", "Awaiting review"
    UPHELD = "upheld", "Upheld"
    CLEARED = "cleared", "Cleared"
    DISMISSED = "dismissed", "Dismissed as noise"


class ReviewFlag(TenantBaseModel):
    run = models.ForeignKey(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="review_flags"
    )
    submission = models.ForeignKey(
        "submissions.Submission", on_delete=models.CASCADE, related_name="review_flags"
    )

    category = models.CharField(max_length=32, choices=FlagCategory.choices, db_index=True)
    key = models.CharField(max_length=128, db_index=True)
    state = models.CharField(
        max_length=16, choices=FlagState.choices, default=FlagState.OPEN, db_index=True
    )

    score = models.FloatField(default=0.0)
    severity = models.CharField(max_length=16, default="medium")
    summary = models.TextField(blank=True)
    signals = models.JSONField(default=list, blank=True)
    locator = models.JSONField(default=dict, blank=True)

    blocks_release = models.BooleanField(default=True)

    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="review_flags",
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.TextField(blank=True)

    class Meta:
        ordering = ("-score", "-created_at")
        indexes = [
            models.Index(fields=("tenant", "state", "-created_at")),
            models.Index(fields=("tenant", "category", "state")),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("run", "key", "locator"), name="uniq_review_flag_per_run_key"
            )
        ]

    def __str__(self) -> str:
        return f"{self.category}:{self.key} ({self.state})"

    @property
    def is_open(self) -> bool:
        return self.state == FlagState.OPEN
