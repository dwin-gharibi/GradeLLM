from __future__ import annotations

import os

from celery import Celery

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("gradellm")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

from gradellm.observability import worker as _worker_metrics  # noqa: E402

_worker_metrics.install()


@app.task(bind=True, ignore_result=True)
def debug_task(self) -> str:  # pragma: no cover
    return f"request: {self.request!r}"
