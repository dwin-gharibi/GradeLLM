from __future__ import annotations

from dataclasses import dataclass, field

WORKSPACE = ("alborz", "Alborz Institute of Technology")

STAFF = [
    ("Shirin Rahmani", "shirin.rahmani", "instructor"),
    ("Kaveh Moradi", "kaveh.moradi", "instructor"),
    ("Negar Sadeghi", "negar.sadeghi", "grader"),
    ("Arash Tavakoli", "arash.tavakoli", "grader"),
    ("Laleh Karimi", "laleh.karimi", "viewer"),
]

LEARNERS = [
    "Amir Hosseini",
    "Sara Mohammadi",
    "Reza Karimi",
    "Zahra Ahmadi",
    "Mehdi Jafari",
    "Parisa Ebrahimi",
    "Navid Shahbazi",
    "Yasaman Farahani",
    "Hamed Ghasemi",
    "Niloofar Bagheri",
    "Behnam Rostami",
    "Mahsa Kazemi",
    "Siavash Norouzi",
    "Elham Soltani",
    "Pouya Zamani",
    "Golnaz Mirzaei",
    "Farhad Azizi",
    "Taraneh Hashemi",
    "Danial Yousefi",
    "Roya Amini",
    "Laleh Nouri",
]


def slug(name: str) -> str:
    return name.lower().replace(" ", ".")


@dataclass(slots=True)
class Work:
    learner: str
    files: dict[str, str]
    days_before_due: float = 1.0


@dataclass(slots=True)
class Brief:
    slug: str
    title: str
    summary: str
    instructions: str
    correctness: str
    cases: list[tuple[str, str, str, str, float]]
    works: list[Work] = field(default_factory=list)
    written: bool = False


JALALI = Brief(
    slug="jalali-calendar",
    title="Jalali calendar arithmetic",
    summary="Leap years, month lengths and day numbers in the Solar Hijri calendar.",
    instructions="""\
Write `jalali.py` with three functions:

- `is_leap(year)` returns True for a leap year. Use the 33-year cycle: a year is
  leap when `year % 33` is one of 1, 5, 9, 13, 17, 22, 26 or 30.
- `days_in_month(year, month)` returns 31 for months 1 to 6, 30 for months 7 to
  11, and 29 or 30 for Esfand. Raise `ValueError` for a month outside 1 to 12.
- `day_of_year(year, month, day)` returns 1 for the first of Farvardin. Raise
  `ValueError` for a date that does not exist.

Include a README that explains the leap rule and its limits.
""",
    correctness=(
        "Check the 33-year leap rule, the length of Esfand in leap and common years, "
        "and that impossible months and days raise ValueError."
    ),
    cases=[
        (
            "leap-years",
            "Recognises leap years",
            "python -c 'import jalali as j; print([y for y in range(1395, 1410) if j.is_leap(y)])'",
            "[1395, 1399, 1403, 1408]",
            3,
        ),
        (
            "esfand",
            "Esfand has 30 days only in leap years",
            "python -c 'import jalali as j; print(j.days_in_month(1403, 12), j.days_in_month(1404, 12))'",
            "30 29",
            2,
        ),
        (
            "last-day",
            "Numbers the last day of a leap year",
            "python -c 'import jalali as j; print(j.day_of_year(1403, 12, 30), j.day_of_year(1404, 7, 1))'",
            "366 187",
            3,
        ),
        (
            "bad-date",
            "Rejects a day that does not exist",
            """python -c '
import jalali as j
try:
    j.day_of_year(1404, 12, 30)
    print("accepted")
except ValueError:
    print("rejected")
'""",
            "rejected",
            2,
        ),
    ],
    works=[
        Work(
            "Sara Mohammadi",
            {
                "jalali.py": '''\
"""Date arithmetic for the Solar Hijri (Jalali) calendar."""

from __future__ import annotations

LEAP_REMAINDERS = frozenset({1, 5, 9, 13, 17, 22, 26, 30})
CYCLE = 33


def is_leap(year: int) -> bool:
    """Return True when Esfand has 30 days in `year`."""
    return year % CYCLE in LEAP_REMAINDERS


def days_in_month(year: int, month: int) -> int:
    """Return the number of days in a month, counting Farvardin as 1."""
    if not 1 <= month <= 12:
        raise ValueError(f"month must be between 1 and 12, got {month}")
    if month <= 6:
        return 31
    if month <= 11:
        return 30
    return 30 if is_leap(year) else 29


def day_of_year(year: int, month: int, day: int) -> int:
    """Return the ordinal of a date, so 1 Farvardin is day 1."""
    length = days_in_month(year, month)
    if not 1 <= day <= length:
        raise ValueError(f"{year}/{month} has {length} days, got day {day}")
    return sum(days_in_month(year, m) for m in range(1, month)) + day
''',
                "README.md": """\
# Jalali calendar arithmetic

The Solar Hijri year starts at Nowruz. Its first six months have 31 days, the
next five have 30, and Esfand has 29 days, or 30 in a leap year.

## Leap rule

The official calendar decides leap years from the observed equinox in Tehran.
This module uses the 33-year cycle, which marks eight remainders as leap. The
cycle agrees with the observed calendar for the years people use every day but
drifts from it over many centuries, so do not use it for historical research.

## Design

`day_of_year` adds the lengths of the earlier months through `days_in_month`.
A closed formula would be faster. I preferred one source of truth for month
lengths because the loop never runs more than eleven times.

## Errors

A month outside 1 to 12 or a day beyond the month raises `ValueError`. Asking
for 30 Esfand 1404 therefore fails instead of rolling into Farvardin.
""",
            },
            3,
        ),
        Work(
            "Amir Hosseini",
            {
                "jalali.py": '''\
MONTHS = [31] * 6 + [30] * 5 + [29]


def is_leap(year):
    return year % 33 in (1, 5, 9, 13, 17, 22, 26, 30)


def days_in_month(year, month):
    """Days in a Jalali month."""
    if month < 1 or month > 12:
        raise ValueError("invalid month")
    if month == 12 and is_leap(year):
        return 30
    return MONTHS[month - 1]


def day_of_year(year, month, day):
    if day < 1 or day > days_in_month(year, month):
        raise ValueError("invalid day")
    if month <= 6:
        return (month - 1) * 31 + day
    return 186 + (month - 7) * 30 + day
''',
                "README.md": """\
# Jalali

Month lengths are in a table and only Esfand changes. The day number is computed
directly: the first six months take 186 days and later months take 30 each.

Run it with `python -c "import jalali; print(jalali.is_leap(1403))"`.
""",
            },
        ),
        Work(
            "Mehdi Jafari",
            {
                "jalali.py": """\
def is_leap(year):
    # every four years like gregorian
    if year % 4 == 3:
        return True
    else:
        return False


def days_in_month(year, month):
    if month <= 6:
        return 31
    elif month <= 11:
        return 30
    else:
        if is_leap(year) == True:
            return 30
        else:
            return 29


def day_of_year(year, month, day):
    total = 0
    for i in range(1, month):
        total = total + days_in_month(year, i)
    return total + day
""",
                "README.md": "# Homework 1\n\nJalali calendar functions. Run with python.\n",
            },
            2.1,
        ),
        Work(
            "Mehdi Jafari",
            {
                "jalali.py": '''\
LEAP = (1, 5, 9, 13, 17, 22, 26, 30)


def is_leap(year):
    """Leap years follow a 33-year cycle, not a four-year one."""
    return year % 33 in LEAP


def days_in_month(year, month):
    """Length of a month. Esfand depends on the year."""
    if month < 1 or month > 12:
        raise ValueError("month must be between 1 and 12")
    if month <= 6:
        return 31
    if month <= 11:
        return 30
    return 30 if is_leap(year) else 29


def day_of_year(year, month, day):
    """Count the days since the start of Farvardin."""
    if day < 1 or day > days_in_month(year, month):
        raise ValueError("this day does not exist")
    total = day
    for earlier in range(1, month):
        total += days_in_month(year, earlier)
    return total
''',
                "README.md": """\
# Jalali calendar, second attempt

My first version treated every fourth year as leap. That works for a few years and
then fails, because the 33-year cycle sometimes waits five years: 1403 is leap and
the next leap year is 1408.

This version uses the remainders from the assignment. It also raises `ValueError`
for days that do not exist, such as 30 Esfand 1404.
""",
            },
            0.1,
        ),
        Work(
            "Elham Soltani",
            {
                "jalali.py": '''\
"""Solar Hijri helpers."""


def is_leap(year: int) -> bool:
    """A year is leap if its place in the 33-year cycle is listed."""
    position = year % 33
    leap_positions = [1, 5, 9, 13, 17, 22, 26, 30]
    return position in leap_positions


def days_in_month(year: int, month: int) -> int:
    """Length of the month."""
    if month in range(1, 7):
        return 31
    if month in range(7, 12):
        return 30
    if month == 12:
        return 30 if is_leap(year) else 29
    raise ValueError("month must be 1..12")


def day_of_year(year: int, month: int, day: int) -> int:
    """Position of the day inside the year."""
    before = 0
    for earlier in range(1, month):
        before += days_in_month(year, earlier)
    return before + day
''',
                "README.md": """\
# Solar Hijri helpers

Three small functions for the Jalali calendar. The leap test looks up the year's
position in a 33-year cycle. Esfand is the only month that depends on it.

The functions expect integers. I check the month but I trust the caller to pass
a real day.
""",
            },
        ),
        Work(
            "Farhad Azizi",
            {
                "jalali.py": """\
def is_leap(year):
    return year in [1391, 1395, 1399, 1403]

def days_in_month(y, m):
    return [31,31,31,31,31,31,30,30,30,30,30,29][m-1]

def day_of_year(y, m, d):
    return m*30+d
""",
            },
            -1.5,
        ),
    ],
)

NATIONAL_ID = Brief(
    slug="national-id",
    title="Iranian national ID validator",
    summary="Validate a ten-digit national ID with its check digit.",
    instructions="""\
Write `national_id.py` with `is_valid(code: str) -> bool`.

A national ID has ten digits. Multiply the first nine digits by 10, 9, ... 2 and
add the products. Let `r` be the sum modulo 11. The check digit equals `r` when
`r` is below 2, and `11 - r` otherwise.

- Accept Persian digits as well as ASCII digits.
- Reject codes made of one repeated digit, codes of the wrong length and
  anything that is not a digit. Return False instead of raising an error.

Include a README that explains the check digit and what it cannot prove.
""",
    correctness=(
        "Check the weights, both branches of the check digit rule, repeated digits, "
        "Persian digits, and that malformed input returns False without raising."
    ),
    cases=[
        (
            "valid",
            "Accepts valid codes",
            'python -c \'from national_id import is_valid as v; print(v("0499370899"), v("0084575948"))\'',
            "True True",
            3,
        ),
        (
            "wrong-digit",
            "Rejects a wrong check digit",
            'python -c \'from national_id import is_valid as v; print(v("0499370898"), v("0084575941"))\'',
            "False False",
            2,
        ),
        (
            "repeated",
            "Rejects a repeated digit",
            'python -c \'from national_id import is_valid as v; print(v("1" * 10), v("0" * 10))\'',
            "False False",
            2,
        ),
        (
            "malformed",
            "Returns False for malformed input",
            'python -c \'from national_id import is_valid as v; print(v(""), v("12ab"), v("04993708990"))\'',
            "False False False",
            2,
        ),
        (
            "persian-digits",
            "Accepts Persian digits",
            'python -c \'from national_id import is_valid as v; print(v("".join(chr(0x6F0 + int(c)) for c in "0499370899")))\'',
            "True",
            1,
        ),
    ],
    works=[
        Work(
            "Zahra Ahmadi",
            {
                "national_id.py": '''\
"""Check-digit validation for Iranian national IDs."""

from __future__ import annotations

LENGTH = 10
PERSIAN_TO_ASCII = {0x06F0 + n: str(n) for n in range(10)}


def _check_digit(digits: list[int]) -> int:
    total = sum(d * weight for d, weight in zip(digits, range(LENGTH, 1, -1)))
    remainder = total % 11
    return remainder if remainder < 2 else 11 - remainder


def is_valid(code: str) -> bool:
    """Return True when `code` is a well-formed national ID."""
    text = code.translate(PERSIAN_TO_ASCII)
    if len(text) != LENGTH or not (text.isascii() and text.isdigit()):
        return False
    if len(set(text)) == 1:
        return False
    *body, check = map(int, text)
    return _check_digit(body) == check
''',
                "README.md": """\
# National ID validator

The last digit of a national ID protects the other nine against typing errors.
Each digit has a different weight, so most swapped neighbours change the sum.

## Decisions

- Persian digits are translated first. The rest of the code sees one alphabet.
- `str.isdigit` accepts superscripts, so the check also requires ASCII.
- Repeated digits such as 1111111111 satisfy the arithmetic. The registry never
  issues them, so they are rejected explicitly.

## What this cannot prove

A True result means the number is well formed. It does not mean that the ID was
issued or that it belongs to the person who typed it.
""",
            },
            2,
        ),
        Work(
            "Navid Shahbazi",
            {
                "national_id.py": '''\
def is_valid(code):
    """validate iranian national code"""
    if len(code) != 10:
        return False
    if not code.isdigit():
        return False
    if code == code[0] * 10:
        return False
    s = 0
    for i in range(9):
        s += int(code[i]) * (10 - i)
    r = s % 11
    if r < 2:
        return int(code[9]) == r
    return int(code[9]) == 11 - r
''',
                "README.md": """\
# National code

Computes the weighted sum of the first nine digits and compares the check digit.
`int()` in Python already understands Persian digits, so they work without any
conversion. Codes like 2222222222 are refused.
""",
            },
        ),
        Work(
            "Hamed Ghasemi",
            {
                "national_id.py": """\
def is_valid(code):
    total = 0
    for i in range(9):
        total += int(code[i]) * (10 - i)
    r = total % 11
    return int(code[9]) == 11 - r
""",
                "README.md": "National ID checker for homework 2.\n",
            },
        ),
        Work(
            "Mahsa Kazemi",
            {
                "national_id.py": '''\
"""National ID checks."""

DIGITS = "0123456789"


def is_valid(code: str) -> bool:
    """True if the check digit matches."""
    if len(code) != 10 or any(ch not in DIGITS for ch in code):
        return False
    numbers = [int(ch) for ch in code]
    weighted = 0
    for index, number in enumerate(numbers[:9]):
        weighted += number * (10 - index)
    rest = weighted % 11
    expected = rest if rest < 2 else 11 - rest
    return numbers[9] == expected
''',
                "README.md": """\
# National ID checks

`is_valid` returns a boolean and never raises for a string. It checks the length,
then the characters, then the check digit. The loop follows the formula in the
assignment line by line so that it is easy to compare with the text.
""",
            },
        ),
        Work(
            "Danial Yousefi",
            {
                "national_id.py": """\
import re

def is_valid(code):
    # 10 digits is enough
    if re.match("[0-9]{10}", code):
        return True
    return False
""",
            },
            -0.5,
        ),
    ],
)

METRO = Brief(
    slug="tehran-metro",
    title="Tehran Metro route finder",
    summary="Find the shortest route between two stations with breadth-first search.",
    instructions="""\
Write `metro.py` with `route(lines, start, end) -> list[str]`.

`lines` maps a line name to its ordered list of stations. Trains run in both
directions and passengers may change lines at any shared station. Return the
station names on a route with the fewest stops, including both ends.

- Return `[start]` when both ends are the same station.
- Return an empty list when no route exists.
- Raise `KeyError` for a station that is on no line.
- Do not modify `lines`.

Include a README with the complexity of your solution.
""",
    correctness=(
        "Check that the search is breadth first, that trains run both ways, that "
        "transfers work, and that unknown and unreachable stations are handled as asked."
    ),
    cases=[
        (
            "same-line",
            "Travels backwards along one line",
            'python -c \'from metro import route; print(route({"1": ["Tajrish", "Gholhak", "Mirdamad"]}, "Mirdamad", "Tajrish"))\'',
            "['Mirdamad', 'Gholhak', 'Tajrish']",
            2,
        ),
        (
            "transfer",
            "Changes lines for the shortest route",
            """python -c '
from metro import route
lines = {
    "1": ["Tajrish", "Beheshti", "Haft-e Tir", "Darvazeh Dolat", "Imam Khomeini"],
    "2": ["Sadeghieh", "Navvab", "Imam Khomeini", "Baharestan"],
    "3": ["Azadegan", "Beheshti", "Sohrevardi"],
    "4": ["Navvab", "Darvazeh Dolat", "Shohada"],
}
print(route(lines, "Sohrevardi", "Navvab"))
'""",
            "['Sohrevardi', 'Beheshti', 'Haft-e Tir', 'Darvazeh Dolat', 'Navvab']",
            4,
        ),
        (
            "unreachable",
            "Returns an empty list without a route",
            'python -c \'from metro import route; print(route({"1": ["A", "B"], "2": ["C", "D"]}, "A", "D"), route({"1": ["A", "B"]}, "A", "A"))\'',
            "[] ['A']",
            2,
        ),
        (
            "unknown",
            "Raises KeyError for an unknown station",
            """python -c '
from metro import route
try:
    route({"1": ["A", "B"]}, "A", "Z")
    print("accepted")
except KeyError:
    print("KeyError")
'""",
            "KeyError",
            2,
        ),
    ],
    works=[
        Work(
            "Parisa Ebrahimi",
            {
                "metro.py": '''\
"""Fewest-stops routing on a metro network."""

from __future__ import annotations

from collections import deque
from itertools import pairwise


def build_graph(lines: dict[str, list[str]]) -> dict[str, set[str]]:
    """Return the neighbours of every station."""
    graph: dict[str, set[str]] = {}
    for stations in lines.values():
        for station in stations:
            graph.setdefault(station, set())
        for left, right in pairwise(stations):
            graph[left].add(right)
            graph[right].add(left)
    return graph


def route(lines: dict[str, list[str]], start: str, end: str) -> list[str]:
    """Return a route with the fewest stops, or an empty list."""
    graph = build_graph(lines)
    for station in (start, end):
        if station not in graph:
            raise KeyError(station)

    came_from: dict[str, str | None] = {start: None}
    queue = deque([start])
    while queue:
        station = queue.popleft()
        if station == end:
            return _walk_back(came_from, end)
        for neighbour in sorted(graph[station]):
            if neighbour not in came_from:
                came_from[neighbour] = station
                queue.append(neighbour)
    return []


def _walk_back(came_from: dict[str, str | None], end: str) -> list[str]:
    path = []
    step: str | None = end
    while step is not None:
        path.append(step)
        step = came_from[step]
    return path[::-1]
''',
                "README.md": """\
# Tehran Metro route finder

Stations are vertices and consecutive stations share an edge. A transfer needs no
special case because a shared station is one vertex with neighbours on two lines.

## Why breadth-first search

Every hop costs the same, so the first time the search reaches the destination it
has used the fewest stops. Dijkstra's algorithm would give the same answer with a
heap that this problem does not need. If transfers cost time, I would switch to
Dijkstra with one vertex per station and line.

## Complexity

With V stations and E links, building the graph and searching it both take
O(V + E) time and memory. Sorting neighbours makes the route repeatable and adds
little because a station has few neighbours.

The search stores one parent per station instead of a full path in the queue.
""",
            },
            4,
        ),
        Work(
            "Pouya Zamani",
            {
                "metro.py": '''\
from collections import deque


def route(lines, start, end):
    """Shortest path with BFS, keeping whole paths in the queue."""
    graph = {}
    for stations in lines.values():
        for i, s in enumerate(stations):
            graph.setdefault(s, [])
            if i > 0:
                graph[s].append(stations[i - 1])
                graph[stations[i - 1]].append(s)

    if start not in graph or end not in graph:
        raise KeyError("unknown station")

    queue = deque([[start]])
    seen = {start}
    while queue:
        path = queue.popleft()
        if path[-1] == end:
            return path
        for n in graph[path[-1]]:
            if n not in seen:
                seen.add(n)
                queue.append(path + [n])
    return []
''',
                "README.md": """\
# Metro

BFS over the station graph. The queue holds full paths, which is simple but uses
more memory than parent pointers. Time is O(V + E) plus the cost of copying paths.
For a city metro this is small enough.
""",
            },
        ),
        Work(
            "Reza Karimi",
            {
                "metro.py": """\
def route(lines, start, end, visited=[]):
    visited = visited + [start]
    if start == end:
        return visited
    for line in lines:
        st = lines[line]
        if start in st:
            i = st.index(start)
            for j in [i + 1, i - 1]:
                if j >= 0 and j < len(st):
                    if st[j] not in visited:
                        r = route(lines, st[j], end, visited)
                        if r:
                            return r
    return []
""",
                "README.md": "# Metro route\n\nRecursive search. It finds a path between two stations.\n",
            },
        ),
        Work(
            "Taraneh Hashemi",
            {
                "metro.py": '''\
"""Metro routing."""

from collections import deque


def neighbours(lines, station):
    """Stations one stop away on any line."""
    found = []
    for stops in lines.values():
        for position, name in enumerate(stops):
            if name != station:
                continue
            if position + 1 < len(stops):
                found.append(stops[position + 1])
            if position > 0:
                found.append(stops[position - 1])
    return found


def route(lines, start, end):
    """Breadth-first search with a dictionary of parents."""
    parents = {start: None}
    waiting = deque([start])
    while waiting and end not in parents:
        current = waiting.popleft()
        for other in neighbours(lines, current):
            if other not in parents:
                parents[other] = current
                waiting.append(other)
    if end not in parents:
        return []
    result = [end]
    while parents[result[-1]] is not None:
        result.append(parents[result[-1]])
    result.reverse()
    return result
''',
                "README.md": """\
# Metro routing

The search visits stations level by level, so the first route it finds has the
fewest stops. `neighbours` scans every line for each station. That costs O(V)
per visit and O(V squared) in total, which is fine for a few hundred stations. A
prebuilt adjacency map would bring it down to O(V + E).

An unknown station gives an empty list.
""",
            },
        ),
        Work(
            "Behnam Rostami",
            {
                "metro.py": """\
def route(lines, start, end):
    for name in lines:
        l = lines[name]
        if start in l and end in l:
            a = l.index(start)
            b = l.index(end)
            return l[a:b+1]
    print("no route found")
    return []
""",
            },
            -2,
        ),
    ],
)

NORMALIZER = Brief(
    slug="persian-normalizer",
    title="Persian text normalizer",
    summary="Clean Persian text before it is searched or compared.",
    instructions="""\
Write `normalizer.py` with `normalize(text: str) -> str`.

- Replace the Arabic letters Yeh (U+064A) and Kaf (U+0643) with the Persian
  letters U+06CC and U+06A9.
- Convert Persian digits (U+06F0 to U+06F9) and Arabic digits (U+0660 to U+0669)
  to ASCII digits.
- Collapse runs of whitespace to one space and trim both ends.
- Keep the zero-width non-joiner (U+200C) inside words, but remove it at the
  start or end of a word.
- Normalizing twice must give the same result as normalizing once.

Write code points as escapes and include a README that explains your choices.
""",
    correctness=(
        "Check both letters, both digit ranges, whitespace, the zero-width non-joiner at "
        "word edges and inside words, and that a second pass changes nothing."
    ),
    cases=[
        (
            "letters",
            "Replaces Arabic letters",
            "python -c 'from normalizer import normalize as n; print(ascii(n(\"\\u0643\\u064a\")))'",
            "'\\u06a9\\u06cc'",
            2,
        ),
        (
            "digits",
            "Converts both digit ranges",
            "python -c 'from normalizer import normalize as n; print(n(\"\\u06f1\\u06f4\\u0660\\u0665\"))'",
            "1405",
            3,
        ),
        (
            "spaces",
            "Collapses whitespace",
            "python -c 'from normalizer import normalize as n; print(repr(n(\"  a \\t\\n b  \")))'",
            "'a b'",
            2,
        ),
        (
            "joiner",
            "Keeps the joiner only inside words",
            "python -c 'from normalizer import normalize as n; print(ascii(n(\"\\u200ca\\u200cb\\u200c c\")))'",
            "'a\\u200cb c'",
            3,
        ),
    ],
    works=[
        Work(
            "Niloofar Bagheri",
            {
                "normalizer.py": '''\
"""Normalize Persian text for search and comparison."""

from __future__ import annotations

import re

ZWNJ = "\\u200c"

_TABLE = {
    0x064A: "\\u06cc",
    0x0643: "\\u06a9",
    **{0x06F0 + n: str(n) for n in range(10)},
    **{0x0660 + n: str(n) for n in range(10)},
}
_EDGE_JOINERS = re.compile(rf"(?:^|(?<=\\s)){ZWNJ}+|{ZWNJ}+(?=\\s|$)")


def normalize(text: str) -> str:
    """Return `text` with one spelling for equivalent characters."""
    text = text.translate(_TABLE)
    text = _EDGE_JOINERS.sub("", text)
    return " ".join(text.split())
''',
                "README.md": """\
# Persian text normalizer

Persian text often arrives with Arabic code points because older keyboards and
fonts used them. The words look identical on screen but do not compare equal.

## Order of the steps

1. Translate letters and digits with one table, in a single pass.
2. Remove joiners at word edges while the original whitespace still marks them.
3. Split and join to collapse whitespace.

Joiners go before whitespace because a word made only of joiners disappears and
would otherwise leave two spaces behind.

## Trade-offs

The zero-width non-joiner inside a word carries meaning, so it stays. Diacritics
are also kept. A search index may want to drop them, but that loses information
and the assignment does not ask for it.

No step creates input for an earlier step, so a second pass changes nothing.
""",
            },
            2.5,
        ),
        Work(
            "Siavash Norouzi",
            {
                "normalizer.py": '''\
import re

SRC = "\\u064a\\u0643" + "".join(chr(0x6F0 + i) for i in range(10)) + "".join(
    chr(0x660 + i) for i in range(10)
)
DST = "\\u06cc\\u06a9" + "0123456789" * 2
TABLE = str.maketrans(SRC, DST)


def normalize(text):
    """Letters, digits, joiners, spaces."""
    words = text.translate(TABLE).split()
    words = [w.strip("\\u200c") for w in words]
    return " ".join(w for w in words if w)
''',
                "README.md": """\
# Normalizer

`str.maketrans` maps every character at once. After that I work word by word: split
on whitespace, strip the joiner from the ends of each word and join with one space.
Stripping per word means a joiner inside a word is never touched.
""",
            },
        ),
        Work(
            "Roya Amini",
            {
                "normalizer.py": """\
import re


def normalize(text):
    text = text.replace("\\u064a", "\\u06cc")
    text = text.replace("\\u0643", "\\u06a9")
    for i in range(10):
        text = text.replace(chr(0x06F0 + i), str(i))
    text = re.sub(" +", " ", text)
    return text.strip()
""",
                "README.md": """\
# Text normalizer

Replaces Arabic letters with Persian ones, converts digits and removes extra spaces.
""",
            },
        ),
        Work(
            "Amir Hosseini",
            {
                "normalizer.py": '''\
"""Persian normalizer."""

ARABIC_YEH, PERSIAN_YEH = "\\u064a", "\\u06cc"
ARABIC_KAF, PERSIAN_KAF = "\\u0643", "\\u06a9"


def fix_digit(ch):
    """Convert one Persian or Arabic digit."""
    code = ord(ch)
    if 0x06F0 <= code <= 0x06F9:
        return str(code - 0x06F0)
    if 0x0660 <= code <= 0x0669:
        return str(code - 0x0660)
    return ch


def normalize(text):
    """Normalize letters, digits and whitespace."""
    text = text.replace(ARABIC_YEH, PERSIAN_YEH).replace(ARABIC_KAF, PERSIAN_KAF)
    text = "".join(fix_digit(ch) for ch in text)
    text = text.replace("\\u200c", "")
    return " ".join(text.split())
''',
                "README.md": """\
# Persian normalizer

Each rule has its own step so that it can be read next to the assignment. I remove
the zero-width non-joiner everywhere because it is invisible and causes failed
matches.
""",
            },
        ),
        Work(
            "Mehdi Jafari",
            {
                "normalizer.py": """\
def normalize(text):
    text = text.lower()
    text = text.strip()
    text = text.replace("  ", " ")
    return text
""",
                "README.md": "normalizer homework, TODO persian digits\n",
            },
            -1,
        ),
    ],
)

_SQL_SETUP = """\
import sqlite3
db = sqlite3.connect(":memory:")
db.executescript('''
create table authors(id integer primary key, name text);
create table books(id integer primary key, author_id int, title text, price int);
create table customers(id integer primary key, name text, city text);
create table orders(id integer primary key, customer_id int, ordered_on text);
create table order_items(order_id int, book_id int, quantity int);
insert into authors values (1,'Simin Daneshvar'),(2,'Sadegh Hedayat'),(3,'Houshang Golshiri');
insert into books values (1,1,'Savushun',300),(2,2,'The Blind Owl',200),(3,3,'Prince Ehtejab',150);
insert into customers values (1,'Maryam','Shiraz'),(2,'Omid','Tabriz'),(3,'Leila','Yazd');
insert into orders values (1,1,'2026-09-03'),(2,2,'2026-09-20'),(3,1,'2026-10-02');
insert into order_items values (1,1,1),(1,2,2),(2,2,3),(3,1,2);
''')
queries = [q.strip() for q in open("queries.sql").read().split(";") if q.strip()]
"""

BOOKSHOP = Brief(
    slug="bookshop-sql",
    title="Shiraz bookshop reports",
    summary="Three SQL reports for an online bookshop.",
    instructions="""\
Write `queries.sql` with exactly three queries, separated by semicolons. They run
on SQLite against these tables:

- `authors(id, name)`
- `books(id, author_id, title, price)`
- `customers(id, name, city)`
- `orders(id, customer_id, ordered_on)`
- `order_items(order_id, book_id, quantity)`

1. Revenue per author as `name, revenue`, highest first. Include authors with no
   sales as 0.
2. Revenue per month as `month, revenue` with months like `2026-09`, oldest first.
3. Names of customers who have never ordered, in alphabetical order.

Include a README that explains your joins.
""",
    correctness=(
        "Check that authors without sales appear with 0, that revenue multiplies price "
        "by quantity, that months are grouped correctly, and that the anti-join is right."
    ),
    cases=[
        (
            "authors",
            "Revenue per author includes zero",
            f"python - <<'PY'\n{_SQL_SETUP}print(db.execute(queries[0]).fetchall())\nPY",
            "[('Sadegh Hedayat', 1000), ('Simin Daneshvar', 900), ('Houshang Golshiri', 0)]",
            4,
        ),
        (
            "months",
            "Revenue per month",
            f"python - <<'PY'\n{_SQL_SETUP}print(db.execute(queries[1]).fetchall())\nPY",
            "[('2026-09', 1300), ('2026-10', 600)]",
            3,
        ),
        (
            "no-orders",
            "Customers who never ordered",
            f"python - <<'PY'\n{_SQL_SETUP}print(db.execute(queries[2]).fetchall())\nPY",
            "[('Leila',)]",
            3,
        ),
    ],
    works=[
        Work(
            "Yasaman Farahani",
            {
                "queries.sql": """\
-- 1. Revenue per author, including authors with no sales
SELECT a.name,
       COALESCE(SUM(b.price * oi.quantity), 0) AS revenue
FROM authors AS a
LEFT JOIN books AS b ON b.author_id = a.id
LEFT JOIN order_items AS oi ON oi.book_id = b.id
GROUP BY a.id, a.name
ORDER BY revenue DESC, a.name;

-- 2. Revenue per calendar month
SELECT strftime('%Y-%m', o.ordered_on) AS month,
       SUM(b.price * oi.quantity) AS revenue
FROM orders AS o
JOIN order_items AS oi ON oi.order_id = o.id
JOIN books AS b ON b.id = oi.book_id
GROUP BY month
ORDER BY month;

-- 3. Customers who have never ordered
SELECT c.name
FROM customers AS c
WHERE NOT EXISTS (
    SELECT 1 FROM orders AS o WHERE o.customer_id = c.id
)
ORDER BY c.name;
""",
                "README.md": """\
# Bookshop reports

## Joins

The author report starts from `authors` and uses left joins all the way down. One
inner join anywhere in that chain would drop authors who sold nothing. `COALESCE`
turns their missing total into 0.

The monthly report uses inner joins because a month without orders has no row to
show. A calendar table would be needed to list empty months.

## Never ordered

I chose `NOT EXISTS` over `NOT IN`. If `customer_id` were ever null, `NOT IN` would
return no rows at all. `NOT EXISTS` is not affected.

## Grouping

Authors are grouped by id as well as name, so two authors with the same name stay
separate. Revenue uses the current book price because orders do not store the
price that was paid. In a real shop I would add that column.
""",
            },
            3,
        ),
        Work(
            "Golnaz Mirzaei",
            {
                "queries.sql": """\
SELECT authors.name, SUM(books.price * order_items.quantity) AS revenue
FROM authors
JOIN books ON books.author_id = authors.id
JOIN order_items ON order_items.book_id = books.id
GROUP BY authors.id
ORDER BY revenue DESC;

SELECT substr(orders.ordered_on, 1, 7) AS month,
       SUM(books.price * order_items.quantity) AS revenue
FROM orders
JOIN order_items ON order_items.order_id = orders.id
JOIN books ON books.id = order_items.book_id
GROUP BY month
ORDER BY month;

SELECT customers.name
FROM customers
LEFT JOIN orders ON orders.customer_id = customers.id
WHERE orders.id IS NULL
ORDER BY customers.name;
""",
                "README.md": """\
# Reports

Revenue is price times quantity. The month is the first seven characters of the
date. For the last report I left join orders and keep the customers whose order id
is null, which means that nothing matched.
""",
            },
        ),
        Work(
            "Zahra Ahmadi",
            {
                "queries.sql": """\
WITH sales AS (
    SELECT b.author_id, SUM(b.price * i.quantity) AS total
    FROM order_items i
    JOIN books b ON b.id = i.book_id
    GROUP BY b.author_id
)
SELECT a.name, IFNULL(s.total, 0) AS revenue
FROM authors a
LEFT JOIN sales s ON s.author_id = a.id
ORDER BY revenue DESC;

SELECT strftime('%Y-%m', ordered_on) AS month, SUM(price * quantity) AS revenue
FROM order_items
JOIN orders ON orders.id = order_items.order_id
JOIN books ON books.id = order_items.book_id
GROUP BY 1
ORDER BY 1;

SELECT name FROM customers
WHERE id NOT IN (SELECT customer_id FROM orders)
ORDER BY name;
""",
                "README.md": """\
# Bookshop SQL

The first query totals sales in a common table expression, then joins the totals to
every author. Aggregating before the join keeps the outer query free of GROUP BY.

`NOT IN` is safe here because every order has a customer.
""",
            },
        ),
        Work(
            "Hamed Ghasemi",
            {
                "queries.sql": """\
select name, sum(price) as revenue from authors, books, order_items
where authors.id = books.author_id and books.id = order_items.book_id
group by name order by revenue desc;

select ordered_on, sum(price) from orders, order_items, books
where orders.id = order_items.order_id and books.id = order_items.book_id
group by ordered_on;

select name from customers where id not in (select customer_id from orders);
""",
                "README.md": "SQL homework. Three queries in one file.\n",
            },
            0.2,
        ),
        Work(
            "Danial Yousefi",
            {
                "queries.sql": """\
SELECT * FROM authors;
SELECT * FROM orders ORDER BY ordered_on;
SELECT name FROM customers;
""",
            },
            -3,
        ),
    ],
)

SHEBA = Brief(
    slug="sheba-validator",
    title="Sheba number validator",
    summary="Validate Iranian bank account numbers in the IBAN format.",
    instructions="""\
Write `sheba.py` with two functions:

- `is_valid(sheba: str) -> bool` checks a number such as
  `IR82 0540 1026 8002 0817 9090 02`. Ignore spaces and letter case. A Sheba
  number is `IR` followed by 24 digits. Move the first four characters to the end,
  replace I with 18 and R with 27, and accept it when the integer modulo 97 is 1.
- `bank_code(sheba: str) -> str` returns the three digits after the check digits.
  Raise `ValueError` when the number is not valid.

Include a README that explains the modulo 97 check.
""",
    correctness=(
        "Check the rearrangement and modulo 97 test, tolerance of spaces and case, exact "
        "length, and that bank_code refuses an invalid number."
    ),
    cases=[
        (
            "valid",
            "Accepts valid numbers with spaces and lower case",
            'python -c \'from sheba import is_valid as v; print(v("IR82 0540 1026 8002 0817 9090 02"), v("ir820540102680020817909002"))\'',
            "True True",
            4,
        ),
        (
            "typo",
            "Rejects a changed digit",
            'python -c \'from sheba import is_valid as v; print(v("IR820540102680020817909003"), v("IR280540102680020817909002"))\'',
            "False False",
            2,
        ),
        (
            "malformed",
            "Rejects malformed input",
            'python -c \'from sheba import is_valid as v; print(v(""), v("IR82"), v("DE820540102680020817909002"))\'',
            "False False False",
            2,
        ),
        (
            "bank",
            "Reads the bank code and refuses invalid numbers",
            """python -c '
from sheba import bank_code
print(bank_code("IR820540102680020817909002"))
try:
    bank_code("IR000540102680020817909002")
    print("accepted")
except ValueError:
    print("ValueError")
'""",
            "054\nValueError",
            2,
        ),
    ],
    works=[
        Work(
            "Taraneh Hashemi",
            {
                "sheba.py": '''\
"""Validation of Iranian Sheba (IBAN) account numbers."""

from __future__ import annotations

import re

_PATTERN = re.compile(r"IR[0-9]{24}")
_COUNTRY_AS_DIGITS = "1827"


def _compact(sheba: str) -> str:
    return "".join(sheba.split()).upper()


def is_valid(sheba: str) -> bool:
    """Return True when the number passes the ISO 7064 modulo 97 check."""
    text = _compact(sheba)
    if not _PATTERN.fullmatch(text):
        return False
    check, account = text[2:4], text[4:]
    return int(account + _COUNTRY_AS_DIGITS + check) % 97 == 1


def bank_code(sheba: str) -> str:
    """Return the three-digit code of the bank that holds the account."""
    if not is_valid(sheba):
        raise ValueError("not a valid Sheba number")
    return _compact(sheba)[4:7]
''',
                "README.md": """\
# Sheba validator

A Sheba number is the Iranian form of an IBAN. The two digits after `IR` are chosen
so that the rearranged number leaves a remainder of 1 when divided by 97.

## Why modulo 97

97 is prime and close to 100, so two check digits catch every single wrong digit and
every swap of two neighbours. A plain digit sum would miss swaps.

## Decisions

- `fullmatch` with `[0-9]` refuses extra characters and digits from other scripts.
- Python integers have no size limit, so the 28-digit number is divided directly.
  In a language with 64-bit integers I would process it in chunks.
- `bank_code` validates first. A code taken from a mistyped number could send money
  to the wrong bank.

A valid number may still belong to a closed account. Only the bank can confirm it.
""",
            },
            2,
        ),
        Work(
            "Sara Mohammadi",
            {
                "sheba.py": '''\
"""Sheba helpers."""

LENGTH = 26


def clean(sheba: str) -> str:
    """Drop spaces and use capital letters."""
    return sheba.replace(" ", "").upper()


def is_valid(sheba: str) -> bool:
    """Check the country, the length, the digits and the remainder."""
    number = clean(sheba)
    if not number.startswith("IR") or len(number) != LENGTH:
        return False
    if not number[2:].isdecimal():
        return False
    moved = number[4:] + number[:4]
    remainder = 0
    for char in moved:
        value = str(int(char, 36))
        for digit in value:
            remainder = (remainder * 10 + int(digit)) % 97
    return remainder == 1


def bank_code(sheba: str) -> str:
    """Three digits that identify the bank."""
    if not is_valid(sheba):
        raise ValueError(f"invalid Sheba number: {sheba!r}")
    return clean(sheba)[4:7]
''',
                "README.md": """\
# Sheba helpers

`int(char, 36)` maps letters to the values that the IBAN standard uses: I becomes 18
and R becomes 27. Digits map to themselves, so one expression covers both.

The remainder is updated digit by digit. This is longer than one big division but it
works the same way in languages without big integers.
""",
            },
        ),
        Work(
            "Reza Karimi",
            {
                "sheba.py": """\
def is_valid(sheba):
    sheba = sheba.replace(" ", "")
    if len(sheba) != 26:
        return False
    if sheba[:2] != "IR":
        return False
    n = sheba[4:] + "1827" + sheba[2:4]
    return int(n) % 97 == 1


def bank_code(sheba):
    return sheba[4:7]
""",
                "README.md": """\
# Sheba

Checks the length and the country, then moves the first four characters to the end
and computes modulo 97. The bank code is characters 5 to 7.
""",
            },
        ),
        Work(
            "Navid Shahbazi",
            {
                "sheba.py": '''\
"""Sheba helpers."""

SIZE = 26


def tidy(value: str) -> str:
    """Remove spaces and use upper case."""
    return value.replace(" ", "").upper()


def is_valid(value: str) -> bool:
    """Check country, length, digits and remainder."""
    text = tidy(value)
    if not text.startswith("IR") or len(text) != SIZE:
        return False
    if not text[2:].isdecimal():
        return False
    shifted = text[4:] + text[:4]
    rest = 0
    for symbol in shifted:
        code = str(int(symbol, 36))
        for digit in code:
            rest = (rest * 10 + int(digit)) % 97
    return rest == 1


def bank_code(value: str) -> str:
    """Three digits for the bank."""
    if not is_valid(value):
        raise ValueError(f"invalid Sheba number: {value!r}")
    return tidy(value)[4:7]
''',
                "README.md": "# Sheba helpers\n\nValidates a Sheba number and reads the bank code.\n",
            },
            0.3,
        ),
        Work(
            "Farhad Azizi",
            {
                "sheba.py": """\
def is_valid(sheba):
    return sheba.startswith("IR") and len(sheba) == 26

def bank_code(sheba):
    return sheba[4:7]
""",
            },
            -1,
        ),
    ],
)

QANAT = Brief(
    slug="qanat-essay",
    title="Essay: what qanats teach engineers",
    summary="A short argued essay about Iran's underground water channels.",
    instructions="""\
Write `essay.md`, 180 to 400 words, that answers one question: what can a modern
engineer learn from the qanat?

- State your claim in the first paragraph.
- Explain how a qanat moves water, accurately enough for a reader who has never
  seen one.
- Support the claim with at least two specific points.
- Discuss one limit or counterargument.
""",
    correctness=(
        "Check that the claim answers the question, that the description of a qanat is "
        "accurate (a gently sloping tunnel from a mother well, with vertical shafts, "
        "moved by gravity), and that a real counterargument is discussed."
    ),
    cases=[],
    written=True,
    works=[
        Work(
            "Laleh Nouri",
            {
                "essay.md": """\
# The machine with no moving parts

A qanat teaches engineers to spend effort once, on design, so that nobody has to
spend it every day on operation.

A qanat begins at a mother well dug into the water table near the foot of a
mountain. From there a tunnel runs towards the village with a slope so slight that
water flows out by gravity alone. Vertical shafts along the route let the diggers
breathe, remove soil and return later for repairs. If the slope is too steep, the
water erodes the tunnel. If it is too shallow, silt settles and blocks it.

The first lesson is that a constraint can replace a machine. A pump must be bought,
powered and mended. The slope does the same work for as long as the tunnel stands.
The second lesson is that maintenance belongs in the design. The shafts were not
added after the first collapse. They are the reason that a tunnel kilometres long
can be cleaned at all.

There is also a limit that cannot be tuned. A qanat yields only what the water table
offers, so it cannot follow demand in a dry summer. Deep pumped wells can, and that
is why they replaced many qanats. But the wells also lowered the water table until
neighbouring qanats ran dry. The flexible machine consumed the resource that the
rigid one had protected.

A qanat is not a model to copy in every city. It is a reminder to ask, before
adding a component, whether the shape of the system could do the job instead.
""",
            },
            2,
        ),
        Work(
            "Golnaz Mirzaei",
            {
                "essay.md": """\
# Qanats and shared responsibility

The most useful thing an engineer can learn from the qanat is that a technical
system survives only when people agree on how to share it.

Water enters a qanat at the mother well and travels through a sloping underground
tunnel until it reaches the surface. Because the tunnel is underground, little water
is lost to evaporation, which matters on a hot plateau.

Digging was the work of specialists called muqannis, but keeping the water flowing
was the work of a whole village. Farmers received water in turns. A person called
the mirab measured the turns and settled arguments. Without this agreement the
farms nearest the outlet would have taken everything.

Modern systems have the same problem. A shared database or a power grid can fail
because one user takes too much, even if every part works. Quotas are our version of
the mirab.

Some people may say that this is about society and not engineering. I think the
qanat shows that the two cannot be separated, although it is true that small
villages can agree more easily than large cities.
""",
            },
            1,
        ),
        Work(
            "Pouya Zamani",
            {
                "essay.md": """\
# Qanat

Qanats are very old and very important in Iran. They were invented thousands of
years ago and some of them still work today. Engineers can learn many things from
them.

A qanat is a tunnel that brings water from the mountain to the village. It has many
wells on top. The water is pumped up from the wells and people use it for farming
and drinking. It is cool in summer.

Engineers should learn to respect nature and to build strong things. Today many
buildings do not last fifty years but qanats lasted for a very long time. This shows
that old engineers were very clever. We should also save water because Iran is a dry
country and water is important for everyone.

In conclusion qanats are a great heritage and we must protect them for the future.
""",
            },
        ),
        Work(
            "Farhad Azizi",
            {
                "essay.md": """\
Qanats are good because they carry water. Engineers can learn that water is
important. The end.
""",
            },
            -0.4,
        ),
    ],
)

BRIEFS = [JALALI, NATIONAL_ID, METRO, NORMALIZER, BOOKSHOP, SHEBA, QANAT]

REGRADES = [
    (
        "Roya Amini",
        "persian-normalizer",
        "correctness",
        "My code converts Persian digits correctly. Could you check how much the Arabic digit case should cost?",
        None,
    ),
    (
        "Taraneh Hashemi",
        "tehran-metro",
        "correctness",
        "The README says that an unknown station returns an empty list, so this was a documented decision.",
        (
            "rejected",
            "The brief asks for KeyError explicitly. Documenting a different behaviour does not meet that requirement.",
        ),
    ),
    (
        "Golnaz Mirzaei",
        "bookshop-sql",
        "documentation",
        "My README explains every join that I used. Please look at the documentation score again.",
        None,
    ),
]
