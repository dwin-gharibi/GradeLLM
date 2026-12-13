from __future__ import annotations

import unicodedata


def csv_text(value: str) -> str:
    for char in value:
        if char in "\t\r\n=+-@＝＋－＠":
            return "'" + value
        if not char.isspace() and unicodedata.category(char) not in {"Cc", "Cf"}:
            break
    return value
