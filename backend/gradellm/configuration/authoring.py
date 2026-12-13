from __future__ import annotations

from dataclasses import dataclass, field

import structlog
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from gradellm.configuration import flags
from gradellm.configuration.resolution import modality_availability, resolve_config
from gradellm.configuration.schemas import MODALITIES, ConfigIssue, issues_from_validation_error
from gradellm.core.enums import AssetKind, JudgeMode, VotingStrategy
from gradellm.core.exceptions import ConfigurationError, RuleError

logger = structlog.get_logger(__name__)

WEIGHT_TOLERANCE = 0.01


class CheckDoc(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    key: str
    type: str
    title: str = ""
    config: dict = Field(default_factory=dict)
    weight: float = Field(default=1.0, ge=0)
    penalty: float = Field(default=0.0, ge=0)
    bonus: float = Field(default=0.0, ge=0)
    is_blocking: bool = False

    @field_validator("type")
    @classmethod
    def _known_type(cls, value: str) -> str:
        allowed = ["rule", "judge", "worker", "metric"]
        if value not in allowed:
            raise ValueError(f"unknown check type {value!r}. Available: {', '.join(allowed)}")
        return value


class CriterionDoc(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    key: str
    title: str
    description: str = ""
    weight: float = Field(ge=0)
    order: int = Field(default=0, ge=0)
    applies_to_kinds: list[str] = Field(default_factory=list)
    modality_weights: dict[str, float] = Field(default_factory=dict)
    judge_prompt: str = ""
    score_anchors: list[dict] = Field(default_factory=list)
    is_critical: bool = False
    is_optional: bool = False
    checks: list[CheckDoc] = Field(default_factory=list)


class RubricDoc(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    slug: str
    title: str
    description: str = ""
    total_points: float = Field(default=100.0, gt=0)
    pass_threshold: float = Field(default=0.6, ge=0, le=1)
    judge_mode: str = JudgeMode.BALANCED
    voting_strategy: str = VotingStrategy.WEIGHTED
    review_confidence_threshold: float = Field(default=0.6, ge=0, le=1)
    review_disagreement_threshold: float = Field(default=0.25, ge=0, le=1)
    grade_bands: list[list] = Field(default_factory=list)
    criteria: list[CriterionDoc] = Field(min_length=1)

    @field_validator("judge_mode")
    @classmethod
    def _known_mode(cls, value: str) -> str:
        if value not in JudgeMode.values:
            raise ValueError(f"unknown judge mode {value!r}")
        return value

    @field_validator("voting_strategy")
    @classmethod
    def _known_strategy(cls, value: str) -> str:
        if value not in VotingStrategy.values:
            raise ValueError(f"unknown voting strategy {value!r}")
        return value


@dataclass(slots=True)
class RubricValidation:
    errors: list[ConfigIssue] = field(default_factory=list)
    warnings: list[ConfigIssue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict:
        return {
            "valid": self.valid,
            "errors": [issue.as_dict() for issue in self.errors],
            "warnings": [issue.as_dict() for issue in self.warnings],
        }

    def add(self, path: str, message: str, severity: str = "error") -> None:
        issue = ConfigIssue(path, message, severity)
        (self.errors if severity == "error" else self.warnings).append(issue)


@dataclass(slots=True)
class _CriterionView:
    key: str
    title: str
    weight: float
    modality_weights: dict
    applies_to_kinds: list
    is_critical: bool
    is_optional: bool
    checks: list[dict]


def _views_from_document(doc: RubricDoc) -> list[_CriterionView]:
    return [
        _CriterionView(
            key=criterion.key,
            title=criterion.title,
            weight=criterion.weight,
            modality_weights=dict(criterion.modality_weights),
            applies_to_kinds=list(criterion.applies_to_kinds),
            is_critical=criterion.is_critical,
            is_optional=criterion.is_optional,
            checks=[
                {"key": check.key, "type": check.type, "config": dict(check.config)}
                for check in criterion.checks
            ],
        )
        for criterion in doc.criteria
    ]


def _views_from_rubric(rubric) -> list[_CriterionView]:
    return [
        _CriterionView(
            key=criterion.key,
            title=criterion.title,
            weight=criterion.weight,
            modality_weights=dict(criterion.modality_weights or {}),
            applies_to_kinds=list(criterion.applies_to_kinds or []),
            is_critical=criterion.is_critical,
            is_optional=criterion.is_optional,
            checks=[
                {"key": check.key, "type": check.check_type, "config": dict(check.config or {})}
                for check in criterion.checks.all()
            ],
        )
        for criterion in rubric.criteria.prefetch_related("checks")
    ]


def validate_rubric(rubric, *, tenant=None, assignment=None) -> RubricValidation:
    config = resolve_config(tenant or rubric.tenant, assignment)
    return _validate(
        _views_from_rubric(rubric),
        total_points=rubric.total_points,
        config=config,
    )


def validate_document(payload: dict, *, tenant=None, assignment=None) -> RubricValidation:
    try:
        doc = RubricDoc.model_validate(payload)
    except ValidationError as exc:
        validation = RubricValidation()
        validation.errors.extend(issues_from_validation_error(exc))
        return validation

    config = resolve_config(tenant, assignment) if tenant is not None else None
    return _validate(_views_from_document(doc), total_points=doc.total_points, config=config)


def _validate(
    criteria: list[_CriterionView], *, total_points: float, config
) -> RubricValidation:
    validation = RubricValidation()

    if not criteria:
        validation.add("criteria", "a rubric with no criteria cannot score anything")
        return validation

    _check_keys(criteria, validation)
    _check_weights(criteria, total_points, validation)
    _check_modalities(criteria, config, validation)
    _check_checks(criteria, config, validation)
    return validation


def _check_keys(criteria: list[_CriterionView], validation: RubricValidation) -> None:
    seen: set[str] = set()
    for criterion in criteria:
        if criterion.key in seen:
            validation.add(
                f"criteria.{criterion.key}",
                "duplicate criterion key - evidence is attributed by key, so two "
                "criteria sharing one would score from each other's evidence",
            )
        seen.add(criterion.key)

        check_keys: set[str] = set()
        for check in criterion.checks:
            if check["key"] in check_keys:
                validation.add(
                    f"criteria.{criterion.key}.checks.{check['key']}",
                    "duplicate check key within this criterion",
                )
            check_keys.add(check["key"])

        if criterion.is_critical and criterion.is_optional:
            validation.add(
                f"criteria.{criterion.key}",
                "a criterion cannot be both critical (failing it caps the whole "
                "grade) and optional (it may be skipped)",
            )

        unknown_kinds = [
            kind for kind in criterion.applies_to_kinds if kind not in AssetKind.values
        ]
        if unknown_kinds:
            validation.add(
                f"criteria.{criterion.key}.applies_to_kinds",
                f"unknown asset kind(s) {', '.join(unknown_kinds)}; this criterion would "
                "never apply to anything. Available: " + ", ".join(AssetKind.values),
            )


def _check_weights(
    criteria: list[_CriterionView], total_points: float, validation: RubricValidation
) -> None:
    for criterion in criteria:
        if criterion.weight <= 0 and not criterion.is_optional:
            validation.add(
                f"criteria.{criterion.key}.weight",
                "a non-optional criterion worth zero points is graded and then ignored",
            )

    scored = sum(c.weight for c in criteria if not c.is_optional)
    if abs(scored - total_points) > WEIGHT_TOLERANCE:
        shortfall = total_points - scored
        detail = (
            f"no submission can score above {scored:g}"
            if shortfall > 0
            else f"a perfect submission would score {scored:g}"
        )
        validation.add(
            "total_points",
            f"the criteria are worth {scored:g} points but the rubric totals "
            f"{total_points:g} - {detail}",
        )


def _check_modalities(
    criteria: list[_CriterionView], config, validation: RubricValidation
) -> None:
    availability = modality_availability(config) if config is not None else {}

    for criterion in criteria:
        weights = criterion.modality_weights
        for modality, weight in weights.items():
            if modality not in MODALITIES:
                validation.add(
                    f"criteria.{criterion.key}.modality_weights.{modality}",
                    f"unknown modality {modality!r} - it is silently ignored when "
                    "scoring, so this criterion is graded on less than its author "
                    "intended. Available: " + ", ".join(sorted(MODALITIES)),
                )
                continue
            if not isinstance(weight, int | float) or weight < 0:
                validation.add(
                    f"criteria.{criterion.key}.modality_weights.{modality}",
                    f"weight must be a non-negative number, got {weight!r}",
                )

        usable = {m: w for m, w in weights.items() if m in MODALITIES and w > 0}
        total = sum(usable.values())
        if not total:
            continue

        for modality, weight in sorted(usable.items(), key=lambda item: -item[1]):
            reason = availability.get(modality, "")
            if not reason:
                continue
            share = weight / total
            validation.add(
                f"criteria.{criterion.key}.modality_weights.{modality}",
                f"this criterion weights {modality} at {share:.0%} but {reason}. "
                f"Coverage is measured in weight, so its confidence is capped near "
                f"{1 - share:.0%} of what it would otherwise be and every submission "
                "will be escalated for review.",
                severity="warning",
            )


def _check_checks(criteria: list[_CriterionView], config, validation: RubricValidation) -> None:
    from gradellm.judges.base import judge_registry
    from gradellm.rules.engine import OPERATORS
    from gradellm.workers.base import worker_registry

    for criterion in criteria:
        for check in criterion.checks:
            path = f"criteria.{criterion.key}.checks.{check['key']}"
            check_config = check["config"]

            if check["type"] == "worker":
                name = check_config.get("worker")
                if not name:
                    validation.add(path, "a worker check must name a 'worker' in its config")
                elif worker_registry.names() and name not in worker_registry:
                    validation.add(
                        path,
                        f"worker {name!r} is not installed in this deployment, so this "
                        "check produces no evidence. Available: "
                        + ", ".join(worker_registry.names()),
                    )

            elif check["type"] == "metric":
                if not check_config.get("evidence_key"):
                    validation.add(
                        path,
                        "a metric check must name the 'evidence_key' it thresholds",
                    )
                operator = check_config.get("operator")
                if not operator:
                    validation.add(path, "a metric check must name an 'operator'")
                elif operator not in OPERATORS:
                    validation.add(
                        path,
                        f"unknown operator {operator!r}. Available: "
                        + ", ".join(OPERATORS.names()),
                    )

            elif check["type"] == "rule":
                _check_rule(check_config, path, validation)

            elif check["type"] == "judge":
                named = check_config.get("judges") or []
                unknown = [
                    name
                    for name in named
                    if judge_registry.names() and name not in judge_registry
                ]
                if unknown:
                    validation.add(
                        path,
                        f"unknown judge(s) {', '.join(unknown)}. Available: "
                        + ", ".join(judge_registry.names()),
                    )
                if check_config.get("agentic") and config is not None:
                    if not config.judges.agentic_panel:
                        validation.add(
                            path,
                            "this check asks for agentic judging but the tenant has no "
                            "agentic panel configured, so it falls back to reading the "
                            "code rather than running it",
                            severity="warning",
                        )


def _check_rule(check_config: dict, path: str, validation: RubricValidation) -> None:
    from gradellm.rules.engine import OPERATORS, RESERVED_KEYS, load_rules

    source = check_config.get("rules")
    if not source:
        validation.add(path, "a rule check must carry a 'rules' block")
        return
    try:
        rules = load_rules(source)
    except RuleError as exc:
        validation.add(path, f"the rule block does not parse: {exc}")
        return

    def walk(condition, rule_id: str) -> None:
        if isinstance(condition, list):
            for item in condition:
                walk(item, rule_id)
            return
        if not isinstance(condition, dict):
            return
        for key, value in condition.items():
            if key in ("all", "any", "none", "not"):
                walk(value, rule_id)
            elif key not in RESERVED_KEYS and key not in OPERATORS:
                validation.add(
                    path,
                    f"rule {rule_id!r} uses unknown operator {key!r}. Available: "
                    + ", ".join(OPERATORS.names()),
                )

    for rule in rules:
        walk(rule.when, rule.id)
        walk(rule.assert_, rule.id)


def assert_rubric_gradeable(rubric, *, tenant=None, assignment=None) -> RubricValidation:
    tenant = tenant or rubric.tenant
    validation = validate_rubric(rubric, tenant=tenant, assignment=assignment)
    strict = flags.is_enabled(flags.STRICT_RUBRIC_VALIDATION.key, tenant)

    blocking = list(validation.errors)
    if strict:
        blocking.extend(validation.warnings)

    if blocking:
        raise ConfigurationError(
            f"rubric '{rubric.slug}' v{rubric.version} is not gradeable: "
            + "; ".join(str(issue) for issue in blocking)
        )
    return validation


def export_document(rubric) -> dict:
    return {
        "slug": rubric.slug,
        "title": rubric.title,
        "description": rubric.description,
        "total_points": rubric.total_points,
        "pass_threshold": rubric.pass_threshold,
        "judge_mode": rubric.judge_mode,
        "voting_strategy": rubric.voting_strategy,
        "review_confidence_threshold": rubric.review_confidence_threshold,
        "review_disagreement_threshold": rubric.review_disagreement_threshold,
        "grade_bands": list(rubric.grade_bands or []),
        "criteria": [
            {
                "key": criterion.key,
                "title": criterion.title,
                "description": criterion.description,
                "weight": criterion.weight,
                "order": criterion.order,
                "applies_to_kinds": list(criterion.applies_to_kinds or []),
                "modality_weights": dict(criterion.modality_weights or {}),
                "judge_prompt": criterion.judge_prompt,
                "score_anchors": list(criterion.score_anchors or []),
                "is_critical": criterion.is_critical,
                "is_optional": criterion.is_optional,
                "checks": [
                    {
                        "key": check.key,
                        "type": check.check_type,
                        "title": check.title,
                        "config": dict(check.config or {}),
                        "weight": check.weight,
                        "penalty": check.penalty,
                        "bonus": check.bonus,
                        "is_blocking": check.is_blocking,
                    }
                    for check in criterion.checks.all()
                ],
            }
            for criterion in rubric.criteria.prefetch_related("checks")
        ],
    }


def apply_document(tenant, payload: dict, *, actor=None, reason: str = ""):
    from django.db import transaction

    from gradellm.rubrics.models import Check, Criterion, Rubric
    from gradellm.tenancy.services import record_audit

    validation = validate_document(payload, tenant=tenant)
    if not validation.valid:
        raise ConfigurationError(
            "the rubric was refused: " + "; ".join(str(issue) for issue in validation.errors)
        )

    doc = RubricDoc.model_validate(payload)
    with transaction.atomic():
        previous = (
            Rubric.objects.filter(tenant=tenant, slug=doc.slug).order_by("-version").first()
        )
        version = (previous.version + 1) if previous else 1

        rubric = Rubric.objects.create(
            tenant=tenant,
            slug=doc.slug,
            version=version,
            title=doc.title,
            description=doc.description,
            total_points=doc.total_points,
            pass_threshold=doc.pass_threshold,
            judge_mode=doc.judge_mode,
            voting_strategy=doc.voting_strategy,
            review_confidence_threshold=doc.review_confidence_threshold,
            review_disagreement_threshold=doc.review_disagreement_threshold,
            grade_bands=[list(band) for band in doc.grade_bands],
            parent=previous,
        )
        for criterion_doc in doc.criteria:
            criterion = Criterion.objects.create(
                tenant=tenant,
                rubric=rubric,
                key=criterion_doc.key,
                title=criterion_doc.title,
                description=criterion_doc.description,
                weight=criterion_doc.weight,
                order=criterion_doc.order,
                applies_to_kinds=list(criterion_doc.applies_to_kinds),
                modality_weights=dict(criterion_doc.modality_weights),
                judge_prompt=criterion_doc.judge_prompt,
                score_anchors=list(criterion_doc.score_anchors),
                is_critical=criterion_doc.is_critical,
                is_optional=criterion_doc.is_optional,
            )
            for order, check_doc in enumerate(criterion_doc.checks):
                Check.objects.create(
                    tenant=tenant,
                    criterion=criterion,
                    key=check_doc.key,
                    check_type=check_doc.type,
                    title=check_doc.title,
                    config=dict(check_doc.config),
                    weight=check_doc.weight,
                    penalty=check_doc.penalty,
                    bonus=check_doc.bonus,
                    is_blocking=check_doc.is_blocking,
                    order=order,
                )
        rubric.refresh_fingerprint()

    record_audit(
        tenant=tenant,
        action="rubric.authored",
        actor=actor,
        target=rubric,
        payload={
            "slug": rubric.slug,
            "version": rubric.version,
            "reason": reason,
            "criteria": [criterion.key for criterion in doc.criteria],
            "warnings": [issue.as_dict() for issue in validation.warnings],
        },
    )
    return rubric


def dry_run(rubric, submission, *, keep: bool = False) -> dict:
    from gradellm.configuration.resolution import run_options_for
    from gradellm.evaluation.orchestrator import run_evaluation
    from gradellm.evaluation.services import create_run

    validation = validate_rubric(rubric, tenant=rubric.tenant)
    if not validation.valid:
        return {
            "executed": False,
            "validation": validation.as_dict(),
            "reason": "the rubric did not validate, so it was not executed",
        }

    assignment = submission.assignment
    options = {**run_options_for(rubric.tenant, assignment), "dry_run": True}
    run = create_run(submission=submission, rubric=rubric, options=options)

    try:
        run = run_evaluation(run)
        report = _dry_run_report(run, rubric, validation)
    finally:
        if not keep:
            run.delete()
    return report


def _dry_run_report(run, rubric, validation: RubricValidation) -> dict:
    from gradellm.core.enums import StepStatus
    from gradellm.scoring.models import CriterionScore

    scores = {
        score.criterion.key: score
        for score in CriterionScore.objects.filter(run=run).select_related("criterion")
    }
    criteria: list[dict] = []
    missing_overall: set[str] = set()

    for criterion in rubric.criteria.all():
        intended = criterion.resolved_modality_weights()
        score = scores.get(criterion.key)
        breakdown = (score.breakdown or {}) if score is not None else {}
        reported = {entry["modality"] for entry in (breakdown.get("modalities") or [])}
        missing = {m: w for m, w in intended.items() if m not in reported}
        missing_overall.update(missing)
        covered = sum(w for m, w in intended.items() if m in reported)
        total = sum(intended.values()) or 1.0

        criteria.append(
            {
                "criterion": criterion.key,
                "points": round(score.points, 2) if score else 0.0,
                "max_points": criterion.weight,
                "confidence": round(score.confidence, 4) if score else 0.0,
                "coverage": round(covered / total, 4),
                "reported_modalities": sorted(reported),
                "missing_evidence": [
                    {"modality": modality, "intended_weight": round(weight, 4)}
                    for modality, weight in sorted(missing.items(), key=lambda i: -i[1])
                ],
                "review_reason": score.review_reason if score else "no score was produced",
            }
        )

    grade = getattr(run, "grade", None)
    failed_steps = list(
        run.steps.filter(status=StepStatus.FAILED).values_list("worker", flat=True)
    )

    return {
        "executed": True,
        "validation": validation.as_dict(),
        "criteria": criteria,
        "missing_modalities": sorted(missing_overall),
        "grade": {
            "points": round(grade.total_points, 2) if grade else 0.0,
            "max_points": grade.max_points if grade else rubric.total_points,
            "confidence": round(grade.confidence, 4) if grade else 0.0,
            "needs_human_review": grade.needs_human_review if grade else True,
            "review_reasons": list(grade.review_reasons or []) if grade else [],
        },
        "failed_steps": sorted(set(failed_steps)),
        "cost_usd": float(run.total_cost_usd or 0),
        "status": run.status,
    }
