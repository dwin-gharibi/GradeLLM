from __future__ import annotations

import secrets

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from gradellm.core.models import TenantBaseModel


def new_token() -> str:
    return secrets.token_urlsafe(24)


class Visibility(models.TextChoices):
    PRIVATE = "private", "Only people signed in to this workspace"
    LINK = "link", "Anyone with the link"
    PARTICIPANTS = "participants", "Only entrants, each through their own link"


class Naming(models.TextChoices):
    DISPLAY_NAME = "display_name", "Show entrants by name"
    HANDLE = "handle", "Show a handle each entrant chose"
    ANONYMOUS = "anonymous", "Show a position only"


class Ranking(models.TextChoices):
    POINTS = "points", "Total points"
    PERCENTAGE = "percentage", "Percentage"
    BEST_OF = "best_of", "Best attempt"
    LATEST = "latest", "Latest attempt"


class Scoreboard(TenantBaseModel):
    slug = models.SlugField(max_length=64)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)

    assignments = models.ManyToManyField(
        "submissions.Assignment", related_name="scoreboards", blank=True
    )

    visibility = models.CharField(
        max_length=16, choices=Visibility.choices, default=Visibility.PRIVATE
    )
    naming = models.CharField(
        max_length=16, choices=Naming.choices, default=Naming.DISPLAY_NAME
    )
    ranking = models.CharField(max_length=16, choices=Ranking.choices, default=Ranking.BEST_OF)

    share_token = models.CharField(max_length=64, unique=True, default=new_token)

    released_only = models.BooleanField(default=True)
    include_held = models.BooleanField(default=False)
    hide_flagged = models.BooleanField(default=True)

    frozen_at = models.DateTimeField(null=True, blank=True)
    opens_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True)

    limit = models.PositiveSmallIntegerField(default=100)
    refresh_seconds = models.PositiveSmallIntegerField(default=15)

    is_active = models.BooleanField(default=True, db_index=True)

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="scoreboards",
    )

    class Meta:
        ordering = ("title",)
        constraints = [
            models.UniqueConstraint(fields=("tenant", "slug"), name="uniq_scoreboard_slug")
        ]

    def __str__(self) -> str:
        return self.title

    @property
    def is_open(self) -> bool:
        now = timezone.now()
        if not self.is_active:
            return False
        if self.opens_at and now < self.opens_at:
            return False
        if self.closes_at and now > self.closes_at:
            return False
        return True

    @property
    def is_frozen(self) -> bool:
        return self.frozen_at is not None and timezone.now() >= self.frozen_at

    @property
    def cutoff(self):
        return self.frozen_at if self.is_frozen else None

    def rotate_token(self) -> str:
        self.share_token = new_token()
        self.save(update_fields=["share_token", "updated_at"])
        return self.share_token


class ParticipantLink(TenantBaseModel):
    learner = models.ForeignKey(
        "submissions.Learner", on_delete=models.CASCADE, related_name="participant_links"
    )
    scoreboard = models.ForeignKey(
        Scoreboard,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="participant_links",
    )

    token = models.CharField(max_length=64, unique=True, default=new_token)
    handle = models.CharField(max_length=64, blank=True)

    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    last_seen_at = models.DateTimeField(null=True, blank=True)
    views = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=("tenant", "learner"))]

    def __str__(self) -> str:
        return f"{self.handle or self.learner.display_name}"

    @property
    def is_usable(self) -> bool:
        if self.revoked_at is not None:
            return False
        if self.expires_at and timezone.now() > self.expires_at:
            return False
        return True

    def record_view(self) -> None:
        type(self).objects.filter(pk=self.pk).update(
            views=models.F("views") + 1, last_seen_at=timezone.now()
        )


class RegradeStatus(models.TextChoices):
    PENDING = "pending", "Pending"
    APPROVED = "approved", "Approved"
    REJECTED = "rejected", "Rejected"


class RegradeRequest(TenantBaseModel):
    learner = models.ForeignKey(
        "submissions.Learner", on_delete=models.CASCADE, related_name="regrade_requests"
    )
    run = models.ForeignKey(
        "evaluation.EvaluationRun", on_delete=models.CASCADE, related_name="regrade_requests"
    )
    criterion_key = models.CharField(max_length=128, blank=True)
    reason = models.TextField(max_length=2000)
    status = models.CharField(
        max_length=16, choices=RegradeStatus.choices, default=RegradeStatus.PENDING
    )
    resolution_note = models.TextField(max_length=2000, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="resolved_regrades",
    )

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [models.Index(fields=("tenant", "status", "-created_at"))]
        constraints = [
            models.UniqueConstraint(
                fields=("run", "criterion_key"),
                condition=Q(status="pending"),
                name="uniq_pending_regrade_per_criterion",
            )
        ]

    def __str__(self) -> str:
        return f"{self.learner} -> {self.run_id} ({self.status})"
