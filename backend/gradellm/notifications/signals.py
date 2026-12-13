from __future__ import annotations

from django.db.models.signals import post_save

_STATUS_FIELD = "status"


def connect() -> None:
    from gradellm.exports.models import ExportJob

    post_save.connect(
        _export_job_saved,
        sender=ExportJob,
        dispatch_uid="notifications.export_job_saved",
    )


def _export_job_saved(sender, instance, created, update_fields=None, **kwargs) -> None:
    if created:
        return
    if update_fields is not None and _STATUS_FIELD not in update_fields:
        return
    if instance.status not in (sender.Status.READY, sender.Status.FAILED):
        return

    from gradellm.notifications import emitters

    emitters.export_finished(instance)


__all__ = ["connect"]
