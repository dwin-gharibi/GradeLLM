from __future__ import annotations

import re
from uuid import UUID

from django.utils.crypto import constant_time_compare, salted_hmac

from gradellm.core.hashing import canonical_json
from gradellm.integrations.catalogue_lms import FIXED_GRADEBOOKS

GRADEBOOKS = {
    "blackboard",
    "brightspace",
    "canvas",
    "google_classroom",
    "juniora",
    "moodle",
    "schoology",
}
REPOSITORIES = {"github", "gitlab", "bitbucket"}


def sign_origin(submission, connection) -> str:
    metadata = {k: v for k, v in submission.metadata.items() if k != "origin_signature"}
    config = {
        k: v
        for k, v in connection.config.items()
        if k not in {"auto_evaluate", "delivery_assignments", "use_webhook"}
    }
    source = [
        connection.tenant_id,
        connection.pk,
        connection.connector,
        config,
        submission.tenant_id,
        submission.pk,
        submission.assignment_id,
        submission.learner_id,
        submission.attempt,
        submission.source,
        submission.external_ref,
        metadata,
    ]
    return salted_hmac(
        "gradellm.integrations.origin.v1", canonical_json(source), algorithm="sha256"
    ).hexdigest()


def verified_origin(submission, connection) -> bool:
    metadata = submission.metadata
    if not isinstance(metadata, dict) or metadata.get("connection") != str(connection.pk):
        return False
    signature = metadata.get("origin_signature")
    return (
        isinstance(signature, str)
        and signature.isascii()
        and constant_time_compare(signature, sign_origin(submission, connection))
    )


def _has_newer_import(connection, submission, **target) -> bool:
    from gradellm.submissions.models import Submission

    newer = Submission.objects.filter(
        tenant_id=connection.tenant_id,
        source=connection.connector,
        metadata__connection=str(connection.pk),
        created_at__gt=submission.created_at,
        **target,
    )
    return any(verified_origin(item, connection) for item in newer.iterator())


def within_scope(connection, assignment_id) -> bool:
    scopes = connection.config.get("delivery_assignments", [])
    if scopes == []:
        return True
    if not isinstance(scopes, list) or not assignment_id:
        return False
    try:
        return UUID(str(assignment_id)) in {UUID(str(item)) for item in scopes}
    except ValueError:
        return False


def for_destination(connection, event, payload, submission, *, run=None):
    name = connection.connector
    if name == "lti_ags" or name in FIXED_GRADEBOOKS:
        scopes = connection.config.get("delivery_assignments")
        grade = getattr(run, "grade", None)
        if (
            event != "grade.released"
            or not grade
            or not grade.is_released
            or grade.tenant_id != connection.tenant_id
            or run.tenant_id != connection.tenant_id
            or run.submission.tenant_id != connection.tenant_id
            or scopes != [str(run.submission.assignment_id)]
            or not run.submission.learner_id
            or run.submission.learner.tenant_id != connection.tenant_id
            or run.submission.assignment.tenant_id != connection.tenant_id
        ):
            return None
        learner_id = str(run.submission.learner_id)
        if name in FIXED_GRADEBOOKS:
            if connection.config.get("delivery_learner_id") != learner_id:
                return None
            return grade_event(run, grade)
        roster = connection.config.get("learner_map")
        if not isinstance(roster, dict):
            return None
        user_id = roster.get(learner_id)
        if not isinstance(user_id, str) or not user_id.strip():
            return None
        return {**grade_event(run, grade), "external_learner_id": user_id}
    if name not in GRADEBOOKS | REPOSITORIES:
        return dict(payload)
    if name in GRADEBOOKS and event != "grade.released":
        return None
    if name in REPOSITORIES and event not in {"run.completed", "run.needs_review"}:
        return None
    if not submission or submission.source != name:
        return None
    if not verified_origin(submission, connection):
        return None
    metadata = submission.metadata

    if name in REPOSITORIES:
        commit = str(metadata.get("commit") or "")
        if not re.fullmatch(r"[0-9a-fA-F]{7,64}", commit):
            return None
        if name == "github" and metadata.get("repository") != connection.config.get(
            "repository"
        ):
            return None
        return {**payload, "commit": commit}

    if name in {"google_classroom", "juniora"}:
        reference = metadata.get("external_ref") or submission.external_ref
        submission_id = reference.rsplit(":", 1)[-1]
        if submission_id == "None" or not re.fullmatch(r"[a-zA-Z0-9_-]+", submission_id):
            return None
        if name == "google_classroom" and _has_newer_import(
            connection, submission, metadata__external_ref=reference
        ):
            return None
        return {**payload, "external_submission_id": submission_id}

    learner_id = str(metadata.get("origin_learner_id") or "")
    if learner_id == "None" or not re.fullmatch(r"[a-zA-Z0-9_-]+", learner_id):
        return None
    if name == "canvas" and _has_newer_import(
        connection, submission, metadata__origin_learner_id=learner_id
    ):
        return None
    destination = {**payload, "external_learner_id": learner_id}
    if name == "moodle":
        attempt = str(metadata.get("attempt"))
        if not re.fullmatch(r"[0-9]{1,10}", attempt):
            return None
        destination["external_attempt"] = int(attempt)
    return destination


def grade_event(run, grade) -> dict:
    return {
        "run_id": str(run.id),
        "submission_id": str(run.submission_id),
        "assignment_id": str(run.submission.assignment_id),
        "assignment": run.submission.assignment.slug,
        "points": grade.total_points,
        "max_points": grade.max_points,
        "letter": grade.letter,
        "passed": grade.passed,
        "released_at": grade.released_at.isoformat(),
    }
