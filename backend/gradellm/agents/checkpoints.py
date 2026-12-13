from __future__ import annotations

from contextlib import contextmanager

import structlog
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import InMemorySaver

from gradellm.core.exceptions import ConfigurationError

logger = structlog.get_logger(__name__)

POSTGRES_PACKAGE = "langgraph-checkpoint-postgres"

KINDS = ("memory", "postgres", "none")


def build_checkpointer(kind: str | None = None) -> BaseCheckpointSaver | None:
    resolved = (kind or _config("AGENT_CHECKPOINTER", "memory") or "memory").strip().lower()

    if resolved in ("none", "off", "disabled"):
        return None
    if resolved == "memory":
        return InMemorySaver()
    if resolved == "postgres":
        return _postgres_checkpointer()

    raise ConfigurationError(
        f"unknown agent checkpointer {resolved!r}; supported: {', '.join(KINDS)}"
    )


@contextmanager
def open_checkpointer(kind: str | None = None):
    resolved = (kind or _config("AGENT_CHECKPOINTER", "memory") or "memory").strip().lower()
    saver = build_checkpointer(resolved)
    try:
        yield (
            saver,
            {
                "kind": resolved,
                "durable": resolved == "postgres",
                "available": True,
                "saver": type(saver).__name__ if saver is not None else None,
            },
        )
    finally:
        if resolved == "postgres":
            saver.conn.close()


def checkpointer_status(kind: str | None = None) -> dict:
    resolved = (kind or _config("AGENT_CHECKPOINTER", "memory") or "memory").strip().lower()
    try:
        with open_checkpointer(resolved) as (_, status):
            return status
    except ConfigurationError as exc:
        return {
            "kind": resolved,
            "durable": resolved == "postgres",
            "available": False,
            "reason": str(exc),
        }


def _postgres_checkpointer() -> BaseCheckpointSaver:
    dsn = _config("AGENT_CHECKPOINT_DSN", "") or ""
    if not dsn:
        raise ConfigurationError(
            "the postgres checkpointer needs GRADELLM['AGENT_CHECKPOINT_DSN'] "
            "(a postgresql:// connection string)"
        )
    try:
        from langgraph.checkpoint.postgres import PostgresSaver
    except ImportError as exc:
        raise ConfigurationError(
            f"the postgres checkpointer needs the {POSTGRES_PACKAGE} package, "
            "which is not installed here; install it or set "
            "GRADELLM['AGENT_CHECKPOINTER'] to 'memory'"
        ) from exc

    from psycopg import Connection, Error
    from psycopg.rows import dict_row

    try:
        conn = Connection.connect(
            dsn, autocommit=True, prepare_threshold=0, row_factory=dict_row
        )
        try:
            saver = PostgresSaver(conn)
            conn.execute("SELECT pg_advisory_lock(843210984)")
            saver.setup()
            conn.execute("SELECT pg_advisory_unlock(843210984)")
        except BaseException:
            conn.close()
            raise
    except Error as exc:
        raise ConfigurationError(
            "Could not initialize the PostgreSQL agent checkpoint store."
        ) from exc
    logger.info("agents.checkpointer.postgres_ready")
    return saver


def _config(key: str, default: object) -> object:
    from django.conf import settings

    return getattr(settings, "GRADELLM", {}).get(key, default)


__all__ = ["KINDS", "build_checkpointer", "checkpointer_status", "open_checkpointer"]
