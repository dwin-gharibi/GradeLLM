from __future__ import annotations

from django.db import models

from gradellm.core.models import TenantBaseModel
from gradellm.rules.engine import load_rules


class RuleSet(TenantBaseModel):
    slug = models.SlugField(max_length=128)
    version = models.PositiveIntegerField(default=1)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    source = models.TextField(blank=True)
    compiled = models.JSONField(default=list, blank=True)
    applies_to_kinds = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)

    rubrics = models.ManyToManyField("rubrics.Rubric", blank=True, related_name="rule_sets")

    class Meta:
        ordering = ("slug", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "slug", "version"), name="uniq_ruleset_slug_version"
            )
        ]

    def __str__(self) -> str:
        return f"{self.title} v{self.version}"

    def compile(self) -> list[dict]:
        rules = load_rules(self.source)
        self.compiled = [
            {
                "id": r.id,
                "when": r.when,
                "assert": r.assert_,
                "criterion": r.criterion,
                "severity": r.severity,
                "message": r.message,
                "success_message": r.success_message,
                "weight": r.weight,
                "locator": r.locator,
                "tags": r.tags,
                "enabled": r.enabled,
            }
            for r in rules
        ]
        return self.compiled

    def save(self, *args, **kwargs):
        if self.source:
            self.compile()
        super().save(*args, **kwargs)

    @property
    def rules(self):
        return load_rules(self.compiled)
