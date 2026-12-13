from __future__ import annotations

import re
from dataclasses import dataclass

EMAIL = "email"
PHONE = "phone"
SSN = "us_ssn"
NATIONAL_ID = "ir_national_id"
CARD = "payment_card"

_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")

_PHONE_RE = re.compile(
    r"""
    (?<![\w+])
    (?:
        \+\d{1,3}[\s.-]?(?:\(\d{1,4}\)[\s.-]?)?\d{2,4}(?:[\s.-]?\d{2,4}){1,3}
      | \(\d{3}\)[\s.-]?\d{3}[\s.-]\d{4}
      | \d{3}[\s.-]\d{3}[\s.-]\d{4}
      | 09\d{2}[\s.-]?\d{3}[\s.-]?\d{4}
    )
    (?![\w])
    """,
    re.VERBOSE,
)

_SSN_RE = re.compile(r"(?<!\d)(\d{3})-(\d{2})-(\d{4})(?!\d)")

_NATIONAL_ID_RE = re.compile(r"(?<!\d)\d{3}[- ]?\d{6}[- ]?\d(?!\d)")

_CARD_RE = re.compile(r"(?<![\d-])(?:\d[ -]?){12,18}\d(?![\d-])")


@dataclass(frozen=True, slots=True)
class Detection:
    kind: str
    start: int
    end: int

    @property
    def length(self) -> int:
        return self.end - self.start


def luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def valid_ssn(area: str, group: str, serial: str) -> bool:
    if area in ("000", "666") or area.startswith("9"):
        return False
    return group != "00" and serial != "0000"


def valid_national_id(digits: str) -> bool:
    if len(digits) != 10 or len(set(digits)) == 1:
        return False
    total = sum(int(digit) * (10 - index) for index, digit in enumerate(digits[:9]))
    remainder = total % 11
    check = int(digits[9])
    return check == remainder if remainder < 2 else check == 11 - remainder


def detect(text: str) -> list[Detection]:
    found: list[Detection] = []

    for match in _EMAIL_RE.finditer(text):
        found.append(Detection(EMAIL, match.start(), match.end()))

    for match in _SSN_RE.finditer(text):
        if valid_ssn(*match.groups()):
            found.append(Detection(SSN, match.start(), match.end()))

    for match in _CARD_RE.finditer(text):
        digits = re.sub(r"[ -]", "", match.group())
        if 13 <= len(digits) <= 19 and luhn(digits):
            found.append(Detection(CARD, match.start(), match.end()))

    for match in _NATIONAL_ID_RE.finditer(text):
        digits = re.sub(r"[- ]", "", match.group())
        if valid_national_id(digits):
            found.append(Detection(NATIONAL_ID, match.start(), match.end()))

    for match in _PHONE_RE.finditer(text):
        found.append(Detection(PHONE, match.start(), match.end()))

    return _resolve_overlaps(found)


def _resolve_overlaps(detections: list[Detection]) -> list[Detection]:
    ordered = sorted(detections, key=lambda d: (d.start, -d.length))
    kept: list[Detection] = []
    for detection in ordered:
        if kept and detection.start < kept[-1].end:
            continue
        kept.append(detection)
    return kept


def redact(text: str, detections: list[Detection], template: str) -> str:
    if not detections:
        return text
    out: list[str] = []
    cursor = 0
    for detection in detections:
        out.append(text[cursor : detection.start])
        out.append(template.format(kind=detection.kind))
        cursor = detection.end
    out.append(text[cursor:])
    return "".join(out)


def counts(detections: list[Detection]) -> dict[str, int]:
    tally: dict[str, int] = {}
    for detection in detections:
        tally[detection.kind] = tally.get(detection.kind, 0) + 1
    return tally


__all__ = [
    "CARD",
    "EMAIL",
    "NATIONAL_ID",
    "PHONE",
    "SSN",
    "Detection",
    "counts",
    "detect",
    "luhn",
    "redact",
    "valid_national_id",
    "valid_ssn",
]
