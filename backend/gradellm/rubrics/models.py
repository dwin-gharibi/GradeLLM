from __future__ import annotations

from django.db import models, transaction

from gradellm.core.enums import JudgeMode, Modality, VotingStrategy
from gradellm.core.hashing import stable_hash
from gradellm.core.models import TenantBaseModel


class Rubric(TenantBaseModel):
    slug = models.SlugField(max_length=128)
    version = models.PositiveIntegerField(default=1)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)

    is_locked = models.BooleanField(default=False)
    is_default = models.BooleanField(default=False)

    total_points = models.FloatField(default=100.0)
    pass_threshold = models.FloatField(default=0.6)
    judge_mode = models.CharField(
        max_length=32, choices=JudgeMode.choices, default=JudgeMode.BALANCED
    )
    voting_strategy = models.CharField(
        max_length=32, choices=VotingStrategy.choices, default=VotingStrategy.WEIGHTED
    )

    review_confidence_threshold = models.FloatField(default=0.6)
    review_disagreement_threshold = models.FloatField(default=0.25)

    grade_bands = models.JSONField(default=list, blank=True)

    fingerprint = models.CharField(max_length=64, blank=True, db_index=True)

    parent = models.ForeignKey(
        "self", on_delete=models.SET_NULL, null=True, blank=True, related_name="versions"
    )
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("slug", "-version")
        constraints = [
            models.UniqueConstraint(
                fields=("tenant", "slug", "version"), name="uniq_rubric_slug_version"
            )
        ]

    def __str__(self) -> str:
        return f"{self.title} v{self.version}"

    @property
    def is_pipeline(self) -> bool:
        return "grading_stages" in self.metadata

    def compute_fingerprint(self) -> str:
        payload = {
            "slug": self.slug,
            "total_points": self.total_points,
            "pass_threshold": self.pass_threshold,
            "judge_mode": self.judge_mode,
            "voting_strategy": self.voting_strategy,
            "criteria": [c.fingerprint_payload() for c in self.criteria.all()],
        }
        if self.is_pipeline:
            payload["grading_stages"] = self.metadata["grading_stages"]
            payload["review_confidence_threshold"] = self.review_confidence_threshold
        elif self.review_confidence_threshold != 0.6:
            payload["review_confidence_threshold"] = self.review_confidence_threshold
        if self.review_disagreement_threshold != 0.25:
            payload["review_disagreement_threshold"] = self.review_disagreement_threshold
        if self.grade_bands:
            payload["grade_bands"] = self.grade_bands
        return stable_hash(payload)

    def refresh_fingerprint(self) -> str:
        self.fingerprint = self.compute_fingerprint()
        Rubric.objects.filter(pk=self.pk).update(fingerprint=self.fingerprint)
        return self.fingerprint

    def replace_criteria(self, rows: list[dict]) -> None:
        existing = {item.key: item for item in self.criteria.all()}
        for order, data in enumerate(rows):
            attrs = {"order": order, **data}
            checks = attrs.pop("checks", [])
            criterion = existing.pop(attrs["key"], None)
            if criterion is None:
                criterion = Criterion.objects.create(tenant=self.tenant, rubric=self, **attrs)
            else:
                for field, value in attrs.items():
                    setattr(criterion, field, value)
                criterion.save()
            previous = {item.key: item for item in criterion.checks.all()}
            for index, row in enumerate(checks):
                fields = {"order": index, **row}
                check = previous.pop(fields["key"], None)
                if check is None:
                    Check.objects.create(tenant=self.tenant, criterion=criterion, **fields)
                else:
                    for field, value in fields.items():
                        setattr(check, field, value)
                    check.save()
            if previous:
                criterion.checks.filter(key__in=previous).delete()
        if existing:
            removed = self.criteria.filter(key__in=existing)
            self.criteria.filter(parent__in=removed).update(parent=None)
            removed.delete()
        getattr(self, "_prefetched_objects_cache", {}).pop("criteria", None)

    @transaction.atomic
    def clone_new_version(self, **overrides) -> Rubric:
        criteria = list(self.criteria.prefetch_related("checks"))
        next_version = (
            Rubric.objects.filter(tenant=self.tenant, slug=self.slug).aggregate(
                models.Max("version")
            )["version__max"]
            or self.version
        ) + 1

        clone = Rubric.objects.create(
            tenant=self.tenant,
            slug=self.slug,
            version=next_version,
            title=overrides.get("title", self.title),
            description=overrides.get("description", self.description),
            total_points=overrides.get("total_points", self.total_points),
            pass_threshold=overrides.get("pass_threshold", self.pass_threshold),
            judge_mode=overrides.get("judge_mode", self.judge_mode),
            voting_strategy=overrides.get("voting_strategy", self.voting_strategy),
            review_confidence_threshold=overrides.get(
                "review_confidence_threshold", self.review_confidence_threshold
            ),
            review_disagreement_threshold=overrides.get(
                "review_disagreement_threshold", self.review_disagreement_threshold
            ),
            grade_bands=overrides.get("grade_bands", list(self.grade_bands)),
            parent=self,
            metadata=dict(self.metadata),
        )
        copied = {}
        for criterion in criteria:
            copied[criterion.pk] = criterion
            checks = list(criterion.checks.all())
            criterion.pk = None
            criterion.id = None
            criterion.rubric = clone
            criterion.save()
            for check in checks:
                check.pk = None
                check.id = None
                check.criterion = criterion
                check.save()
        for criterion in criteria:
            if criterion.parent_id:
                criterion.parent = copied.get(criterion.parent_id)
                criterion.save(update_fields=["parent"])
        if "criteria" in overrides:
            clone.replace_criteria(overrides["criteria"])
        clone.refresh_fingerprint()
        return clone

    def letter_for(self, ratio: float) -> str:
        bands = self.grade_bands or DEFAULT_GRADE_BANDS
        for letter, threshold in bands:
            if ratio >= threshold:
                return letter
        return bands[-1][0] if bands else "F"


DEFAULT_GRADE_BANDS: list[list] = [
    ["A", 0.90],
    ["B", 0.80],
    ["C", 0.70],
    ["D", 0.60],
    ["F", 0.0],
]


class Criterion(TenantBaseModel):
    rubric = models.ForeignKey(Rubric, on_delete=models.CASCADE, related_name="criteria")
    key = models.SlugField(max_length=128)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    weight = models.FloatField(default=10.0)
    order = models.PositiveIntegerField(default=0)

    applies_to_kinds = models.JSONField(default=list, blank=True)

    modality_weights = models.JSONField(default=dict, blank=True)

    judge_prompt = models.TextField(blank=True)
    score_anchors = models.JSONField(default=list, blank=True)

    is_critical = models.BooleanField(default=False)
    is_optional = models.BooleanField(default=False)

    parent = models.ForeignKey(
        "self", on_delete=models.CASCADE, null=True, blank=True, related_name="children"
    )
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("order", "key")
        verbose_name_plural = "criteria"
        constraints = [
            models.UniqueConstraint(fields=("rubric", "key"), name="uniq_criterion_rubric_key")
        ]

    def __str__(self) -> str:
        return f"{self.title} ({self.weight})"

    def fingerprint_payload(self) -> dict:
        return {
            "key": self.key,
            "weight": self.weight,
            "applies_to_kinds": sorted(self.applies_to_kinds or []),
            "modality_weights": self.modality_weights,
            "is_critical": self.is_critical,
            "is_optional": self.is_optional,
            "judge_prompt": self.judge_prompt,
            **({"score_anchors": self.score_anchors} if self.score_anchors else {}),
            "checks": [c.fingerprint_payload() for c in self.checks.all()],
        }

    def resolved_modality_weights(self) -> dict[str, float]:
        weights = {k: float(v) for k, v in (self.modality_weights or {}).items() if v > 0}
        if not weights:
            weights = dict(DEFAULT_MODALITY_WEIGHTS)
        total = sum(weights.values())
        return {k: v / total for k, v in weights.items()} if total else {}


DEFAULT_MODALITY_WEIGHTS: dict[str, float] = {
    Modality.EXECUTION: 0.35,
    Modality.RULE: 0.25,
    Modality.STATIC: 0.15,
    Modality.JUDGE: 0.20,
    Modality.VISION: 0.05,
}


class Check(TenantBaseModel):
    class CheckType(models.TextChoices):
        RULE = "rule", "Rule"
        JUDGE = "judge", "LLM judge"
        WORKER = "worker", "Worker"
        METRIC = "metric", "Metric threshold"

    criterion = models.ForeignKey(Criterion, on_delete=models.CASCADE, related_name="checks")
    key = models.SlugField(max_length=128)
    check_type = models.CharField(max_length=16, choices=CheckType.choices)
    title = models.CharField(max_length=255, blank=True)

    config = models.JSONField(default=dict, blank=True)

    weight = models.FloatField(default=1.0)
    penalty = models.FloatField(default=0.0)
    bonus = models.FloatField(default=0.0)
    is_blocking = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ("order", "key")
        constraints = [
            models.UniqueConstraint(
                fields=("criterion", "key"), name="uniq_check_criterion_key"
            )
        ]

    def __str__(self) -> str:
        return f"{self.criterion.key}.{self.key}"

    def fingerprint_payload(self) -> dict:
        return {
            "key": self.key,
            "type": self.check_type,
            "config": self.config,
            "weight": self.weight,
            "penalty": self.penalty,
            "bonus": self.bonus,
            "is_blocking": self.is_blocking,
        }
