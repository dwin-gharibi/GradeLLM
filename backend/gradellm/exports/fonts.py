from __future__ import annotations

import threading
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont, TTFontFile

FONT_DIR = Path(__file__).resolve().parent / "fonts"

REGULAR_NAME = "GradeLLMSans"
BOLD_NAME = "GradeLLMSans-Bold"

DEFAULT_REGULAR = FONT_DIR / "Vazirmatn-Regular.ttf"
DEFAULT_BOLD = FONT_DIR / "Vazirmatn-Bold.ttf"

_LOCK = threading.RLock()
_REGISTERED = False


def font_paths() -> tuple[Path, Path]:
    config = getattr(settings, "GRADELLM", {})
    regular = Path(config.get("EXPORT_PDF_FONT") or DEFAULT_REGULAR)
    bold = Path(config.get("EXPORT_PDF_FONT_BOLD") or DEFAULT_BOLD)
    if not regular.exists():
        regular = DEFAULT_REGULAR
    if not bold.exists():
        bold = regular
    return regular, bold


def register_fonts() -> tuple[str, str]:
    global _REGISTERED
    with _LOCK:
        if not _REGISTERED:
            regular, bold = font_paths()
            pdfmetrics.registerFont(TTFont(REGULAR_NAME, str(regular)))
            pdfmetrics.registerFont(TTFont(BOLD_NAME, str(bold)))
            pdfmetrics.registerFontFamily(
                REGULAR_NAME, normal=REGULAR_NAME, bold=BOLD_NAME, italic=REGULAR_NAME
            )
            _REGISTERED = True
    return REGULAR_NAME, BOLD_NAME


@lru_cache(maxsize=4)
def _coverage(path: str) -> frozenset[int]:
    return frozenset(TTFontFile(path).charToGlyph)


def covered_codepoints() -> frozenset[int]:
    regular, _ = font_paths()
    return _coverage(str(regular))


def sanitise(text: str) -> str:
    if not text:
        return ""
    covered = covered_codepoints()
    if all(ord(char) in covered for char in text):
        return text
    marker = "�" if 0xFFFD in covered else "?"
    return "".join(char if ord(char) in covered else marker for char in text)
