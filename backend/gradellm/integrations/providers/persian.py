from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from gradellm.i18n.text import normalize

TEHRAN = ZoneInfo("Asia/Tehran")

_GREGORIAN_MONTH_STARTS = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)

JALALI_MONTHS = (
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
)

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

_JALALI = re.compile(
    r"^(?P<year>1[0-9]{3})[-/.](?P<month>[01]?[0-9])[-/.](?P<day>[0-3]?[0-9])"
    r"(?:[ T](?P<hour>[0-2]?[0-9]):(?P<minute>[0-5][0-9])(?::(?P<second>[0-5][0-9]))?)?"
    r"\s*(?:Z|[+-][0-9]{2}:?[0-9]{2})?$"
)


def is_gregorian_leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def is_jalali_leap(year: int) -> bool:
    return jalali_to_gregorian(year + 1, 1, 1) - jalali_to_gregorian(year, 1, 1) == timedelta(
        days=366
    )


def gregorian_to_jalali(value: date) -> tuple[int, int, int]:
    gy, gm, gd = value.year, value.month, value.day
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621

    leap_reference = gy + 1 if gm > 2 else gy
    days = (
        365 * gy
        + (leap_reference + 3) // 4
        - (leap_reference + 99) // 100
        + (leap_reference + 399) // 400
        - 80
        + gd
        + _GREGORIAN_MONTH_STARTS[gm - 1]
    )

    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365

    if days < 186:
        return jy, 1 + days // 31, 1 + days % 31
    return jy, 7 + (days - 186) // 30, 1 + (days - 186) % 30


def jalali_to_gregorian(jy: int, jm: int, jd: int) -> date:
    if not 1 <= jm <= 12:
        raise ValueError(f"jalali month out of range: {jm}")

    if jy > 979:
        gy = 1600
        jy -= 979
    else:
        gy = 621

    days = (
        365 * jy
        + (jy // 33) * 8
        + (jy % 33 + 3) // 4
        + 78
        + jd
        + ((jm - 1) * 31 if jm < 7 else (jm - 7) * 30 + 186)
    )

    gy += 400 * (days // 146097)
    days %= 146097
    if days > 36524:
        days -= 1
        gy += 100 * (days // 36524)
        days %= 36524
        if days >= 365:
            days += 1
    gy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        gy += (days - 1) // 365
        days = (days - 1) % 365

    gd = days + 1
    month_lengths = [
        31,
        29 if is_gregorian_leap(gy) else 28,
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ]
    for gm, length in enumerate(month_lengths, start=1):
        if gd <= length:
            return date(gy, gm, gd)
        gd -= length
    raise ValueError(f"jalali date out of range: {jy}/{jm}/{jd}")


def parse_datetime(value: object) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=TEHRAN)
    if isinstance(value, int | float):
        return datetime.fromtimestamp(float(value), tz=TEHRAN)

    text = normalize(str(value)).strip()
    if not text:
        return None

    match = _JALALI.match(text)
    if match:
        parts = match.groupdict()
        gregorian = jalali_to_gregorian(
            int(parts["year"]), int(parts["month"]), int(parts["day"])
        )
        return datetime(
            gregorian.year,
            gregorian.month,
            gregorian.day,
            int(parts["hour"] or 0),
            int(parts["minute"] or 0),
            int(parts["second"] or 0),
            tzinfo=TEHRAN,
        )

    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=TEHRAN)


def to_persian_digits(text: str) -> str:
    return text.translate(_PERSIAN_DIGITS)


def format_jalali(value: datetime, *, persian_digits: bool = True) -> str:
    local = value.astimezone(TEHRAN)
    jy, jm, jd = gregorian_to_jalali(local.date())
    rendered = f"{jd} {JALALI_MONTHS[jm - 1]} {jy}، ساعت {local:%H:%M}"
    return to_persian_digits(rendered) if persian_digits else rendered


__all__ = [
    "JALALI_MONTHS",
    "TEHRAN",
    "format_jalali",
    "gregorian_to_jalali",
    "is_gregorian_leap",
    "is_jalali_leap",
    "jalali_to_gregorian",
    "parse_datetime",
    "to_persian_digits",
]
