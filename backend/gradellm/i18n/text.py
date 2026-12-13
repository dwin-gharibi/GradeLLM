from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

ZWNJ = "‌"
_INVISIBLES = "​‍‎‏‪‫‬‭‮﻿"
_TATWEEL = "ـ"

_ARABIC_TO_PERSIAN = {
    "ي": "ی",
    "ى": "ی",
    "ې": "ی",
    "ك": "ک",
    "ڪ": "ک",
    "ة": "ه",
    "ؤ": "و",
    "إ": "ا",
    "أ": "ا",
    "آ": "ا",
}

_DIGIT_MAP = {
    **{chr(0x06F0 + i): str(i) for i in range(10)},
    **{chr(0x0660 + i): str(i) for i in range(10)},
}

_DIACRITICS = re.compile(r"[ً-ٰٟۖ-ۭ]")

_SENTENCE_END = re.compile(r"[.!?؟۔…]+[\s\n‌]|[.!?؟۔…]+$")

_WORD = re.compile(rf"[^\W\d_]+(?:[{ZWNJ}'’\-][^\W\d_]+)*", re.UNICODE)

_RTL_RANGES = (
    (0x0590, 0x05FF),
    (0x0600, 0x06FF),
    (0x0700, 0x074F),
    (0x0750, 0x077F),
    (0x08A0, 0x08FF),
    (0xFB50, 0xFDFF),
    (0xFE70, 0xFEFF),
)

_STOPWORD_HINTS: dict[str, frozenset[str]] = {
    "fa": frozenset(
        "و در به از که این را با است برای آن یک های می شود کرد بود هم تا او یا نیز اما".split()
    ),
    "ar": frozenset("في من على أن إلى عن هذا التي كان مع لا ما هو قد أو".split()),
    "en": frozenset(
        "the of and to in a is that for it with as was on are this be by or an".split()
    ),
    "fr": frozenset("le la les de des et un une est que dans pour qui pas sur".split()),
    "de": frozenset("der die das und ist von den mit für nicht eine auch im".split()),
    "es": frozenset("el la los las de que en un una es por para con no se".split()),
}


@dataclass(slots=True)
class TextProfile:
    language: str
    confidence: float
    is_rtl: bool
    rtl_ratio: float
    scripts: list[str]
    word_count: int
    sentence_count: int
    char_count: int
    is_mixed_script: bool


def normalize(
    text: str,
    *,
    unify_arabic: bool = True,
    unify_digits: bool = True,
    strip_diacritics: bool = True,
    collapse_whitespace: bool = True,
) -> str:
    if not text:
        return ""

    result = unicodedata.normalize("NFC", text)

    result = result.translate(str.maketrans("", "", _INVISIBLES + _TATWEEL))

    if unify_arabic:
        result = result.translate(str.maketrans(_ARABIC_TO_PERSIAN))
    if unify_digits:
        result = result.translate(str.maketrans(_DIGIT_MAP))
    if strip_diacritics:
        result = _DIACRITICS.sub("", result)

    if collapse_whitespace:
        result = re.sub(r"[ \t ]+", " ", result)
        result = re.sub(r"\n{3,}", "\n\n", result)
        result = "\n".join(line.strip() for line in result.split("\n"))

    return result.strip()


def normalize_for_comparison(text: str) -> str:
    result = normalize(text)
    result = result.casefold()
    result = re.sub(r"[^\w\s" + ZWNJ + r"]", " ", result, flags=re.UNICODE)
    return re.sub(r"\s+", " ", result).strip()


def words(text: str) -> list[str]:
    return _WORD.findall(normalize(text))


def sentences(text: str) -> list[str]:
    normalised = normalize(text)
    if not normalised:
        return []
    parts = _SENTENCE_END.split(normalised)
    return [part.strip() for part in parts if part and part.strip()]


def script_of(char: str) -> str:
    code = ord(char)
    for start, end in _RTL_RANGES:
        if start <= code <= end:
            return "hebrew" if start == 0x0590 else "arabic"
    if 0x0041 <= code <= 0x024F:
        return "latin"
    if 0x0400 <= code <= 0x04FF:
        return "cyrillic"
    if 0x4E00 <= code <= 0x9FFF:
        return "han"
    if 0x0900 <= code <= 0x097F:
        return "devanagari"
    return ""


def is_rtl(text: str, *, threshold: float = 0.25) -> bool:
    return rtl_ratio(text) >= threshold


def rtl_ratio(text: str) -> float:
    letters = [char for char in text if char.isalpha()]
    if not letters:
        return 0.0
    rtl = sum(1 for char in letters if script_of(char) in ("arabic", "hebrew"))
    return rtl / len(letters)


def detect_language(text: str) -> tuple[str, float]:
    normalised = normalize(text)
    if not normalised.strip():
        return "", 0.0

    tokens = [word.casefold() for word in words(normalised)]
    if not tokens:
        return "", 0.0

    ratio = rtl_ratio(normalised)
    sample = set(tokens[:600])

    if ratio >= 0.25:
        fa_hits = len(sample & _STOPWORD_HINTS["fa"])
        ar_hits = len(sample & _STOPWORD_HINTS["ar"])
        if any(char in normalised for char in "پچژگ"):
            fa_hits += 3
        if fa_hits == 0 and ar_hits == 0:
            return "fa", 0.4
        total = fa_hits + ar_hits
        return ("fa", fa_hits / total) if fa_hits >= ar_hits else ("ar", ar_hits / total)

    scores = {
        code: len(sample & hints)
        for code, hints in _STOPWORD_HINTS.items()
        if code not in ("fa", "ar")
    }
    best = max(scores, key=lambda code: scores[code])
    if scores[best] == 0:
        return "und", 0.0
    confidence = min(1.0, scores[best] / 8)
    return best, confidence


def profile(text: str) -> TextProfile:
    normalised = normalize(text)
    language, confidence = detect_language(normalised)
    ratio = rtl_ratio(normalised)
    scripts = sorted({script_of(char) for char in normalised if char.isalpha()} - {""})

    return TextProfile(
        language=language,
        confidence=round(confidence, 3),
        is_rtl=ratio >= 0.25,
        rtl_ratio=round(ratio, 4),
        scripts=scripts,
        word_count=len(words(normalised)),
        sentence_count=len(sentences(normalised)),
        char_count=len(normalised),
        is_mixed_script=len(scripts) > 1,
    )


def readability(text: str, *, language: str = "") -> dict:
    normalised = normalize(text)
    word_list = words(normalised)
    sentence_list = sentences(normalised)
    if not word_list or not sentence_list:
        return {"score": None, "grade": None, "language": language or "und"}

    language = language or detect_language(normalised)[0]
    avg_sentence = len(word_list) / len(sentence_list)
    avg_word_len = sum(len(word) for word in word_list) / len(word_list)

    if language in ("fa", "ar"):
        score = max(0.0, min(100.0, 120 - 3.0 * avg_sentence - 6.0 * avg_word_len))
        return {
            "score": round(score, 1),
            "grade": _grade_from_score(score),
            "language": language,
            "avg_sentence_length": round(avg_sentence, 2),
            "avg_word_length": round(avg_word_len, 2),
            "method": "persian-heuristic",
        }

    syllables = sum(_count_syllables_en(word) for word in word_list)
    score = 206.835 - 1.015 * avg_sentence - 84.6 * (syllables / len(word_list))
    score = max(0.0, min(100.0, score))
    return {
        "score": round(score, 1),
        "grade": _grade_from_score(score),
        "language": language,
        "avg_sentence_length": round(avg_sentence, 2),
        "avg_word_length": round(avg_word_len, 2),
        "method": "flesch-reading-ease",
    }


def _grade_from_score(score: float) -> str:
    if score >= 80:
        return "very easy"
    if score >= 60:
        return "easy"
    if score >= 45:
        return "moderate"
    if score >= 30:
        return "difficult"
    return "very difficult"


_VOWELS = "aeiouy"


def _count_syllables_en(word: str) -> int:
    word = word.lower().strip("'’-")
    if not word:
        return 0
    count = 0
    previous_was_vowel = False
    for char in word:
        is_vowel = char in _VOWELS
        if is_vowel and not previous_was_vowel:
            count += 1
        previous_was_vowel = is_vowel
    if word.endswith("e") and count > 1:
        count -= 1
    return max(1, count)


def fix_persian_spacing(text: str) -> list[dict]:
    issues: list[dict] = []
    normalised = normalize(text, collapse_whitespace=False)

    for match in re.finditer(r"\b(نمی|می) ([^\s]{2,})", normalised):
        issues.append(
            {
                "type": "space_instead_of_zwnj",
                "text": match.group(0),
                "suggestion": f"{match.group(1)}{ZWNJ}{match.group(2)}",
                "position": match.start(),
            }
        )

    for match in re.finditer(r"([^\s]{2,}) (ها|هایی|های)\b", normalised):
        issues.append(
            {
                "type": "space_instead_of_zwnj",
                "text": match.group(0),
                "suggestion": f"{match.group(1)}{ZWNJ}{match.group(2)}",
                "position": match.start(),
            }
        )

    for match in re.finditer(r"\s+([،؛؟!])", normalised):
        issues.append(
            {
                "type": "space_before_punctuation",
                "text": match.group(0),
                "suggestion": match.group(1),
                "position": match.start(),
            }
        )

    if re.search(r"[يك]", text):
        issues.append(
            {
                "type": "arabic_characters",
                "text": "ي / ك",
                "suggestion": "Use the Persian forms ی and ک.",
                "position": -1,
            }
        )

    if re.search(r"[٠-٩]", text):
        issues.append(
            {
                "type": "arabic_digits",
                "text": "٠-٩",
                "suggestion": "Use Persian digits ۰-۹ or ASCII digits consistently.",
                "position": -1,
            }
        )

    return issues
