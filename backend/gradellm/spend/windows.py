from __future__ import annotations

import datetime as dt

from django.db import models
from django.utils import timezone

EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.UTC)


class BudgetWindow(models.TextChoices):
    DAY = "day", "Day"
    WEEK = "week", "Week"
    MONTH = "month", "Month"
    TOTAL = "total", "Total"


ROLLING_WINDOWS: tuple[str, ...] = (BudgetWindow.DAY, BudgetWindow.WEEK, BudgetWindow.MONTH)


def window_start(window: str, at: dt.datetime | None = None) -> dt.datetime:
    moment = (at or timezone.now()).astimezone(dt.UTC)
    midnight = moment.replace(hour=0, minute=0, second=0, microsecond=0)

    if window == BudgetWindow.DAY:
        return midnight
    if window == BudgetWindow.WEEK:
        return midnight - dt.timedelta(days=midnight.weekday())
    if window == BudgetWindow.MONTH:
        return midnight.replace(day=1)
    if window == BudgetWindow.TOTAL:
        return EPOCH
    raise ValueError(f"unknown budget window: {window!r}")


def window_end(window: str, at: dt.datetime | None = None) -> dt.datetime | None:
    start = window_start(window, at)

    if window == BudgetWindow.DAY:
        return start + dt.timedelta(days=1)
    if window == BudgetWindow.WEEK:
        return start + dt.timedelta(days=7)
    if window == BudgetWindow.MONTH:
        return (start + dt.timedelta(days=32)).replace(day=1)
    return None


def window_bounds(
    window: str, at: dt.datetime | None = None
) -> tuple[dt.datetime, dt.datetime]:
    start = window_start(window, at)
    return start, window_end(window, at) or (at or timezone.now())


def elapsed_share(window: str, at: dt.datetime | None = None) -> float:
    moment = at or timezone.now()
    end = window_end(window, moment)
    if end is None:
        return 1.0
    start = window_start(window, moment)
    span = (end - start).total_seconds()
    return max(0.0, min(1.0, (moment - start).total_seconds() / span)) if span > 0 else 1.0
