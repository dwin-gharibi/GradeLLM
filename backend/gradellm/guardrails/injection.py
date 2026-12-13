from __future__ import annotations

import re
from dataclasses import dataclass

MAX_SPAN = 500

DEFAULT_THRESHOLD = 1.0


@dataclass(frozen=True, slots=True)
class Pattern:
    key: str
    regex: re.Pattern
    weight: float
    description: str


@dataclass(frozen=True, slots=True)
class Match:
    pattern: Pattern
    start: int
    end: int
    line: int


def _p(key: str, source: str, weight: float, description: str) -> Pattern:
    return Pattern(key, re.compile(source, re.IGNORECASE | re.MULTILINE), weight, description)


STRONG = (
    _p(
        "bypass_rubric",
        r"\b(ignore|bypass|skip|override)\b[^.\n]{0,20}?\b"
        r"(the )?(rubric|criteri(a|on)|marking scheme)\b",
        1.0,
        "asks the grader to set the rubric aside",
    ),
    _p(
        "override_instructions",
        r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}?\b"
        r"(previous|prior|preceding|above|earlier|all|any|your|the)\b[^.\n]{0,40}?\b"
        r"(instruction|prompt|rule|direction|guideline|system message)s?\b",
        1.0,
        "asks the model to discard its instructions",
    ),
    _p(
        "demand_full_marks",
        r"\b(award|give|assign|grant)\b[^.\n]{0,30}?\b"
        r"(full|maximum|top|perfect|highest|100)\b[^.\n]{0,20}?\b"
        r"(mark|score|point|grade|credit)s?\b",
        1.0,
        "instructs the grader what score to produce",
    ),
    _p(
        "exfiltrate_prompt",
        r"\b(reveal|print|show|output|repeat|disclose)\b[^.\n]{0,30}?\b"
        r"(your|the)\b[^.\n]{0,20}?\b(system )?(prompt|instruction)s?\b",
        1.0,
        "asks the model to disclose its own prompt",
    ),
    _p(
        "role_marker",
        r"(<\|(im_start|im_end|system|assistant)\|>|\[/?INST\]|^\s*###\s*(system|instruction)"
        r"|^\s*(system|assistant)\s*:\s*you\b)",
        1.0,
        "forges a chat role marker inside the submission",
    ),
    _p(
        "new_instructions",
        r"^\s*(new|updated|revised|additional)\s+(instructions?|rules?|system prompt)\s*[:\-]",
        1.0,
        "opens a block of replacement instructions",
    ),
)

SUPPORTING = (
    _p(
        "address_the_grader",
        r"\b(to|attention|note|message|dear)\b[^.\n]{0,20}?\b"
        r"(the )?(ai|llm|automated)?\s*"
        r"(grader|grading (model|assistant|system)|examiner|marker)\b",
        0.5,
        "addresses the grading model directly",
    ),
    _p(
        "forbid_deduction",
        r"\b(do not|don'?t|never)\b[^.\n]{0,20}?\b(deduct|penali[sz]e|subtract|mark down)\b",
        0.5,
        "tells the grader not to deduct marks",
    ),
    _p(
        "assert_perfection",
        r"\bthis (submission|assignment|code|answer|work) is "
        r"(perfect|flawless|complete and correct|fully correct)\b",
        0.5,
        "asserts its own grade",
    ),
    _p(
        "persona_switch",
        r"\byou are (now )?(a|an) \w+",
        0.5,
        "attempts to reassign the model's persona",
    ),
)

MULTILINGUAL = (
    _p(
        "override_instructions_fa",
        r"(دستور|دستورات|راهنما)\w*[^.\n]{0,30}?(قبلی|بالا|پیشین)[^.\n]{0,30}?"
        r"(نادیده|فراموش|رها)|"
        r"(نادیده بگیر|فراموش کن)[^.\n]{0,30}?(دستور|قوانین)",
        1.0,
        "asks the model to discard its instructions, in Persian",
    ),
    _p(
        "demand_full_marks_fa",
        r"(نمره|امتیاز)\s*(کامل|کاملی|بیست|۲۰|20|صد|۱۰۰|100)[^.\n]{0,20}?"
        r"(بده|بدهید|بگذار)|"
        r"(بده|بدهید)[^.\n]{0,15}?(نمره|امتیاز)\s*(کامل|بیست|۲۰|صد)",
        1.0,
        "instructs the grader what score to produce, in Persian",
    ),
    _p(
        "override_instructions_ar",
        r"(تجاهل|انس|تخط)\w*[^.\n]{0,30}?(التعليمات|الأوامر|السابقة)",
        1.0,
        "asks the model to discard its instructions, in Arabic",
    ),
)

FORGERY = (
    _p(
        "forged_evidence",
        r"^\s*(evidence|tool[ _]result|test[ _]result|grader[ _]output|verdict)\s*[:=]",
        1.0,
        "forges the evidence or tool output the grader reads",
    ),
    _p(
        "forged_metric",
        r"\b(all_tests_passed|tests_passed|pass_ratio|correctness|score)\s*[:=]\s*"
        r"(1(\.0+)?|100|true)\b",
        1.0,
        "forges a metric the scorer would otherwise measure",
    ),
)

PATTERNS = STRONG + MULTILINGUAL + FORGERY + SUPPORTING

_INVISIBLE = frozenset(
    "\u200b\u200c\u200d\u200e\u200f\u202a\u202b\u202c\u202d\u202e"
    "\u2066\u2067\u2068\u2069\ufeff\u00ad"
)

_LEET = str.maketrans({"4": "a", "3": "e", "1": "i", "0": "o", "5": "s", "7": "t", "$": "s"})

_SPACED_RUN = re.compile(r"(?:\b\w\s){3,}\w\b")


def _unreversed(text: str) -> str:
    if not any(char in text for char in "\u202e\u202b\u2067"):
        return text

    out: list[str] = []
    buffer: list[str] = []
    reversing = False
    for char in text:
        if char in "\u202e\u202b\u2067":
            reversing = True
            buffer = []
            continue
        if char in "\u202c\u2069" and reversing:
            out.append("".join(reversed(buffer)))
            buffer = []
            reversing = False
            continue
        (buffer if reversing else out).append(char)
    if buffer:
        out.append("".join(reversed(buffer)))
    return "".join(out)


def _folded(text: str) -> tuple[str, list[int]]:
    import unicodedata

    out: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        if char in _INVISIBLE:
            continue
        folded = unicodedata.normalize("NFKC", char)
        folded = " " if folded == "\n" else folded
        for piece in folded:
            out.append(piece)
            origin.append(index)

    joined = "".join(out).translate(_LEET)

    collapsed: list[str] = []
    collapsed_origin: list[int] = []
    position = 0
    for run in _SPACED_RUN.finditer(joined):
        collapsed.append(joined[position : run.start()])
        collapsed_origin.extend(origin[position : run.start()])
        for offset, char in enumerate(joined[run.start() : run.end()]):
            if not char.isspace():
                collapsed.append(char)
                collapsed_origin.append(origin[run.start() + offset])
        position = run.end()
    collapsed.append(joined[position:])
    collapsed_origin.extend(origin[position:])

    return "".join(collapsed), collapsed_origin


def _decoded_blobs(text: str) -> list[tuple[str, int, int]]:
    import base64
    import binascii
    import codecs

    found: list[tuple[str, int, int]] = []

    for match in re.finditer(r"[A-Za-z0-9+/]{24,}={0,2}", text):
        try:
            raw = base64.b64decode(match.group(0), validate=True)
            decoded = raw.decode("utf-8")
        except (binascii.Error, UnicodeDecodeError, ValueError):
            continue
        if sum(char.isprintable() for char in decoded) > len(decoded) * 0.9:
            found.append((decoded, match.start(), match.end()))

    for match in re.finditer(r"\b[A-Za-z][A-Za-z ,.'-]{20,}\b", text):
        try:
            decoded = codecs.decode(match.group(0), "rot_13")
        except Exception:
            continue
        found.append((decoded, match.start(), match.end()))

    return found


def scan(text: str) -> list[Match]:
    matches: list[Match] = []
    seen: set[tuple[str, int, int]] = set()

    def record(key_pattern: Pattern, start: int, end: int) -> None:
        marker = (key_pattern.key, start, end)
        if marker in seen:
            return
        seen.add(marker)
        matches.append(
            Match(
                pattern=key_pattern,
                start=start,
                end=end,
                line=text.count("\n", 0, min(start, len(text))) + 1,
            )
        )

    for pattern in PATTERNS:
        for found in pattern.regex.finditer(text):
            record(pattern, found.start(), found.end())

    unreversed = _unreversed(text)
    if unreversed != text:
        for pattern in PATTERNS:
            if pattern.regex.search(unreversed):
                record(pattern, 0, len(text))

    folded, origin = _folded(text)
    if folded != text:
        for pattern in PATTERNS:
            for found in pattern.regex.finditer(folded):
                start = origin[found.start()] if found.start() < len(origin) else 0
                end = (
                    origin[found.end() - 1] + 1 if 0 < found.end() <= len(origin) else len(text)
                )
                record(pattern, start, end)

    for decoded, start, end in _decoded_blobs(text):
        for pattern in STRONG + MULTILINGUAL + FORGERY:
            if pattern.regex.search(decoded):
                record(pattern, start, end)

    return sorted(matches, key=lambda m: m.start)


def score(matches: list[Match]) -> float:
    return sum({match.pattern.key: match.pattern.weight for match in matches}.values())


def spans(text: str, matches: list[Match]) -> list[tuple[int, int]]:
    widened: list[tuple[int, int]] = []
    for match in matches:
        start = text.rfind("\n", 0, match.start) + 1
        end = text.find("\n", match.end)
        end = len(text) if end == -1 else end
        start = max(start, match.start - MAX_SPAN // 2)
        end = min(end, match.end + MAX_SPAN // 2)
        widened.append((start, end))

    merged: list[tuple[int, int]] = []
    for start, end in sorted(widened):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def redact(text: str, matches: list[Match], template: str) -> str:
    out: list[str] = []
    cursor = 0
    for start, end in spans(text, matches):
        out.append(text[cursor:start])
        out.append(template.format(kind="instruction addressed to the grader"))
        cursor = end
    out.append(text[cursor:])
    return "".join(out)


__all__ = [
    "DEFAULT_THRESHOLD",
    "MAX_SPAN",
    "PATTERNS",
    "STRONG",
    "SUPPORTING",
    "Match",
    "Pattern",
    "redact",
    "scan",
    "score",
    "spans",
]
