from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db import models
from django.utils import timezone

from gradellm.core.models import TenantBaseModel

DEFAULT_TTL_HOURS = 72


class ExportJob(TenantBaseModel):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        RUNNING = "running", "Running"
        READY = "ready", "Ready"
        FAILED = "failed", "Failed"
        EXPIRED = "expired", "Expired"

        @classmethod
        def terminal(cls) -> set[str]:
            return {cls.READY, cls.FAILED, cls.EXPIRED}

    assignment = models.ForeignKey(
        "submissions.Assignment",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="export_jobs",
    )
    run_ids = models.JSONField(default=list, blank=True)

    formats = models.JSONField(default=list, blank=True)
    redact = models.BooleanField(default=False)

    status = models.CharField(
        max_length=16, choices=Status.choices, default=Status.PENDING, db_index=True
    )
    error = models.TextField(blank=True)

    storage_key = models.CharField(max_length=1024, blank=True)
    size_bytes = models.BigIntegerField(default=0)
    item_count = models.PositiveIntegerField(default=0)
    contents = models.JSONField(default=list, blank=True)

    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True, db_index=True)

    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="export_jobs",
    )

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=("tenant", "status", "-created_at")),
            models.Index(fields=("tenant", "-created_at", "-id"), name="export_recent_idx"),
        ]

    def __str__(self) -> str:
        return f"export {self.id} [{self.status}]"

    @property
    def is_terminal(self) -> bool:
        return self.status in self.Status.terminal()

    @property
    def is_expired(self) -> bool:
        return bool(self.expires_at and timezone.now() >= self.expires_at)

    @property
    def is_downloadable(self) -> bool:
        return (
            self.status == self.Status.READY and bool(self.storage_key) and not self.is_expired
        )

    @property
    def filename(self) -> str:
        stem = self.assignment.slug if self.assignment else "cohort"
        return f"gradellm-{stem}-{str(self.id)[:8]}.zip"

    def duration_ms(self) -> int | None:
        if not (self.started_at and self.finished_at):
            return None
        return int((self.finished_at - self.started_at).total_seconds() * 1000)

    def store_archive(self, data: bytes, *, ttl_hours: int = DEFAULT_TTL_HOURS) -> str:
        key = f"exports/{self.tenant.slug}/{self.id}/{self.filename}"
        if default_storage.exists(key):
            default_storage.delete(key)
        self.storage_key = default_storage.save(key, ContentFile(data))
        self.size_bytes = len(data)
        self.status = self.Status.READY
        self.finished_at = timezone.now()
        self.expires_at = self.finished_at + timedelta(hours=ttl_hours)
        self.save(
            update_fields=[
                "storage_key",
                "size_bytes",
                "item_count",
                "contents",
                "status",
                "finished_at",
                "expires_at",
                "updated_at",
            ]
        )
        return self.storage_key

    def open_archive(self):
        return default_storage.open(self.storage_key, "rb")

    def delete_archive(self) -> bool:
        if not self.storage_key:
            return False
        if default_storage.exists(self.storage_key):
            default_storage.delete(self.storage_key)
        self.storage_key = ""
        self.size_bytes = 0
        self.status = self.Status.EXPIRED
        self.save(update_fields=["storage_key", "size_bytes", "status", "updated_at"])
        return True


EXPORT_JOB_STATUS_CHOICES = ExportJob.Status.choices
