from __future__ import annotations

import ast
import re
from collections import Counter

from gradellm.core.enums import AssetKind, Modality, Severity
from gradellm.evidence.builder import EvidenceBuilder
from gradellm.workers.base import BaseWorker, WorkerContext, WorkerResult, register_worker

COMMENT_PREFIXES: dict[str, tuple[str, ...]] = {
    "python": ("#",),
    "ruby": ("#",),
    "shell": ("#",),
    "yaml": ("#",),
    "javascript": ("//",),
    "typescript": ("//",),
    "java": ("//",),
    "kotlin": ("//",),
    "c": ("//",),
    "cpp": ("//",),
    "csharp": ("//",),
    "rust": ("//",),
    "go": ("//",),
    "swift": ("//",),
    "php": ("//", "#"),
    "sql": ("--",),
}

BRANCH_KEYWORDS = (
    "if",
    "elif",
    "else if",
    "for",
    "while",
    "case",
    "catch",
    "except",
    "&&",
    "||",
    "?",
)

RISK_PATTERNS: list[tuple[str, str, str, str]] = [
    (
        r"""(?i)\b(?:password|passwd|secret|api[_-]?key|token|access[_-]?key)\s*[:=]\s*['"][^'"]{8,}['"]""",
        "security.hardcoded_secret",
        "A credential appears to be hard-coded in the source.",
        Severity.CRITICAL,
    ),
    (
        r"\beval\s*\(",
        "security.eval_usage",
        "Use of eval() - executes arbitrary code and is rarely necessary.",
        Severity.HIGH,
    ),
    (
        r"\bexec\s*\(",
        "security.exec_usage",
        "Use of exec() - executes arbitrary code.",
        Severity.HIGH,
    ),
    (
        r"""(?i)(?:SELECT|INSERT|UPDATE|DELETE)\s+.*['"]\s*(?:\+|%|\.format\()""",
        "security.sql_injection_risk",
        "SQL appears to be built by string concatenation - use parameterised queries.",
        Severity.CRITICAL,
    ),
    (
        r"\bexcept\s*:\s*(?:\n\s*pass\b|$)",
        "quality.bare_except",
        "A bare 'except:' swallows every error, including KeyboardInterrupt.",
        Severity.MEDIUM,
    ),
    (
        r"(?i)\b(?:TODO|FIXME|XXX|HACK)\b",
        "quality.todo_marker",
        "An unresolved TODO/FIXME marker remains in the code.",
        Severity.LOW,
    ),
    (
        r"\bconsole\.log\s*\(",
        "quality.debug_output",
        "Debug logging left in the source.",
        Severity.LOW,
    ),
    (
        r"^\s*print\s*\(.*\)\s*(?:#\s*debug)?$",
        "quality.debug_output",
        "Debug print statement left in the source.",
        Severity.INFO,
    ),
]


@register_worker
class CodeMetricsWorker(BaseWorker):
    name = "code.metrics"
    version = "0.2.0"
    accepts = (AssetKind.SOURCE_CODE, AssetKind.NOTEBOOK)
    produces = (
        "code.lines_total",
        "code.lines_code",
        "code.comment_density",
        "code.avg_line_length",
        "code.complexity_estimate",
        "code.max_indent_depth",
    )
    estimated_duration_s = 1

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        if asset is None or not asset.text:
            evidence.observation(
                "code.empty",
                {"path": asset.path if asset else None},
                summary="No readable source content.",
            )
            return WorkerResult()

        lines = asset.text.splitlines()
        prefixes = COMMENT_PREFIXES.get(asset.language, ("#", "//"))
        comment_lines = [ln for ln in lines if ln.strip().startswith(prefixes)]
        blank_lines = [ln for ln in lines if not ln.strip()]
        code_lines = len(lines) - len(comment_lines) - len(blank_lines)

        evidence.metric(
            "code.lines_total", len(lines), summary=f"{len(lines)} lines in {asset.path}"
        )
        evidence.metric("code.lines_code", code_lines, summary=f"{code_lines} lines of code")

        density = len(comment_lines) / max(1, code_lines)
        evidence.metric(
            "code.comment_density",
            round(density, 4),
            normalized=_band(density, ideal_low=0.08, ideal_high=0.35),
            summary=f"Comment density {density:.1%}",
        )

        non_blank = [ln for ln in lines if ln.strip()]
        avg_length = sum(len(ln) for ln in non_blank) / max(1, len(non_blank))
        evidence.metric(
            "code.avg_line_length",
            round(avg_length, 2),
            normalized=1.0 if avg_length <= 100 else max(0.0, 1 - (avg_length - 100) / 100),
            summary=f"Average line length {avg_length:.0f} characters",
        )

        long_lines = [i + 1 for i, ln in enumerate(lines) if len(ln) > 120]
        if long_lines:
            evidence.violation(
                "style.long_lines",
                f"{len(long_lines)} line(s) exceed 120 characters.",
                severity=Severity.LOW,
                modality=Modality.STATIC,
                locator={"path": asset.path, "lines": long_lines[:20]},
            )

        branches = sum(
            len(re.findall(rf"(?<![\w]){re.escape(keyword)}(?![\w])", asset.text))
            for keyword in BRANCH_KEYWORDS
        )
        complexity = 1 + branches
        per_hundred = complexity / max(1, code_lines / 100)
        evidence.metric(
            "code.complexity_estimate",
            complexity,
            normalized=1.0 if per_hundred <= 15 else max(0.0, 1 - (per_hundred - 15) / 40),
            summary=f"Estimated cyclomatic complexity {complexity} ({per_hundred:.1f} per 100 lines)",
        )

        indents = [len(ln) - len(ln.lstrip()) for ln in non_blank]
        max_depth = (max(indents) // 4) if indents else 0
        evidence.metric(
            "code.max_indent_depth",
            max_depth,
            normalized=1.0 if max_depth <= 4 else max(0.0, 1 - (max_depth - 4) / 6),
            summary=f"Deepest nesting level {max_depth}",
        )

        return WorkerResult(
            output={
                "lines_total": len(lines),
                "lines_code": code_lines,
                "comment_density": round(density, 4),
                "complexity": complexity,
                "max_indent_depth": max_depth,
            }
        )


@register_worker
class CodeRiskWorker(BaseWorker):
    name = "code.risk"
    version = "0.2.0"
    accepts = (AssetKind.SOURCE_CODE, AssetKind.NOTEBOOK, AssetKind.CONFIG)
    produces = ("security.*", "quality.*")
    estimated_duration_s = 1

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        if asset is None or not asset.text:
            return WorkerResult()

        counts: Counter[str] = Counter()
        for pattern, key, message, severity in RISK_PATTERNS:
            for match in re.finditer(pattern, asset.text, re.M):
                line_number = asset.text.count("\n", 0, match.start()) + 1
                counts[key] += 1
                if counts[key] <= 3:
                    evidence.violation(
                        key,
                        message,
                        severity=severity,
                        modality=Modality.STATIC,
                        locator={
                            "path": asset.path,
                            "line": line_number,
                            "snippet": asset.line(line_number).strip()[:160],
                        },
                    )

        if not counts:
            evidence.satisfaction(
                "security.clean_scan",
                "No hard-coded credentials, injection patterns, or debug leftovers found.",
                modality=Modality.STATIC,
            )

        return WorkerResult(output={"findings": dict(counts)})


@register_worker
class PythonASTWorker(BaseWorker):
    name = "code.python_ast"
    version = "0.2.0"
    accepts = (AssetKind.SOURCE_CODE,)
    produces = (
        "syntax.valid",
        "arch.function_count",
        "arch.class_count",
        "docs.docstring_coverage",
        "arch.max_function_length",
        "arch.imports",
    )
    estimated_duration_s = 2

    def matches(self, asset) -> bool:
        return asset.language == "python"

    def run(self, ctx: WorkerContext, evidence: EvidenceBuilder) -> WorkerResult:
        asset = ctx.asset
        if asset is None or not asset.text:
            return WorkerResult()

        try:
            tree = ast.parse(asset.text, filename=asset.path)
        except SyntaxError as exc:
            evidence.violation(
                "syntax.valid",
                f"The file does not parse: {exc.msg}",
                severity=Severity.CRITICAL,
                modality=Modality.STATIC,
                locator={"path": asset.path, "line": exc.lineno or 0, "col": exc.offset or 0},
                confidence=1.0,
            )
            return WorkerResult(output={"parses": False, "error": exc.msg})

        evidence.satisfaction(
            "syntax.valid", "The file parses without syntax errors.", modality=Modality.STATIC
        )

        functions = [
            node
            for node in ast.walk(tree)
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)
        ]
        classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]

        evidence.metric(
            "arch.function_count", len(functions), summary=f"{len(functions)} functions"
        )
        evidence.metric("arch.class_count", len(classes), summary=f"{len(classes)} classes")

        documentable = functions + classes
        documented = [node for node in documentable if ast.get_docstring(node)]
        coverage = len(documented) / len(documentable) if documentable else 1.0
        evidence.metric(
            "docs.docstring_coverage",
            round(coverage, 4),
            normalized=coverage,
            summary=(
                f"{len(documented)} of {len(documentable)} functions/classes are documented"
                if documentable
                else "No functions or classes to document"
            ),
        )
        undocumented = [
            {"name": node.name, "line": node.lineno}
            for node in documentable
            if not ast.get_docstring(node)
        ]
        if undocumented:
            evidence.observation(
                "docs.undocumented",
                {"items": undocumented[:20]},
                summary=f"{len(undocumented)} undocumented function(s)/class(es)",
            )

        lengths = [
            (node.name, node.lineno, (node.end_lineno or node.lineno) - node.lineno + 1)
            for node in functions
        ]
        if lengths:
            name, line, longest = max(lengths, key=lambda item: item[2])
            evidence.metric(
                "arch.max_function_length",
                longest,
                normalized=1.0 if longest <= 50 else max(0.0, 1 - (longest - 50) / 100),
                summary=f"Longest function '{name}' is {longest} lines",
                locator={"path": asset.path, "line": line},
            )
            for fn_name, fn_line, fn_length in lengths:
                if fn_length > 80:
                    evidence.violation(
                        "arch.long_function",
                        f"Function '{fn_name}' is {fn_length} lines - consider decomposing it.",
                        severity=Severity.MEDIUM,
                        modality=Modality.STATIC,
                        locator={"path": asset.path, "line": fn_line},
                    )

        imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        evidence.observation(
            "arch.imports",
            {"modules": sorted(imports)},
            summary=f"Imports {len(imports)} top-level module(s)",
        )

        type_hinted = [
            node
            for node in functions
            if node.returns is not None or any(arg.annotation for arg in node.args.args)
        ]
        if functions:
            hint_ratio = len(type_hinted) / len(functions)
            evidence.metric(
                "docs.type_hint_coverage",
                round(hint_ratio, 4),
                normalized=hint_ratio,
                summary=f"{len(type_hinted)} of {len(functions)} functions carry type hints",
            )

        return WorkerResult(
            output={
                "parses": True,
                "functions": len(functions),
                "classes": len(classes),
                "docstring_coverage": round(coverage, 4),
                "imports": sorted(imports),
            }
        )


def _band(value: float, *, ideal_low: float, ideal_high: float) -> float:
    if ideal_low <= value <= ideal_high:
        return 1.0
    if value < ideal_low:
        return max(0.0, value / ideal_low) if ideal_low else 0.0
    overshoot = (value - ideal_high) / max(ideal_high, 1e-6)
    return max(0.0, 1.0 - overshoot)
