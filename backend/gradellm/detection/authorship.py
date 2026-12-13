from __future__ import annotations

import re
import statistics
from dataclasses import dataclass, field

_SENTENCE = re.compile(r"[.!?]+[\s\n]|\n\n+")
_WORD = re.compile(r"[A-Za-z؀-ۿ']+")

_ASSISTANT_TELLS = (
    (r"\bas an ai\b", 1.0, "speaks as an assistant"),
    (r"\bi (?:cannot|can't|won't) (?:provide|assist|help)\b", 1.0, "refuses as an assistant"),
    (r"\b(?:certainly|sure)[!,]\s+(?:here|i)\b", 0.8, "opens with an assistant's flourish"),
    (r"\bi hope (?:this|that) helps\b", 0.8, "closes with an assistant's sign-off"),
    (
        r"\bhere'?s? (?:a |the )?(?:breakdown|summary|overview) of\b",
        0.6,
        "narrates its own answer",
    ),
    (r"\blet'?s dive in\b", 0.6, "an assistant's preamble"),
    (
        r"\bit'?s (?:important|worth) (?:to note|noting)\b",
        0.4,
        "a hedging phrase models favour",
    ),
    (r"\bin (?:summary|conclusion),", 0.3, "a summary marker models favour"),
    (r"\b(?:delve|delving) into\b", 0.4, "vocabulary models favour"),
    (r"\ba testament to\b", 0.4, "vocabulary models favour"),
    (r"\brich tapestry\b", 0.5, "vocabulary models favour"),
    (r"\bnavigating the (?:complexities|landscape)\b", 0.4, "vocabulary models favour"),
)

_CODE_TELLS = (
    (r"^\s*#\s*Step \d+[:.]", 0.5, "numbered step comments over every block"),
    (
        r"^\s*#\s*(?:Import|Define|Initialize|Return) (?:the|a) \w+",
        0.4,
        "comments restating the line below",
    ),
    (r"[\U0001F300-\U0001FAFF]", 0.3, "emoji in source comments"),
)

_WATERMARK = re.compile(r"[\u200b\u200c\u2060\ufeff]{2,}")
_EM_DASH = re.compile(r"\u2014")
_SMART_QUOTE = re.compile(r"[\u2018\u2019\u201c\u201d]")
_HEADING = re.compile(r"^\s{0,3}#{1,4}\s+\S|^\s*\*\*[^*\n]{3,60}\*\*\s*:?\s*$", re.M)
_BULLET = re.compile(r"^\s*[-*\u2022]\s+\S", re.M)
_TRIAD = re.compile(
    r"\b[\w'-]+(?:\s+[\w'-]+){0,2},\s+[\w'-]+(?:\s+[\w'-]+){0,2},\s+and\s+[\w'-]+"
)

_DOCSTRING = re.compile("\"{3}|'{3}")
_DEF = re.compile(r"^\s*(?:def|class|function|public|private|func|fn)\s+\w+", re.M)

_HUMAN_TELLS = (
    (r"\bTODO\b|\bFIXME\b|\bXXX\b|\bHACK\b", "unfinished notes left in place"),
    (r"^\s*#\s*(?:print|debug|old|was)\b", "commented-out working notes"),
    (r"\?\?\?|!!!|\bwtf\b|\bugh\b", "an aside nobody writes for a marker"),
)


@dataclass
class Signal:
    key: str
    weight: float
    detail: str
    where: list[int] = field(default_factory=list)


@dataclass
class Report:
    score: float
    signals: list[Signal]
    sampled_words: int

    @property
    def as_dict(self) -> dict:
        return {
            "score": round(self.score, 3),
            "words": self.sampled_words,
            "signals": [
                {
                    "key": s.key,
                    "weight": round(s.weight, 2),
                    "detail": s.detail,
                    "lines": s.where[:20],
                }
                for s in self.signals
            ],
        }


def _lines_of(text: str, pattern: re.Pattern) -> list[int]:
    return [text.count("\n", 0, m.start()) + 1 for m in pattern.finditer(text)][:20]


def _burstiness(text: str) -> float | None:
    sentences = [s.strip() for s in _SENTENCE.split(text) if len(s.strip()) > 20]
    if len(sentences) < 8:
        return None
    lengths = [len(_WORD.findall(s)) for s in sentences]
    usable = [n for n in lengths if n]
    if len(usable) < 8:
        return None
    mean = statistics.fmean(usable)
    if mean <= 0:
        return None
    return statistics.pstdev(usable) / mean


def inspect(text: str, *, is_code: bool = False) -> Report:
    signals: list[Signal] = []
    words = len(_WORD.findall(text))

    tells = _CODE_TELLS if is_code else ()
    for source, weight, detail in _ASSISTANT_TELLS + tells:
        pattern = re.compile(source, re.IGNORECASE | re.MULTILINE)
        found = _lines_of(text, pattern)
        if found:
            signals.append(Signal(key=source, weight=weight, detail=detail, where=found))

    variation = _burstiness(text)
    if variation is not None and variation < 0.35:
        signals.append(
            Signal(
                key="uniform_sentence_length",
                weight=0.6,
                detail=(
                    f"sentence lengths vary by only {variation:.0%} of their mean; "
                    "writing done in one pass by a person varies more"
                ),
            )
        )

    if _WATERMARK.search(text):
        signals.append(
            Signal(
                key="invisible_run",
                weight=0.7,
                detail="a run of zero-width characters, which some generators leave behind",
                where=_lines_of(text, _WATERMARK),
            )
        )

    if words >= 120:
        dashes = len(_EM_DASH.findall(text))
        if dashes / max(words, 1) > 0.006:
            signals.append(
                Signal(
                    key="em_dash_density",
                    weight=0.35,
                    detail=f"{dashes} em dashes in {words} words, well above ordinary prose",
                )
            )
        if _SMART_QUOTE.search(text) and not is_code:
            signals.append(
                Signal(
                    key="typographic_quotes",
                    weight=0.2,
                    detail="curly quotes throughout, which few people type by hand",
                )
            )

        triads = len(_TRIAD.findall(text))
        if triads >= 3:
            signals.append(
                Signal(
                    key="rule_of_three",
                    weight=0.4,
                    detail=f"{triads} three-part lists, a cadence models fall into",
                )
            )

        headings = len(_HEADING.findall(text))
        bullets = len(_BULLET.findall(text))
        if headings >= 3 and bullets >= 6 and not is_code:
            signals.append(
                Signal(
                    key="uniform_structure",
                    weight=0.35,
                    detail=(
                        f"{headings} headings over {bullets} bullets in "
                        f"{words} words - the shape of an answer, not of notes"
                    ),
                )
            )

    if is_code:
        definitions = len(_DEF.findall(text))
        docstrings = len(_DOCSTRING.findall(text)) // 2
        if definitions >= 4 and docstrings >= definitions:
            signals.append(
                Signal(
                    key="every_definition_documented",
                    weight=0.4,
                    detail=(
                        f"{docstrings} docstrings across {definitions} definitions, "
                        "with none left undone"
                    ),
                )
            )

    human = 0.0
    for source, detail in _HUMAN_TELLS:
        if re.search(source, text, re.IGNORECASE | re.MULTILINE):
            human += 0.35
            signals.append(Signal(key=f"human:{source}", weight=-0.35, detail=detail))

    raw = sum(s.weight for s in signals if s.weight > 0)
    score = max(0.0, min(1.0, raw / 2.0 - human))
    return Report(score=score, signals=signals, sampled_words=words)


__all__ = ["Report", "Signal", "inspect"]
