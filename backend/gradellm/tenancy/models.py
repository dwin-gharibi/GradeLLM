from __future__ import annotations

from django.conf import settings
from django.db import models
from django.utils import timezone

from gradellm.core.models import BaseModel


class PlatformAccess(models.Model):
    OPTIONS = ("registration", "password_login", "password_reset", "key_login")
    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    registration = models.BooleanField("public registration", null=True, blank=True)
    password_login = models.BooleanField("password sign-in", null=True, blank=True)
    password_reset = models.BooleanField("password reset", null=True, blank=True)
    key_login = models.BooleanField("API key sign-in in the console", null=True, blank=True)

    class Meta:
        verbose_name = "platform sign-in settings"
        verbose_name_plural = "platform sign-in settings"
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="single_platform_access")
        ]

    def __str__(self) -> str:
        return "Registration and sign-in for all workspaces"

    @classmethod
    def defaults(cls) -> dict[str, bool]:
        return {
            name: getattr(settings, f"GRADELLM_ALLOW_{name.upper()}") for name in cls.OPTIONS
        }

    @classmethod
    def options(cls) -> dict[str, bool]:
        overrides = cls.objects.filter(pk=1).values(*cls.OPTIONS).first() or {}
        effective = cls.defaults()
        effective.update({k: v for k, v in overrides.items() if v is not None})
        if not effective["password_login"]:
            effective["registration"] = False
            effective["password_reset"] = False
        return effective


class Tenant(BaseModel):
    slug = models.SlugField(max_length=64, unique=True)
    name = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)

    data_region = models.CharField(max_length=32, default="global")

    max_concurrent_runs = models.PositiveIntegerField(default=20)
    monthly_token_budget = models.BigIntegerField(null=True, blank=True)
    monthly_cost_budget_usd = models.DecimalField(
        max_digits=12, decimal_places=4, null=True, blank=True
    )

    settings = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("name",)

    def __str__(self) -> str:
        return self.name


class Role(models.TextChoices):
    OWNER = "owner", "Owner"
    ADMIN = "admin", "Admin"
    INSTRUCTOR = "instructor", "Instructor"
    GRADER = "grader", "Grader"
    STUDENT = "student", "Student"
    VIEWER = "viewer", "Viewer"
    SERVICE = "service", "Service account"


ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    Role.OWNER: frozenset({"*"}),
    Role.ADMIN: frozenset(
        {
            "tenant.manage",
            "rubric.write",
            "rubric.read",
            "submission.read",
            "submission.write",
            "run.execute",
            "run.read",
            "run.override",
            "analytics.read",
            "integration.manage",
        }
    ),
    Role.INSTRUCTOR: frozenset(
        {
            "rubric.write",
            "rubric.read",
            "submission.read",
            "submission.write",
            "run.execute",
            "run.read",
            "run.override",
            "analytics.read",
        }
    ),
    Role.GRADER: frozenset({"rubric.read", "submission.read", "run.read", "run.override"}),
    Role.STUDENT: frozenset({"submission.write", "submission.read_own", "run.read_own"}),
    Role.VIEWER: frozenset({"rubric.read", "submission.read", "run.read"}),
    Role.SERVICE: frozenset({"submission.write", "submission.read", "run.execute", "run.read"}),
}


class Membership(BaseModel):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="memberships")
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="memberships"
    )
    role = models.CharField(max_length=32, choices=Role.choices, default=Role.VIEWER)
    extra_permissions = models.JSONField(default=list, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "user"), name="uniq_membership_tenant_user"
            )
        ]

    def __str__(self) -> str:
        return f"{self.user} @ {self.tenant} ({self.role})"

    @property
    def permissions(self) -> frozenset[str]:
        return ROLE_PERMISSIONS.get(self.role, frozenset()) | frozenset(self.extra_permissions)

    def has_permission(self, permission: str) -> bool:
        perms = self.permissions
        return "*" in perms or permission in perms


class ApiKey(BaseModel):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="api_keys")
    name = models.CharField(max_length=128)
    prefix = models.CharField(max_length=12, db_index=True)
    hashed_key = models.CharField(max_length=128)
    scopes = models.JSONField(default=list, blank=True)
    last_used_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self) -> str:
        return f"{self.name} ({self.prefix}...)"

    @property
    def is_active(self) -> bool:
        now = timezone.now()
        if self.revoked_at is not None:
            return False
        return self.expires_at is None or self.expires_at > now


class AuditLog(BaseModel):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name="audit_logs")
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_logs",
    )
    actor_label = models.CharField(max_length=255, blank=True)
    action = models.CharField(max_length=128, db_index=True)
    target_type = models.CharField(max_length=64, blank=True)
    target_id = models.CharField(max_length=64, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("tenant", "action", "-created_at")),
            models.Index(fields=("target_type", "target_id")),
        ]

    def __str__(self) -> str:
        return f"{self.action} by {self.actor_label or self.actor} at {self.created_at}"
