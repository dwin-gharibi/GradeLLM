from __future__ import annotations

import unicodedata
from collections.abc import Callable

import arabic_reshaper
from bidi import get_display

_SHAPED_RANGES = (
    (0x0600, 0x06FF),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

_RESHAPER = arabic_reshaper.ArabicReshaper(
    configuration={
        "delete_harakat": False,
        "support_ligatures": True,
        "RIAL SIGN": False,
    }
)


def needs_shaping(text: str) -> bool:
    return any(start <= ord(char) <= end for char in text for start, end in _SHAPED_RANGES)


def resolve_direction(text: str, *, default_rtl: bool) -> bool:
    for char in text:
        direction = unicodedata.bidirectional(char)
        if direction == "L":
            return False
        if direction in ("R", "AL"):
            return True
    return default_rtl


def to_visual(text: str, *, base_rtl: bool) -> str:
    if not text:
        return ""
    shaped = _RESHAPER.reshape(text) if needs_shaping(text) else text
    if not (base_rtl or needs_shaping(text)):
        return shaped
    return get_display(shaped, base_dir="R" if base_rtl else "L")


def wrap_visual(
    text: str,
    *,
    measure: Callable[[str], float],
    max_width: float,
    base_rtl: bool,
) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            lines.append("")
            continue
        lines.extend(_wrap_paragraph(paragraph, measure, max_width, base_rtl))
    return lines


def _wrap_paragraph(
    paragraph: str, measure: Callable[[str], float], max_width: float, base_rtl: bool
) -> list[str]:
    words = paragraph.split()
    lines: list[str] = []
    current: list[str] = []

    for word in words:
        candidate = " ".join([*current, word])
        if current and measure(_shape_only(candidate, base_rtl)) > max_width:
            lines.append(to_visual(" ".join(current), base_rtl=base_rtl))
            current = [word]
            continue
        current.append(word)
        if measure(_shape_only(word, base_rtl)) > max_width and len(current) == 1:
            head, tail = _split_oversized(word, measure, max_width, base_rtl)
            lines.append(to_visual(head, base_rtl=base_rtl))
            current = [tail] if tail else []

    if current:
        lines.append(to_visual(" ".join(current), base_rtl=base_rtl))
    return lines or [""]


def _shape_only(text: str, base_rtl: bool) -> str:
    return _RESHAPER.reshape(text) if (base_rtl or needs_shaping(text)) else text


def _split_oversized(
    word: str, measure: Callable[[str], float], max_width: float, base_rtl: bool
) -> tuple[str, str]:
    for index in range(len(word) - 1, 0, -1):
        if measure(_shape_only(word[:index], base_rtl)) <= max_width:
            return word[:index], word[index:]
    return word[:1], word[1:]
