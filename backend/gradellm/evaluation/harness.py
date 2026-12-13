from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from gradellm.judges.base import JudgeRequest, judge_registry


@dataclass(slots=True)
class BenchmarkResult:
    case_id: str
    score: float
    max_score: float
    expected_range: tuple[float, float]
    expected_pass: bool
    actual_pass: bool
    in_range: bool
    citations_grounded: bool
    tokens_used: int
    cost_usd: float


@dataclass(slots=True)
class EvalHarnessReport:
    judge_name: str
    case_count: int
    mae: float
    pass_fail_accuracy: float
    range_accuracy: float
    citation_grounding_rate: float
    avg_tokens: float
    avg_cost_usd: float
    results: list[BenchmarkResult] = field(default_factory=list)
    regressions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "judge_name": self.judge_name,
            "case_count": self.case_count,
            "mae": round(self.mae, 4),
            "pass_fail_accuracy": round(self.pass_fail_accuracy, 4),
            "range_accuracy": round(self.range_accuracy, 4),
            "citation_grounding_rate": round(self.citation_grounding_rate, 4),
            "avg_tokens": round(self.avg_tokens, 2),
            "avg_cost_usd": round(self.avg_cost_usd, 6),
            "regressions": self.regressions,
        }


def _matches_evidence(citation: str, keys: set[str], excerpts: dict[str, list[str]]) -> bool:
    if not isinstance(citation, str):
        return False
    citation = citation.strip()
    if citation.startswith("[") and citation.endswith("]"):
        citation = citation[1:-1]
    if citation in keys or citation in excerpts:
        return True
    match = re.fullmatch(r"(.+):([1-9]\d*)(?:-([1-9]\d*))?", citation)
    if match is None or match[1] not in excerpts:
        return False
    return int(match[2]) <= int(match[3] or match[2]) <= len(excerpts[match[1]])


def load_benchmark_cases(fixtures_dir: Path) -> list[dict]:
    cases: list[dict] = []
    for path in sorted(fixtures_dir.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, list):
            cases.extend(payload)
        elif isinstance(payload, dict) and "cases" in payload:
            cases.extend(payload["cases"])
    return cases


def run_benchmark(
    fixtures_dir: Path,
    *,
    judge_name: str = "heuristic",
    min_pass_fail_accuracy: float = 0.6,
    max_mae: float = 0.35,
) -> EvalHarnessReport:
    judge = judge_registry.get(judge_name)
    cases = load_benchmark_cases(fixtures_dir)
    if not cases:
        raise ValueError(f"no benchmark cases found in {fixtures_dir}")

    results: list[BenchmarkResult] = []
    abs_errors: list[float] = []

    for case in cases:
        max_score = float(case.get("max_score", 10.0))
        req = JudgeRequest(
            criterion_key=case["criterion_key"],
            criterion_title=case.get("criterion_title", case["criterion_key"]),
            criterion_description=case.get("criterion_description", ""),
            max_score=max_score,
            excerpts=case.get("excerpts", []),
            facts=case.get("facts", []),
            instructions=case.get("instructions", ""),
            seed=int(case.get("seed", 0)),
        )
        verdict = judge.judge(req)
        expected_min, expected_max = (
            float(case["expected_score_range"][0]),
            float(case["expected_score_range"][1]),
        )
        expected_mid = (expected_min + expected_max) / 2.0
        abs_errors.append(abs(verdict.score - expected_mid) / max_score if max_score else 0.0)

        actual_pass = (
            (verdict.score / max_score) >= float(case.get("pass_threshold", 0.6))
            if max_score
            else False
        )
        expected_pass = bool(case["expected_pass"])
        in_range = expected_min <= verdict.score <= expected_max
        citations = verdict.citations or []
        fact_keys = {fact["key"] for fact in req.facts}
        excerpts = {item["path"]: item["content"].splitlines() for item in req.excerpts}
        grounded = bool(citations) and all(
            _matches_evidence(citation, fact_keys, excerpts) for citation in citations
        )

        results.append(
            BenchmarkResult(
                case_id=case["case_id"],
                score=verdict.score,
                max_score=max_score,
                expected_range=(expected_min, expected_max),
                expected_pass=expected_pass,
                actual_pass=actual_pass,
                in_range=in_range,
                citations_grounded=grounded,
                tokens_used=verdict.tokens_used,
                cost_usd=float(verdict.cost_usd),
            )
        )

    n = len(results)
    mae = sum(abs_errors) / n
    pass_fail_acc = sum(1 for r in results if r.actual_pass == r.expected_pass) / n
    range_acc = sum(1 for r in results if r.in_range) / n
    grounding_rate = sum(1 for r in results if r.citations_grounded) / n
    avg_tokens = sum(r.tokens_used for r in results) / n
    avg_cost = sum(r.cost_usd for r in results) / n

    regressions: list[str] = []
    if pass_fail_acc < min_pass_fail_accuracy:
        regressions.append(
            f"pass_fail_accuracy {pass_fail_acc:.2f} < {min_pass_fail_accuracy:.2f}"
        )
    if mae > max_mae:
        regressions.append(f"mae {mae:.3f} > {max_mae:.3f}")

    return EvalHarnessReport(
        judge_name=judge_name,
        case_count=n,
        mae=mae,
        pass_fail_accuracy=pass_fail_acc,
        range_accuracy=range_acc,
        citation_grounding_rate=grounding_rate,
        avg_tokens=avg_tokens,
        avg_cost_usd=avg_cost,
        results=results,
        regressions=regressions,
    )
