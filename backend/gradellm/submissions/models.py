from __future__ import annotations

from django.conf import settings
from django.db import models

from gradellm.core.enums import AssetKind, SourceKind
from gradellm.core.models import TenantBaseModel


class Learner(TenantBaseModel):
    display_name = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="learner_profiles",
    )
    external_ids = models.JSONField(default=dict, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("display_name",)
        indexes = [models.Index(fields=("tenant", "email"))]

    def __str__(self) -> str:
        return self.display_name


class Assignment(TenantBaseModel):
    slug = models.SlugField(max_length=128)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    instructions = models.TextField(blank=True)
    default_rubric = models.ForeignKey(
        "rubrics.Rubric",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="assignments",
    )
    due_at = models.DateTimeField(null=True, blank=True)
    late_penalty_per_day = models.FloatField(default=0.0)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "slug"), name="uniq_assignment_tenant_slug"
            )
        ]

    def __str__(self) -> str:
        return self.title


class Submission(TenantBaseModel):
    assignment = models.ForeignKey(
        Assignment, on_delete=models.CASCADE, related_name="submissions"
    )
    learner = models.ForeignKey(
        Learner, on_delete=models.CASCADE, related_name="submissions", null=True, blank=True
    )
    source = models.CharField(
        max_length=32, choices=SourceKind.choices, default=SourceKind.UPLOAD
    )
    external_ref = models.CharField(max_length=255, blank=True, db_index=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    attempt = models.PositiveIntegerField(default=1)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("tenant", "assignment", "-created_at")),
            models.Index(fields=("tenant", "source", "external_ref")),
        ]

    def __str__(self) -> str:
        return f"{self.learner or 'anonymous'} -> {self.assignment}"

    @property
    def is_late(self) -> bool:
        due = self.assignment.due_at
        return bool(due and self.submitted_at and self.submitted_at > due)


class Asset(TenantBaseModel):
    submission = models.ForeignKey(Submission, on_delete=models.CASCADE, related_name="assets")
    path = models.CharField(max_length=1024)
    kind = models.CharField(
        max_length=32, choices=AssetKind.choices, default=AssetKind.UNKNOWN, db_index=True
    )
    mime_type = models.CharField(max_length=128, blank=True)
    language = models.CharField(max_length=64, blank=True, db_index=True)
    size_bytes = models.BigIntegerField(default=0)
    content_hash = models.CharField(max_length=64, blank=True, db_index=True)

    storage_key = models.CharField(max_length=1024, blank=True)
    text_content = models.TextField(blank=True)

    detected = models.JSONField(default=dict, blank=True)
    metadata = models.JSONField(default=dict, blank=True)

    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="children"
    )

    class Meta:
        ordering = ("path",)
        indexes = [
            models.Index(fields=("tenant", "kind")),
            models.Index(fields=("content_hash",)),
        ]

    def __str__(self) -> str:
        return self.path

    @property
    def is_text(self) -> bool:
        return bool(self.text_content)

    def read_text(self) -> str:
        if self.text_content:
            return self.text_content
        if not self.storage_key:
            return ""
        from gradellm.submissions.storage import read_text_asset

        return read_text_asset(self)
