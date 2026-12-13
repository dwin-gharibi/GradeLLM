from __future__ import annotations

from django.conf import settings
from django.db import models

from gradellm.core.hashing import stable_hash
from gradellm.core.models import BaseModel, TenantBaseModel


class ConfigurationVersion(TenantBaseModel):
    version = models.PositiveIntegerField()
    payload = models.JSONField(default=dict, blank=True)

    reason = models.TextField(blank=True)
    diff = models.JSONField(default=list, blank=True)
    notes = models.JSONField(default=list, blank=True)

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="configuration_versions",
    )
    actor_label = models.CharField(max_length=255, blank=True)

    is_active = models.BooleanField(default=True, db_index=True)
    restored_from = models.PositiveIntegerField(null=True, blank=True)
    checksum = models.CharField(max_length=64, blank=True, db_index=True)

    class Meta:
        app_label = "configuration"
        ordering = ("-version",)
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "version"), name="uniq_config_version_per_tenant"
            )
        ]
        indexes = [models.Index(fields=("tenant", "is_active"))]

    def __str__(self) -> str:
        return f"{self.tenant.slug} config v{self.version}"

    def save(self, *args, **kwargs):
        self.checksum = stable_hash(self.payload)
        return super().save(*args, **kwargs)


class AssignmentConfigOverride(TenantBaseModel):
    assignment = models.OneToOneField(
        "submissions.Assignment",
        on_delete=models.CASCADE,
        related_name="configuration_override",
    )
    payload = models.JSONField(default=dict, blank=True)
    reason = models.TextField(blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="configuration_overrides",
    )

    class Meta:
        app_label = "configuration"
        ordering = ("-updated_at",)

    def __str__(self) -> str:
        return f"override for {self.assignment.slug}"


class FeatureFlag(BaseModel):
    key = models.CharField(max_length=128, unique=True)
    description = models.TextField(blank=True)
    default_enabled = models.BooleanField(default=False)
    rollout_percentage = models.PositiveSmallIntegerField(default=0)
    is_killed = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        app_label = "configuration"
        ordering = ("key",)

    def __str__(self) -> str:
        return self.key


class FeatureFlagOverride(BaseModel):
    flag = models.ForeignKey(FeatureFlag, on_delete=models.CASCADE, related_name="overrides")
    tenant = models.ForeignKey(
        "tenancy.Tenant", on_delete=models.CASCADE, related_name="feature_flag_overrides"
    )
    enabled = models.BooleanField(default=True)
    reason = models.TextField(blank=True)
    actor_label = models.CharField(max_length=255, blank=True)

    class Meta:
        app_label = "configuration"
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("flag", "tenant"), name="uniq_flag_override_per_tenant"
            )
        ]

    def __str__(self) -> str:
        state = "on" if self.enabled else "off"
        return f"{self.flag.key}={state} for {self.tenant.slug}"
