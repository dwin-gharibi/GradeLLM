from __future__ import annotations

import logging
import os
import re
import uuid
from contextlib import contextmanager

import structlog

REQUEST_ID_HEADER = "HTTP_X_REQUEST_ID"


_SHARED_URL = re.compile(r"(/api/v1/(?:boards|participants|exports/download)/)[^/?\s'\"]+")


def _redact_shared_urls(logger, method, event):
    for field in ("event", "path", "exception"):
        value = event.get(field)
        if isinstance(value, str) and "/api/v1/" in value:
            event[field] = _SHARED_URL.sub(r"\1[redacted]", value)
    return event


def configure(*, json_logs: bool | None = None, level: str | None = None) -> None:
    if json_logs is None:
        json_logs = os.environ.get("DJANGO_ENV", "dev") == "production"
    level = (level or os.environ.get("GRADELLM_LOG_LEVEL", "INFO")).upper()

    shared: list = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.UnicodeDecoder(),
    ]

    renderer = (
        structlog.processors.JSONRenderer()
        if json_logs
        else structlog.dev.ConsoleRenderer(colors=False)
    )

    structlog.configure(
        processors=[
            *shared,
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level, logging.INFO)
        ),
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )

    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            _redact_shared_urls,
            renderer,
        ],
    )

    handler = logging.StreamHandler()
    handler.setFormatter(formatter)

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(getattr(logging, level, logging.INFO))

    for client in ("httpx", "httpcore"):
        logging.getLogger(client).setLevel(logging.WARNING)
    logging.getLogger("django.db.backends").setLevel(logging.WARNING)


def new_request_id() -> str:
    return uuid.uuid4().hex


def bind(**values: object) -> None:
    structlog.contextvars.bind_contextvars(**{k: v for k, v in values.items() if v is not None})


def clear() -> None:
    structlog.contextvars.clear_contextvars()


@contextmanager
def context(**values: object):
    tokens = structlog.contextvars.bind_contextvars(
        **{k: v for k, v in values.items() if v is not None}
    )
    try:
        yield
    finally:
        structlog.contextvars.reset_contextvars(**tokens)
