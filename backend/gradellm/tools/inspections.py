from __future__ import annotations

import csv
import io
import json
import re
import tokenize
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from html.parser import HTMLParser

from gradellm.core.registry import Registry
from gradellm.tools.base import ToolSpec, register_tool, tool_registry

MAX_INPUT = 65536
MAX_ROWS = 24
MAX_OUTPUT = 4096


@dataclass(frozen=True, slots=True)
class Inspector:
    name: str
    title: str
    description: str
    filename: str
    sample: str
    analyze: Callable[[str], list[str]]

    @property
    def tool(self):
        return f"inspect_{self.name}"

    def run(self, source: str) -> list[str]:
        if "\x00" in source:
            raise ValueError("Choose a UTF-8 text file without null characters.")
        if len(source.encode("utf-8")) > MAX_INPUT or not source.strip():
            raise ValueError("Enter between 1 byte and 64 KiB of text.")
        try:
            findings = self.analyze(source)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on line {exc.lineno}, column {exc.colno}.") from exc
        except (
            csv.Error,
            AssertionError,
            tokenize.TokenError,
            SyntaxError,
            RecursionError,
            OverflowError,
        ) as exc:
            raise ValueError("The file is malformed or too deeply nested.") from exc
        rows = [
            str(row)[:160].encode("utf-8", "replace").decode() for row in findings[:MAX_ROWS]
        ]
        if len(findings) > MAX_ROWS:
            rows.append(f"{len(findings)-MAX_ROWS} additional findings omitted.")
        return rows


inspectors: Registry[Inspector] = Registry("inspection")


def register_inspector(spec: Inspector):
    from gradellm.graders.models import SKILLS

    if (
        not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", spec.name)
        or spec.name in SKILLS
        or spec.tool in tool_registry
    ):
        raise ValueError("Choose a unique lowercase skill name.")
    inspectors.register(spec.name, spec, version="1.0.0")
    register_tool(
        ToolSpec(
            name=spec.tool,
            title=spec.title,
            summary=spec.description,
            granted_by=(spec.name,),
            scope="submission",
            parameters={
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
            },
        )
    )
    SKILLS[spec.name] = {
        "label": spec.title,
        "detail": spec.description,
        "risk": "none",
        "requires": ("read",),
        "tools": (spec.tool,),
    }


def inspect_submission(spec, backend, context, path):
    from gradellm.core.exceptions import WorkerError
    from gradellm.workers.base import asset_bytes

    item = next((a for a in context.assets if a.path == path.removeprefix("/")), None)
    try:
        if not item:
            raise ValueError("Choose an exact path from list_assets.")
        if item.size_bytes > MAX_INPUT:
            raise ValueError("Choose a file of 64 KiB or less.")
        text = asset_bytes(item).decode("utf-8-sig")
        result = "\n".join(spec.run(text))
    except (ValueError, WorkerError) as exc:
        error = str(exc) if type(exc) is ValueError else "Cannot read this file as UTF-8 text."
        return backend.record(spec.tool, {"path": path[:240]}, error[:200], ok=False)
    return backend.record(spec.tool, {"path": path[:240]}, result[:MAX_OUTPUT])


def _count(n, noun):
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _csv(text):
    reader = csv.reader(io.StringIO(text), strict=True)
    header = next(reader, [])
    if not header:
        raise ValueError("A header row is required.")
    blanks = Counter()
    malformed = []
    count = 0
    for row in reader:
        count += 1
        if len(row) != len(header):
            malformed.append(reader.line_num)
        blanks.update(i for i, value in enumerate(row) if not value.strip() and i < len(header))
    return [
        f"{_count(count, 'data row')} · {_count(len(header), 'column')}",
        f"{_count(len(set(header)), 'distinct header')}",
        f"{_count(len(malformed), 'row')} with a different width"
        + (
            " · "
            + ("line " if len(malformed) == 1 else "lines ")
            + ", ".join(map(str, malformed[:8]))
            if malformed
            else ""
        ),
        f"{_count(sum(blanks.values()), 'blank cell')}",
        *[f"{header[i]} · {n} blank" for i, n in blanks.most_common(MAX_ROWS)],
    ]


def _json(text):
    value = json.loads(text)
    items = value if isinstance(value, list) else [value]
    objects = [v for v in items if isinstance(v, dict)]
    keys = Counter(key for obj in objects for key in obj)
    return [
        f"Root type · {json_type(value)}",
        f"{_count(len(objects), 'object')} in {_count(len(items), 'item')}",
        *[
            f"{key} · {count}/{len(objects)} present · "
            + ", ".join(sorted({json_type(o[key]) for o in objects if key in o}))
            for key, count in keys.most_common(MAX_ROWS)
        ],
    ]


def json_type(value):
    return {
        list: "array",
        dict: "object",
        type(None): "null",
        bool: "boolean",
        int: "number",
        float: "number",
        str: "string",
    }[type(value)]


def _object(text):
    obj = json.loads(text)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object.")
    return obj


def _api(text):
    doc = _object(text)
    paths = doc.get("paths")
    if not isinstance(paths, dict) or not (doc.get("openapi") or doc.get("swagger")):
        raise ValueError("Use an OpenAPI JSON document with a paths object.")
    verbs = {"get", "post", "delete", "put", "patch", "options", "head", "trace"}
    rows = [
        f"{method.upper()} {path} · {_count(len(op['responses']) if isinstance(op.get('responses'),dict) else 0, 'response')}"
        for path, entry in paths.items()
        if isinstance(entry, dict)
        for method, op in entry.items()
        if method in verbs and isinstance(op, dict)
    ]
    return [f"{_count(len(paths), 'path')} · {_count(len(rows), 'operation')}", *rows]


def _notebook(text):
    cells = _object(text).get("cells")
    if not isinstance(cells, list) or any(not isinstance(c, dict) for c in cells):
        raise ValueError("Expected a notebook with a cells array.")
    code = [(i, c) for i, c in enumerate(cells, 1) if c.get("cell_type") == "code"]
    errors = [
        i
        for i, c in code
        if isinstance(c.get("outputs"), list)
        and any(isinstance(o, dict) and o.get("output_type") == "error" for o in c["outputs"])
    ]
    return [
        f"{_count(len(cells), 'cell')} · {_count(len(code), 'code cell')}",
        f"{_count(sum(c.get('execution_count') is None for _,c in code), 'code cell')} without an execution count",
        f"{_count(len(errors), 'cell')} with saved errors",
        *[f"Cell {i} · error output" for i in errors],
    ]


def _package(text):
    obj = _object(text)
    out = []
    for key in ("dependencies", "devDependencies", "peerDependencies", "scripts"):
        entries = obj.get(key, {})
        if not isinstance(entries, dict):
            raise ValueError(f"Expected an object for {key}.")
        out.append(
            f"{key} · {len(entries)}"
            + (" · " + ", ".join(sorted(entries)[:12]) if entries else "")
        )
    return out


def _python(text):
    previous = ""
    rows = []
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        if token.type == tokenize.NAME and previous in ("def", "class"):
            rows.append(f"Line {token.start[0]} · {previous} {token.string}")
        previous = token.string
    return [f"{_count(len(rows), 'class or function declaration')}", *rows]


def _markdown(text):
    rows = []
    fence = ""
    for i, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            marker = line.strip()[:3]
            if not fence or marker == fence:
                fence = "" if fence else marker
        elif not fence and (m := re.match(r"^ {0,3}(#{1,6})\s+(.+)", line)):
            rows.append(f"Line {i} · H{len(m[1])} · {m[2]}")
    return [f"{_count(len(rows), 'ATX heading')}", *rows]


class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.elements = 0
        self.images = 0
        self.h1 = 0
        self.issues = []

    def handle_starttag(self, tag, attrs):
        self.elements += 1
        data = dict(attrs)
        line = self.getpos()[0]
        if tag == "img":
            self.images += 1
            if "alt" not in data:
                self.issues.append(f"Line {line} · image missing alt attribute")
        if tag == "h1":
            self.h1 += 1
        if tag == "html" and not data.get("lang"):
            self.issues.append(f"Line {line} · document language missing")


def _html(text):
    page = _Page()
    page.feed(text)
    page.close()
    if not page.elements:
        raise ValueError("Expected at least one HTML element.")
    return [
        f"{_count(page.images, 'image')} · {_count(page.h1, 'H1 heading')}",
        f"{_count(len(page.issues), 'language or alt attribute issue')}",
        *page.issues,
    ]


BUILTIN_INSPECTORS = (
    Inspector(
        "table_quality",
        "CSV quality",
        "Count rows, empty fields and inconsistent column widths.",
        "results.csv",
        "student,score,section\nA,92,West\nB,,East\nC,81\nD,76,West",
        _csv,
    ),
    Inspector(
        "python_outline",
        "Python structure",
        "Locate classes and functions by line without importing the submission.",
        "queue.py",
        "class Queue:\n    def submit(self, key, value):\n        return self.items.setdefault(key, value)\n",
        _python,
    ),
    Inspector(
        "html_accessibility",
        "HTML accessibility",
        "Find missing image alternatives and document language. Count main headings.",
        "index.html",
        '<html>\n<h1>Portfolio</h1>\n<img src="cover.png">\n</html>',
        _html,
    ),
    Inspector(
        "json_shape",
        "JSON structure",
        "Compare field coverage and types across JSON objects.",
        "records.json",
        '[{"id": 1, "score": 95}, {"id": 2, "score": null}, {"id": 3}]',
        _json,
    ),
    Inspector(
        "api_contract",
        "API coverage",
        "List documented methods, paths and response counts in OpenAPI JSON.",
        "openapi.json",
        '{"openapi":"3.1.0","paths":{"/grades":{"get":{"responses":{"200":{}}},"post":{}}}}',
        _api,
    ),
    Inspector(
        "notebook_review",
        "Notebook review",
        "Count code cells, missing execution counts and recorded errors.",
        "analysis.ipynb",
        '{"cells":[{"cell_type":"markdown"},{"cell_type":"code","execution_count":1,"outputs":[{"output_type":"error"}]},{"cell_type":"code"}]}',
        _notebook,
    ),
    Inspector(
        "package_inventory",
        "Package inventory",
        "Summarize npm dependencies and named scripts without running them.",
        "package.json",
        '{"dependencies":{"react":"19.0.0"},"devDependencies":{"vitest":"3"},"scripts":{"test":"vitest run"}}',
        _package,
    ),
    Inspector(
        "document_outline",
        "Markdown outline",
        "Find ATX headings and their line numbers outside code fences.",
        "README.md",
        "# Design\n\n## Components\n### Queue\n## Testing\n",
        _markdown,
    ),
)
