from __future__ import annotations

import structlog
from celery import shared_task

from gradellm.exports.models import ExportJob

logger = structlog.get_logger(__name__)


@shared_task(name="gradellm.exports.tasks.build_export_archive")
def build_export_archive(job_id: str) -> dict:
    from gradellm.exports.services import run_export_job

    job = ExportJob.objects.select_related("tenant", "assignment").get(id=job_id)

    if job.status == ExportJob.Status.READY and job.storage_key:
        logger.info("export.already_built", job_id=job_id)
        return {"job": job_id, "status": job.status, "skipped": True}

    run_export_job(job)
    return {
        "job": job_id,
        "status": job.status,
        "entries": len(job.contents or []),
        "bytes": job.size_bytes,
        "runs": job.item_count,
    }


@shared_task(name="gradellm.exports.tasks.expire_export_archives")
def expire_export_archives() -> dict:
    from gradellm.exports.services import expire_jobs

    removed = expire_jobs()
    if removed:
        logger.info("export.archives_expired", removed=removed)
    return {"removed": removed}
