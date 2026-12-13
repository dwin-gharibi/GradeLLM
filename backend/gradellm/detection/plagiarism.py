from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field

KEYWORDS: frozenset[str] = frozenset(
    """
    if else elif for while do switch case default break continue return goto
    def class function func fn lambda struct enum interface trait impl
    try except catch finally throw throws raise with using
    import from include require use package namespace module
    public private protected static final const let var val mutable
    new delete this self super extends implements inherits
    int float double char bool string void long short unsigned signed auto
    true false null nil none undefined
    and or not in is as of yield await async match when where
    """.split()
)

_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_LINE_COMMENT = re.compile(r"(?://|#|--)[^\n]*")
_DOC_STRING = re.compile(r'"""(?:.|\n)*?"""' + r"|'''(?:.|\n)*?'''")
_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"' + r"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`")
_NUMBER = re.compile(r"\b(?:0[xXbBoO][0-9a-fA-F_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)\b")
_IDENT = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*")
_OPERATOR = re.compile(r"[<>=!+\-*/%&|^~?:;,.\[\](){}@]")

_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MD_CODE_FENCE = re.compile(r"```.*?```", re.S)
_WORD = re.compile(r"[A-Za-z؀-ۿ']+")


@dataclass(frozen=True, slots=True)
class Token:
    value: str
    line: int


@dataclass(frozen=True, slots=True)
class Fingerprint:
    hashes: tuple[int, ...]
    positions: tuple[int, ...]
    tokens: tuple[str, ...]
    lines: tuple[int, ...]

    @property
    def index(self) -> dict[int, int]:
        return dict(zip(self.hashes, self.positions, strict=True))

    def line_of(self, position: int) -> int:
        if not self.lines:
            return 0
        return self.lines[min(position, len(self.lines) - 1)]


def _strip_noise(text: str) -> str:
    text = _DOC_STRING.sub(" STR ", text)
    text = _BLOCK_COMMENT.sub(" ", text)
    text = _HTML_COMMENT.sub(" ", text)
    text = _LINE_COMMENT.sub(" ", text)
    return _STRING.sub(" STR ", text)


def tokenise_code(text: str) -> list[Token]:
    stripped = _strip_noise(text)
    tokens: list[Token] = []
    line = 1
    position = 0
    length = len(stripped)

    while position < length:
        char = stripped[position]
        if char == "\n":
            line += 1
            position += 1
            continue
        if char.isspace():
            position += 1
            continue

        match = _NUMBER.match(stripped, position)
        if match:
            tokens.append(Token("NUM", line))
            position = match.end()
            continue

        match = _IDENT.match(stripped, position)
        if match:
            word = match.group()
            lowered = word.lower()
            if lowered == "str":
                tokens.append(Token("STR", line))
            else:
                tokens.append(Token(lowered if lowered in KEYWORDS else "ID", line))
            position = match.end()
            continue

        match = _OPERATOR.match(stripped, position)
        if match:
            tokens.append(Token(match.group(), line))
            position = match.end()
            continue

        position += 1

    return tokens


def tokenise_prose(text: str) -> list[Token]:
    body = _MD_CODE_FENCE.sub(" ", text)
    tokens: list[Token] = []
    line = 1
    cursor = 0
    for match in _WORD.finditer(body):
        line += body.count("\n", cursor, match.start())
        cursor = match.start()
        tokens.append(Token(match.group().lower(), line))
    return tokens


def _rolling_hashes(values: list[str], k: int) -> list[int]:
    if len(values) < k:
        return []
    base = 257
    modulus = (1 << 61) - 1
    high = pow(base, k - 1, modulus)

    digits = [zlib.crc32(value.encode()) for value in values]
    rolling = 0
    for digit in digits[:k]:
        rolling = (rolling * base + digit) % modulus
    hashes = [rolling]
    for index in range(k, len(digits)):
        rolling = (rolling - digits[index - k] * high) % modulus
        rolling = (rolling * base + digits[index]) % modulus
        hashes.append(rolling)
    return hashes


def winnow(values: list[str], *, k: int = 5, window: int = 4) -> list[tuple[int, int]]:
    hashes = _rolling_hashes(values, k)
    if not hashes:
        return []
    if window <= 1 or len(hashes) <= window:
        chosen = min(range(len(hashes)), key=lambda i: (hashes[i], -i))
        return [(hashes[chosen], chosen)]

    selected: list[tuple[int, int]] = []
    previous = -1
    for start in range(len(hashes) - window + 1):
        span = range(start, start + window)
        best = min(span, key=lambda i: (hashes[i], -i))
        if best != previous:
            selected.append((hashes[best], best))
            previous = best
    return selected


def fingerprint(text: str, *, is_code: bool = True, k: int = 5, window: int = 4):
    tokens = tokenise_code(text) if is_code else tokenise_prose(text)
    values = [token.value for token in tokens]
    lines = [token.line for token in tokens]
    selected = winnow(values, k=k, window=window)
    return Fingerprint(
        hashes=tuple(h for h, _ in selected),
        positions=tuple(p for _, p in selected),
        tokens=tuple(values),
        lines=tuple(lines),
    )


def containment(left: Fingerprint, right: Fingerprint) -> float:
    if not left.hashes:
        return 0.0
    mine = set(left.hashes)
    theirs = set(right.hashes)
    if not theirs:
        return 0.0
    return len(mine & theirs) / len(mine)


def jaccard(left: Fingerprint, right: Fingerprint) -> float:
    mine = set(left.hashes)
    theirs = set(right.hashes)
    if not mine or not theirs:
        return 0.0
    return len(mine & theirs) / len(mine | theirs)


@dataclass(frozen=True, slots=True)
class Tile:
    left_start: int
    right_start: int
    length: int


@dataclass(slots=True)
class TilingReport:
    tiles: list[Tile] = field(default_factory=list)
    covered: int = 0
    left_length: int = 0
    right_length: int = 0

    @property
    def similarity(self) -> float:
        total = self.left_length + self.right_length
        if not total:
            return 0.0
        return 2.0 * self.covered / total

    @property
    def left_coverage(self) -> float:
        return self.covered / self.left_length if self.left_length else 0.0


def greedy_string_tiling(
    left: list[str], right: list[str], *, minimum: int = 9, cap: int = 400
) -> TilingReport:
    report = TilingReport(left_length=len(left), right_length=len(right))
    if not left or not right:
        return report

    marked_left = [False] * len(left)
    marked_right = [False] * len(right)

    buckets: dict[str, list[int]] = {}
    for index, value in enumerate(right):
        buckets.setdefault(value, []).append(index)

    while len(report.tiles) < cap:
        longest = 0
        candidates: list[Tile] = []

        for i in range(len(left)):
            if marked_left[i]:
                continue
            for j in buckets.get(left[i], ()):
                if marked_right[j]:
                    continue
                length = 0
                while (
                    i + length < len(left)
                    and j + length < len(right)
                    and not marked_left[i + length]
                    and not marked_right[j + length]
                    and left[i + length] == right[j + length]
                ):
                    length += 1
                if length < minimum or length < longest:
                    continue
                if length > longest:
                    longest = length
                    candidates = []
                candidates.append(Tile(left_start=i, right_start=j, length=length))

        if longest < minimum:
            break

        for tile in candidates:
            if any(marked_left[tile.left_start + n] for n in range(tile.length)):
                continue
            if any(marked_right[tile.right_start + n] for n in range(tile.length)):
                continue
            for n in range(tile.length):
                marked_left[tile.left_start + n] = True
                marked_right[tile.right_start + n] = True
            report.tiles.append(tile)
            report.covered += tile.length

    return report


@dataclass(slots=True)
class Comparison:
    moss: float
    jplag: float
    shared_fingerprints: int
    longest_run: int
    regions: list[dict] = field(default_factory=list)

    @property
    def score(self) -> float:
        return max(self.moss, self.jplag)


def compare(
    left_text: str,
    right_text: str,
    *,
    is_code: bool = True,
    minimum_match: int = 9,
) -> Comparison:
    left = fingerprint(left_text, is_code=is_code)
    right = fingerprint(right_text, is_code=is_code)

    shared = set(left.hashes) & set(right.hashes)
    moss = containment(left, right)

    tiling = greedy_string_tiling(list(left.tokens), list(right.tokens), minimum=minimum_match)

    regions = [
        {
            "left_line": left.lines[tile.left_start] if left.lines else 0,
            "right_line": right.lines[tile.right_start] if right.lines else 0,
            "tokens": tile.length,
        }
        for tile in sorted(tiling.tiles, key=lambda t: -t.length)[:10]
    ]

    return Comparison(
        moss=round(moss, 4),
        jplag=round(tiling.similarity, 4),
        shared_fingerprints=len(shared),
        longest_run=max((tile.length for tile in tiling.tiles), default=0),
        regions=regions,
    )


__all__ = [
    "Comparison",
    "Fingerprint",
    "Tile",
    "TilingReport",
    "compare",
    "containment",
    "fingerprint",
    "greedy_string_tiling",
    "jaccard",
    "tokenise_code",
    "tokenise_prose",
    "winnow",
]
