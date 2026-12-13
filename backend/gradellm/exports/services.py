from __future__ import annotations

import hashlib
import io
import json
import time
import zipfile

import structlog
from django.db import transaction
from django.utils import timezone

from gradellm.evaluation.locking import run_lock
from gradellm.evaluation.models import EvaluationRun
from gradellm.exports import metrics
from gradellm.exports.base import ExportResult, ExportScope, exporter_registry, exporters_for
from gradellm.exports.formats.lms import package_document
from gradellm.exports.models import DEFAULT_TTL_HOURS, ExportJob
from gradellm.exports.redaction import RedactionPolicy
from gradellm.exports.snapshot import cohort_snapshot, evidence_snapshot, run_snapshot

logger = structlog.get_logger(__name__)

DEFAULT_JOB_FORMATS = (
    "run.pdf",
    "run.html",
    "evidence.jsonl",
    "cohort.csv",
    "cohort.xlsx",
)

ZIP_TIMESTAMP = (1980, 1, 1, 0, 0, 0)


def available_exporters(scope: str | None = None) -> list[dict]:
    exporters = (
        exporters_for(scope)
        if scope
        else sorted(exporter_registry.all(), key=lambda item: item.name)
    )
    return [exporter.describe() for exporter in exporters]


def policy_for(tenant, *, redact: bool) -> RedactionPolicy:
    return RedactionPolicy.anonymous(tenant) if redact else RedactionPolicy.identifying()


def render(format_name: str, snapshot: dict) -> ExportResult:
    exporter = exporter_registry.get(format_name)
    started = time.perf_counter()
    try:
        result = exporter.export(snapshot)
    except Exception:
        metrics.exports_rendered.labels(format=format_name, outcome="error").inc()
        logger.exception("export.render_failed", format=format_name)
        raise
    elapsed = time.perf_counter() - started
    metrics.exports_rendered.labels(format=format_name, outcome="ok").inc()
    metrics.export_render_duration.labels(format=format_name).observe(elapsed)
    metrics.export_bytes.labels(format=format_name).inc(result.size_bytes)
    return result


def export_run(run, format_name: str, *, redact: bool = False) -> ExportResult:
    policy = policy_for(run.tenant, redact=redact)
    return render(format_name, run_snapshot(run, policy=policy))


def export_evidence(run, format_name: str, *, redact: bool = False) -> ExportResult:
    policy = policy_for(run.tenant, redact=redact)
    return render(format_name, evidence_snapshot(run, policy=policy))


def export_cohort(
    runs, format_name: str, *, redact: bool = False, title: str = ""
) -> ExportResult:
    runs = list(runs)
    tenant = runs[0].tenant if runs else None
    policy = policy_for(tenant, redact=redact)
    return render(format_name, cohort_snapshot(runs, policy=policy, title=title))


def export_package(
    runs, format_name: str, *, redact: bool = False, title: str = ""
) -> ExportResult:
    return render(format_name, package_snapshot(runs, redact=redact, title=title))


def package_snapshot(
    runs, *, redact: bool = False, title: str = "", document_format: str = "run.html"
) -> dict:
    runs = list(runs)
    tenant = runs[0].tenant if runs else None
    policy = policy_for(tenant, redact=redact)
    exporter = exporter_registry.get(document_format)

    documents = []
    language = "en"
    for run in runs:
        snapshot = run_snapshot(run, policy=policy)
        result = exporter.export(snapshot)
        language = snapshot["language"] or language
        documents.append(
            package_document(
                title=(
                    f"{snapshot['assignment']['title']} — "
                    f"{snapshot['learner']['display_name'] or snapshot['run']['id'][:8]}"
                ),
                text=result.data.decode("utf-8"),
                path=f"reports/{result.filename}",
                identity=str(run.id),
            )
        )

    assignment = runs[0].submission.assignment if runs else None
    return {
        "schema_version": "1.0",
        "scope": ExportScope.PACKAGE,
        "generated_at": timezone.now().isoformat(),
        "redacted": redact,
        "filename_stem": f"cartridge-{assignment.slug if assignment else 'cohort'}",
        "package_id": f"gradellm-{assignment.slug if assignment else 'cohort'}",
        "title": title or (assignment.title if assignment else "GradeLLM reports"),
        "language": language,
        "documents": documents,
    }


def runs_for_assignment(assignment, *, graded_only: bool = True, latest_only: bool = True):
    queryset = EvaluationRun.objects.filter(
        tenant_id=assignment.tenant_id,
        submission__tenant_id=assignment.tenant_id,
        submission__assignment=assignment,
    )
    if graded_only:
        queryset = queryset.filter(grade__isnull=False)
    queryset = queryset.select_related(
        "tenant", "rubric", "grade", "submission__learner", "submission__assignment"
    ).prefetch_related("criterion_scores__criterion")

    if not latest_only:
        return list(queryset.order_by("submission__learner__display_name", "-created_at"))

    newest: dict[str, EvaluationRun] = {}
    for run in queryset.order_by("-created_at", "-id"):
        newest.setdefault(str(run.submission_id), run)
    return sorted(
        newest.values(),
        key=lambda run: (
            (run.submission.learner.display_name if run.submission.learner else ""),
            str(run.id),
        ),
    )


def runs_for_job(job: ExportJob) -> list[EvaluationRun]:
    if job.run_ids:
        requested = {str(value) for value in job.run_ids}
        queryset = (
            EvaluationRun.objects.filter(
                tenant=job.tenant,
                submission__tenant=job.tenant,
                submission__assignment__tenant=job.tenant,
                id__in=requested,
            )
            .select_related(
                "tenant", "rubric", "grade", "submission__learner", "submission__assignment"
            )
            .prefetch_related("criterion_scores__criterion")
        )
        runs = list(queryset)
        if len(runs) != len(requested):
            raise ValueError("One or more requested runs are unavailable.")
        return runs
    if job.assignment_id:
        if job.assignment.tenant_id != job.tenant_id:
            raise ValueError("The assignment is unavailable in this workspace.")
        return runs_for_assignment(job.assignment)
    return []


def create_export_job(
    *,
    tenant,
    assignment=None,
    run_ids: list[str] | None = None,
    formats: list[str] | None = None,
    redact: bool = False,
    requested_by=None,
) -> ExportJob:
    chosen = list(dict.fromkeys(formats or DEFAULT_JOB_FORMATS))
    unknown = [name for name in chosen if name not in exporter_registry]
    if unknown:
        raise ValueError(
            f"unknown export format(s): {', '.join(sorted(unknown))}. "
            f"Available: {', '.join(exporter_registry.names())}"
        )
    if (assignment is not None) == bool(run_ids):
        raise ValueError("an export job needs either an assignment or a list of run ids")
    if assignment is not None and assignment.tenant_id != tenant.pk:
        raise ValueError("The assignment is unavailable in this workspace.")

    return ExportJob.objects.create(
        tenant=tenant,
        assignment=assignment,
        run_ids=[str(value) for value in (run_ids or [])],
        formats=chosen,
        redact=redact,
        requested_by=requested_by if getattr(requested_by, "pk", None) else None,
    )


def build_archive(job: ExportJob) -> tuple[bytes, list[dict]]:
    return _build_archive(job, runs_for_job(job))


def _build_archive(job: ExportJob, runs: list[EvaluationRun]) -> tuple[bytes, list[dict]]:
    policy = policy_for(job.tenant, redact=job.redact)
    run_formats = [name for name in job.formats if _scope_of(name) == ExportScope.RUN]
    evidence_formats = [name for name in job.formats if _scope_of(name) == ExportScope.EVIDENCE]
    cohort_formats = [name for name in job.formats if _scope_of(name) == ExportScope.COHORT]
    package_formats = [name for name in job.formats if _scope_of(name) == ExportScope.PACKAGE]

    buffer = io.BytesIO()
    entries: list[dict] = []

    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for run in runs:
            folder = _run_folder(run, policy)
            if run_formats:
                snapshot = run_snapshot(run, policy=policy)
                for name in run_formats:
                    result = render(name, snapshot)
                    entries.append(
                        _write(archive, f"{folder}/{result.filename}", result.data, name)
                    )
            if evidence_formats:
                snapshot = evidence_snapshot(run, policy=policy)
                for name in evidence_formats:
                    result = render(name, snapshot)
                    entries.append(
                        _write(archive, f"{folder}/{result.filename}", result.data, name)
                    )

        if cohort_formats and runs:
            snapshot = cohort_snapshot(runs, policy=policy)
            for name in cohort_formats:
                result = render(name, snapshot)
                prefix = "lms/" if name.startswith("lms.") else ""
                entries.append(_write(archive, f"{prefix}{result.filename}", result.data, name))

        if package_formats and runs:
            snapshot = package_snapshot(runs, redact=job.redact)
            for name in package_formats:
                result = render(name, snapshot)
                entries.append(_write(archive, f"lms/{result.filename}", result.data, name))

        manifest = json.dumps(
            {
                "schema_version": "1.0",
                "job": str(job.id),
                "tenant": job.tenant.slug,
                "assignment": job.assignment.slug if job.assignment else "",
                "generated_at": timezone.now().isoformat(),
                "redacted": job.redact,
                "formats": list(job.formats),
                "runs": [str(run.id) for run in runs],
                "entries": entries,
            },
            ensure_ascii=False,
            indent=2,
        ).encode("utf-8")
        _write(archive, "manifest.json", manifest, "manifest")

    return buffer.getvalue(), entries


def run_export_job(job: ExportJob, *, ttl_hours: int = DEFAULT_TTL_HOURS) -> ExportJob:
    with run_lock(job.pk):
        job.refresh_from_db()
        if job.status in {ExportJob.Status.READY, ExportJob.Status.EXPIRED}:
            return job
        return _build_claimed_export(job, ttl_hours=ttl_hours)


def _build_claimed_export(job: ExportJob, *, ttl_hours: int) -> ExportJob:
    ExportJob.objects.filter(pk=job.pk).update(
        status=ExportJob.Status.RUNNING, started_at=timezone.now(), finished_at=None, error=""
    )
    job.refresh_from_db()

    stage = "build"
    try:
        runs = runs_for_job(job)
        data, entries = _build_archive(job, runs)
        job.item_count = len(runs)
        job.contents = entries
        stage = "store"
        job.store_archive(data, ttl_hours=ttl_hours)
    except Exception as exc:
        job.refresh_from_db()
        job.status = ExportJob.Status.FAILED
        job.error = f"Could not {stage} the export archive."
        job.finished_at = timezone.now()
        job.save(update_fields=["status", "error", "finished_at", "updated_at"])
        metrics.export_jobs.labels(status="failed").inc()
        logger.error(
            "export.job_failed", job_id=str(job.id), stage=stage, error=type(exc).__name__
        )
        return job

    metrics.export_jobs.labels(status="ready").inc()
    logger.info(
        "export.job_ready",
        job_id=str(job.id),
        entries=len(entries),
        bytes=job.size_bytes,
        runs=job.item_count,
    )
    return job


@transaction.atomic
def expire_jobs(*, now=None) -> int:
    now = now or timezone.now()
    stale = ExportJob.objects.filter(
        status=ExportJob.Status.READY, expires_at__lte=now
    ).select_related("tenant")
    removed = 0
    for job in stale:
        if job.delete_archive():
            removed += 1
    if removed:
        metrics.export_jobs.labels(status="expired").inc(removed)
    return removed


def _scope_of(format_name: str) -> str:
    return exporter_registry.get(format_name).scope


def _run_folder(run, policy: RedactionPolicy) -> str:
    learner = run.submission.learner
    if policy.anonymise:
        label = policy.pseudonym(learner.id) if learner else "anonymous"
    else:
        label = (learner.display_name if learner else "anonymous") or "anonymous"
    safe = "".join(char if char.isalnum() or char in "-_" else "-" for char in label).strip("-")
    return f"runs/{safe or 'learner'}-{str(run.id)[:8]}"


def _write(archive: zipfile.ZipFile, path: str, data: bytes, exporter: str) -> dict:
    info = zipfile.ZipInfo(path, date_time=ZIP_TIMESTAMP)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    archive.writestr(info, data)
    return {
        "path": path,
        "exporter": exporter,
        "size_bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
