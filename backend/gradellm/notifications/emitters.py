from __future__ import annotations

from gradellm.notifications import events, services


def run_finished(run) -> None:
    from django.db import transaction

    from gradellm.core.enums import RunStatus

    submission = run.submission
    assignment = submission.assignment
    status = run.status

    if status == RunStatus.NEEDS_REVIEW:
        event_type = events.RUN_NEEDS_REVIEW
        title = f"A grade for {assignment.title} is waiting for review"
        grade = getattr(run, "grade", None)
        body = _review_body(grade)
        target_path = f"/review?run={run.id}"
    elif status == RunStatus.FAILED:
        event_type = events.RUN_FAILED
        title = f"An evaluation for {assignment.title} failed"
        body = (run.error or "").strip().splitlines()[0][:500] if run.error else ""
        target_path = f"/runs?assignment={assignment.id}&status=failed"
    elif status == RunStatus.COMPLETED:
        event_type = events.RUN_COMPLETED
        title = f"{assignment.title} finished grading"
        grade = getattr(run, "grade", None)
        body = f"{grade.total_points:.1f}/{grade.max_points:.0f}" if grade is not None else ""
        target_path = f"/runs/{run.id}"
    else:
        return

    payload = {
        "run_id": str(run.id),
        "submission_id": str(submission.id),
        "assignment_id": str(assignment.id),
        "assignment": assignment.slug,
        "status": status,
    }
    if event_type == events.RUN_COMPLETED:
        from gradellm.integrations.registry import notify_connectors

        transaction.on_commit(
            lambda: notify_connectors(run.tenant, event=event_type, payload=payload),
            robust=True,
        )
    services.emit(
        tenant=run.tenant,
        event_type=event_type,
        title=title,
        body=body,
        recipient=run.triggered_by,
        target=run,
        target_path=target_path,
        payload=payload,
        push_to_connectors=event_type not in {events.RUN_COMPLETED, events.RUN_NEEDS_REVIEW},
        group=f"{status}:{assignment.id}",
    )


def _review_body(grade) -> str:
    if grade is None:
        return ""
    reasons = ", ".join(grade.review_reasons or [])
    return f"confidence {grade.confidence:.2f}{': ' + reasons if reasons else ''}"[:500]


def export_finished(job) -> None:
    label = job.assignment.title if job.assignment else "cohort"
    ready = job.status == job.Status.READY

    services.emit(
        tenant=job.tenant,
        event_type=events.EXPORT_READY if ready else events.EXPORT_FAILED,
        title=(
            f"Your export of {label} is ready"
            if ready
            else f"Your export of {label} could not be built"
        ),
        body=(
            f"{job.item_count} run(s), {job.size_bytes} bytes"
            if ready
            else (job.error or "").strip()[:500]
        ),
        recipient=job.requested_by,
        target=job,
        target_path=f"/exports?job={job.id}",
        payload={
            "job_id": str(job.id),
            "formats": list(job.formats or []),
            "runs": job.item_count,
            "bytes": job.size_bytes,
        },
        group=str(job.id),
    )


def webhook_failing(connection, *, failures: int, window_minutes: int, reason: str) -> None:
    services.emit(
        tenant=connection.tenant,
        event_type=events.WEBHOOK_FAILING,
        title=f"Webhook deliveries from {connection.connector} keep failing",
        body=(
            f"{failures} deliveries failed in the last {window_minutes} minutes "
            f"on {connection.label}. Most recent: {reason}"[:500]
        ),
        target=connection,
        target_path=f"/integrations?connection={connection.id}",
        payload={
            "connection_id": str(connection.id),
            "connector": connection.connector,
            "failures": failures,
            "window_minutes": window_minutes,
        },
        group=str(connection.id),
    )


def spend_threshold_crossed(
    tenant, *, spent_usd: float, budget_usd: float, share: float
) -> None:
    from django.utils import timezone

    percent = int(round(share * 100))
    day = timezone.now().strftime("%Y-%m-%d")
    services.emit(
        tenant=tenant,
        event_type=events.SPEND_THRESHOLD,
        title=f"{percent}% of today's model budget is spent",
        body=(
            f"${spent_usd:.2f} of ${budget_usd:.2f} spent so far today. "
            "Runs are held rather than graded on cheaper evidence once the "
            "budget is exhausted."
        ),
        target=tenant,
        target_path="/settings",
        payload={
            "spent_usd": round(spent_usd, 4),
            "budget_usd": round(budget_usd, 4),
            "share": round(share, 4),
            "threshold": percent,
        },
        group=f"{percent}:{day}",
    )


def judge_unavailable(run, *, unavailable: list[str], using: list[str]) -> None:
    missing = ", ".join(sorted(unavailable))
    services.emit(
        tenant=run.tenant,
        event_type=events.JUDGE_UNAVAILABLE,
        title=f"Judge unavailable: {missing}",
        body=(
            f"Panels are running with {', '.join(using) or 'no judges'} instead. "
            "Grades produced meanwhile carry lower confidence."
        )[:500],
        target_path="/capabilities",
        payload={
            "unavailable": sorted(unavailable),
            "using": sorted(using),
            "run_id": str(run.id),
        },
        group=":".join(sorted(unavailable)),
    )


__all__ = [
    "export_finished",
    "judge_unavailable",
    "run_finished",
    "spend_threshold_crossed",
    "webhook_failing",
]
