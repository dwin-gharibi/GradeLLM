from __future__ import annotations

import copy
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

import structlog
from celery import shared_task
from django.db import InterfaceError, OperationalError, transaction

from gradellm.core.exceptions import ConfigurationError, TransientError
from gradellm.core.hashing import hash_bytes, stable_hash
from gradellm.integrations import egress
from gradellm.integrations.base import assignment_targets, connector_registry, scrub
from gradellm.integrations.models import Connection, SyncLog
from gradellm.observability.metrics import connector_syncs

logger = structlog.get_logger(__name__)


@dataclass
class ImportReport:
    mapped: int = 0
    unmapped: int = 0
    unchanged: int = 0
    grading_failed: int = 0
    unmapped_refs: list[str] = field(default_factory=list)
    imported: list = field(default_factory=list)

    def detail(self) -> str:
        text = f"{len(self.imported)} imported, {self.unchanged} unchanged, {self.unmapped} unmapped."
        if self.grading_failed:
            text += f" Could not start grading for {self.grading_failed}. Check the assignment rubric and run limits."
        return text


def _reference(value):
    return "" if value is None else str(value).strip()


def _source_revision(metadata, submitted_at):
    revision = {}
    for key in (
        "attempt",
        "revision",
        "revision_id",
        "version",
        "commit",
        "figma_version",
        "schoology_revision",
    ):
        value = _reference(metadata.get(key))
        if value:
            revision[key] = value
    if submitted_at is not None:
        if isinstance(submitted_at, datetime) and submitted_at.tzinfo:
            submitted_at = submitted_at.astimezone(UTC)
        revision["submitted_at"] = submitted_at
    return revision


def _receipt(connection, assignment, fetched):
    from gradellm.integrations.delivery import verified_origin
    from gradellm.submissions.models import Submission

    files = sorted((item.path, hash_bytes(item.data)) for item in fetched.files)
    content = stable_hash(
        [files, _reference(fetched.external_learner_id), fetched.learner_email]
    )
    revision = _source_revision(fetched.metadata or {}, fetched.submitted_at)
    fingerprint = stable_hash([content, revision]) if revision else content
    ref = _reference(fetched.external_ref)
    scoped = "source:" + stable_hash([str(connection.pk), ref or content])
    candidates = [ref, scoped] if ref and len(ref) <= 255 else [scoped]
    prior = {
        item.external_ref: item
        for item in Submission.objects.filter(
            tenant=connection.tenant,
            assignment=assignment,
            source=connection.connector,
            external_ref__in=candidates,
        ).order_by("created_at")
    }
    for candidate in candidates:
        item = prior.get(candidate)
        if item is None:
            continue
        metadata = item.metadata
        if verified_origin(item, connection):
            prior_fingerprint = metadata.get("source_fingerprint")
            if (
                connection.connector == "google_classroom"
                and revision.keys() <= {"submitted_at"}
                and item.submitted_at is not None
                and (fetched.submitted_at is None or fetched.submitted_at <= item.submitted_at)
            ):
                timestamped = stable_hash([content, _source_revision({}, item.submitted_at)])
                unchanged = prior_fingerprint in (content, timestamped)
            elif revision and prior_fingerprint == content:
                prior_time = item.submitted_at if fetched.submitted_at is not None else None
                unchanged = _source_revision(metadata, prior_time) == revision
            else:
                unchanged = prior_fingerprint == fingerprint
            return candidate, fingerprint, unchanged
    for candidate in candidates:
        if candidate not in prior:
            return candidate, fingerprint, False
    raise ConfigurationError(
        "The submission reference conflicts with an existing import. Check its origin."
    )


def _import_one(connection, assignment, fetched, *, preview, skip_unchanged):
    from gradellm.integrations.delivery import sign_origin
    from gradellm.submissions.models import Assignment
    from gradellm.submissions.services import ingest_submission, resolve_learner

    with transaction.atomic():
        if not preview:
            Assignment.objects.select_for_update().only("id").get(
                tenant=connection.tenant, pk=assignment.pk
            )
        ref, fingerprint, unchanged = _receipt(connection, assignment, fetched)
        if preview or (skip_unchanged and unchanged):
            return None, unchanged
        learner = resolve_learner(
            tenant=connection.tenant,
            display_name=fetched.learner_name,
            email=fetched.learner_email,
            external_id=_reference(fetched.external_learner_id),
            source=connection.connector,
        )
        submission = ingest_submission(
            tenant=connection.tenant,
            assignment=assignment,
            files=fetched.files,
            learner=learner,
            source=connection.connector,
            external_ref=ref,
            submitted_at=fetched.submitted_at,
            metadata={
                **(fetched.metadata or {}),
                "connection": str(connection.id),
                "assignment_ref": _reference(fetched.assignment_ref),
                "external_ref": _reference(fetched.external_ref),
                "origin_learner_id": _reference(fetched.external_learner_id),
                "origin_assignment_ref": _reference(fetched.assignment_ref),
                "source_fingerprint": fingerprint,
            },
        )
        submission.metadata["origin_signature"] = sign_origin(submission, connection)
        submission.save(update_fields=["metadata"])
        return submission, False


def process_fetched(
    connection, fetched_list, *, preview=False, skip_unchanged=True, report=None
):
    from gradellm.evaluation.services import create_run

    report = report or ImportReport()
    mapping = connection.assignment_map or {}
    default = _reference(connection.config.get("default_assignment"))
    targets = assignment_targets(connection.tenant, [*mapping.values(), default])
    for fetched in fetched_list:
        ref = _reference(fetched.assignment_ref)
        destination = _reference(mapping.get(ref, default))
        assignment = targets.get(destination)
        if assignment is None:
            report.unmapped += 1
            if ref and ref not in report.unmapped_refs and len(report.unmapped_refs) < 10:
                report.unmapped_refs.append(scrub(ref, connection)[:128])
            if (
                not preview
                and skip_unchanged
                and (destination or not mapping or ref in mapping)
            ):
                raise ConfigurationError(
                    "Choose a valid assignment or map the incoming platform references, then sync again."
                )
            continue
        report.mapped += 1
        submission, unchanged = _import_one(
            connection, assignment, fetched, preview=preview, skip_unchanged=skip_unchanged
        )
        report.unchanged += int(unchanged)
        if submission is None:
            continue
        report.imported.append(submission)
        if connection.config.get("auto_evaluate", True):
            try:
                create_run(submission=submission, enqueue=True)
            except Exception as exc:
                report.grading_failed += 1
                logger.warning(
                    "integration.autorun_failed",
                    submission=str(submission.id),
                    error_type=type(exc).__name__,
                )
    return report


def ingest_fetched(connection, fetched_list) -> list:
    return process_fetched(connection, fetched_list, skip_unchanged=False).imported


def fetch_pending(connection, connector, *, preview=False):
    staged = copy.copy(connection)
    staged.sync_state = copy.deepcopy(connection.sync_state or {})
    staged.config = copy.deepcopy(connection.config or {})
    staged.credentials = copy.deepcopy(connection.credentials or {})
    save = staged.save

    def stage_save(*args, **kwargs):
        if not preview:
            fields = set(kwargs.get("update_fields") or ()) & {"credentials", "config"}
            if fields:
                save(update_fields=[*fields, "updated_at"])

    staged.save = stage_save
    rows = list(connector.fetch(staged, since=connection.last_synced_at))
    return rows, staged.sync_state


@shared_task(
    bind=True,
    name="gradellm.integrations.tasks.notify_submission_received",
    autoretry_for=(InterfaceError, OperationalError),
    retry_backoff=True,
    max_retries=3,
    ignore_result=True,
)
def notify_submission_received(
    self,
    tenant_id: str,
    submission_id: str,
    attempt: int,
    connection_ids: list[str] | None = None,
) -> None:
    from gradellm.integrations.registry import dispatch_connectors
    from gradellm.submissions.models import Submission

    submission = (
        Submission.objects.select_related("tenant", "assignment")
        .filter(
            pk=submission_id,
            tenant_id=tenant_id,
            tenant__is_active=True,
            assignment__tenant_id=tenant_id,
            attempt__gte=attempt,
        )
        .first()
    )
    if submission is None:
        return
    _, failed = dispatch_connectors(
        submission.tenant,
        event="submission.received",
        payload={
            "submission_id": str(submission.pk),
            "assignment_id": str(submission.assignment_id),
            "assignment": submission.assignment.slug,
            "attempt": attempt,
        },
        connection_ids=connection_ids,
    )
    if failed:
        raise self.retry(
            args=(tenant_id, submission_id, attempt, failed),
            countdown=10 * 2**self.request.retries,
            exc=TransientError(f"{len(failed)} submission notifications failed"),
        )


@shared_task(name="gradellm.integrations.tasks.poll_connection")
def poll_connection(connection_id: str) -> dict:
    from django.utils import timezone

    connection = (
        Connection.objects.filter(id=connection_id, is_active=True, tenant__is_active=True)
        .select_related("tenant")
        .first()
    )
    if connection is None:
        return {"connection": connection_id, "skipped": "connection is missing or inactive"}
    connector = connector_registry.try_get(connection.connector)
    if connector is None or not connector.is_source:
        return {"connection": connection_id, "skipped": "not a source connector"}

    poll_started_at = timezone.now()
    started = time.perf_counter()
    report = ImportReport()
    try:
        egress.guard_config(
            connection.config, credentials=connection.credentials, connector=connector.name
        )
        fetched, state = fetch_pending(connection, connector)
        process_fetched(connection, fetched, report=report)
        succeeded, detail = True, report.detail()
    except Exception as exc:
        logger.warning(
            "integration.poll_failed",
            connector=connection.connector,
            error_type=type(exc).__name__,
        )
        succeeded = False
        detail = scrub(f"{type(exc).__name__}: {exc}", connection)

    from gradellm.observability import metrics

    duration_s = time.perf_counter() - started
    metrics.connector_syncs.labels(
        connector=connection.connector, outcome="succeeded" if succeeded else "failed"
    ).inc()
    metrics.connector_sync_latency.labels(connector=connection.connector).observe(duration_s)

    SyncLog.objects.create(
        tenant=connection.tenant,
        connection=connection,
        direction="inbound",
        succeeded=succeeded,
        items=len(report.imported),
        detail=detail[:2000],
        duration_ms=int(duration_s * 1000),
    )
    connector_syncs.labels(connection.connector, "ok" if succeeded else "error").inc()
    Connection.objects.filter(pk=connection.pk).update(
        last_error=detail[:2000] if not succeeded else ""
    )
    if succeeded:
        from django.db.models import Q

        Connection.objects.filter(
            Q(last_synced_at__isnull=True) | Q(last_synced_at__lt=poll_started_at),
            pk=connection.pk,
            sync_state=connection.sync_state,
        ).update(last_synced_at=poll_started_at, sync_state=state)
    return {
        "connection": connection_id,
        "ingested": len(report.imported),
        "ok": succeeded,
        "unchanged": report.unchanged,
        "unmapped": report.unmapped,
        "grading_failed": report.grading_failed,
    }


@shared_task(name="gradellm.integrations.tasks.poll_all")
def poll_all() -> dict:
    connections = Connection.objects.filter(is_active=True, tenant__is_active=True)
    dispatched = 0
    for connection in connections:
        connector = connector_registry.try_get(connection.connector)
        if connector is None or not connector.is_source:
            continue
        if connector.supports_webhook and connection.config.get("use_webhook"):
            continue
        poll_connection.delay(str(connection.id))
        dispatched += 1
    return {"dispatched": dispatched}
