from uuid import UUID

from django.utils.crypto import salted_hmac

from gradellm.core.enums import Modality
from gradellm.core.exceptions import ConfigurationError
from gradellm.core.hashing import canonical_json
from gradellm.testing.models import TestSuite, applicable_suites


def _enabled(name, options):
    return name not in options.get("exclude_workers", []) and (
        not options.get("workers") or name in options["workers"]
    )


def panel_enabled(options):
    return _enabled("judge.panel", options)


def suites_enabled(options):
    provider = options.get("sandbox", {}).get("provider")
    return _enabled("tests.defined", options) and provider not in ("", "none", "disabled")


def execution_criteria(rubric):
    return {
        criterion.key
        for criterion in rubric.criteria.all()
        if criterion.weight > 0
        and criterion.resolved_modality_weights().get(Modality.EXECUTION)
    }


def fingerprints(suites):
    return {
        str(suite.pk): salted_hmac(
            "gradellm.tests.defined",
            canonical_json(suite.fingerprint_payload()),
            algorithm="sha256",
        ).hexdigest()
        for suite in suites
    }


def _requested_ids(options) -> set[UUID] | None:
    if "test_suite_ids" not in options:
        return None
    selection = options["test_suite_ids"]
    if not isinstance(selection, list) or not all(isinstance(s, str) for s in selection):
        raise ConfigurationError("Choose test suites from the list.")
    try:
        return {UUID(item) for item in selection}
    except ValueError as exc:
        raise ConfigurationError("Invalid test suite identifier.") from exc


def suites_for_run(run_id) -> list[TestSuite] | None:
    from gradellm.evaluation.models import EvaluationRun

    if not run_id:
        return []
    run = (
        EvaluationRun.objects.select_related("submission__assignment").filter(pk=run_id).first()
    )
    if run is None or not suites_enabled(run.options):
        return []
    assignment = run.submission.assignment
    if assignment is None or assignment.tenant_id != run.tenant_id:
        return []

    suites = applicable_suites(assignment, run.rubric_id)
    try:
        ids = _requested_ids(run.options)
    except ConfigurationError:
        return None
    if ids is None:
        if "test_suite_fingerprints" in run.options or "grade_request_key" in run.options:
            return None
        return list(suites.prefetch_related("cases"))
    selected = list(suites.filter(pk__in=ids).prefetch_related("cases"))
    pinned = run.options.get("test_suite_fingerprints")
    if len(selected) != len(ids) or pinned != fingerprints(selected):
        return None
    return selected


def suite_cache_identity(run_id) -> dict:
    suites = suites_for_run(run_id)
    return fingerprints(suites) if suites is not None else {"changed": str(run_id)}


def pin_suite_selection(options, assignment, rubric):
    options.pop("test_suite_fingerprints", None)
    guided = "grade_request_key" in options
    if not guided and "test_suite_ids" not in options:
        return

    ids = _requested_ids(options)

    if not suites_enabled(options):
        if ids:
            raise ConfigurationError("Defined tests are disabled for this assignment.")
        ids = set()

    queryset = applicable_suites(assignment, rubric.pk)
    if ids is not None:
        queryset = queryset.filter(pk__in=ids)
    suites = [
        suite
        for suite in queryset.prefetch_related("cases")
        if any(case.is_active for case in suite.cases.all())
    ]
    if ids is not None and len(suites) != len(ids):
        raise ConfigurationError(
            "A test suite is no longer active for this assignment or rubric. Refresh suites."
        )
    if guided and not panel_enabled(options):
        eligible = execution_criteria(rubric)
        if not any(
            s.criterion_key in eligible and s.weight > 0 and s.total_points > 0 for s in suites
        ):
            raise ConfigurationError(
                "The judge panel is disabled. Select a test suite that scores this rubric."
            )

    options["test_suite_fingerprints"] = fingerprints(suites)
    options["test_suite_ids"] = list(options["test_suite_fingerprints"])
