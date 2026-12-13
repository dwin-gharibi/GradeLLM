from __future__ import annotations

from pathlib import Path

from gradellm.evaluation.harness import run_benchmark


def test_offline_golden_benchmark_with_heuristic_judge():
    fixtures_dir = Path(__file__).parent / "fixtures" / "benchmarks"
    report = run_benchmark(
        fixtures_dir,
        judge_name="heuristic",
        min_pass_fail_accuracy=0.6,
        max_mae=0.35,
    )
    assert report.case_count >= 4
    assert report.regressions == []
    assert report.citation_grounding_rate == 1.0

    strict = run_benchmark(
        fixtures_dir,
        judge_name="heuristic",
        min_pass_fail_accuracy=1.01,
        max_mae=0.0,
    )
    assert len(strict.regressions) == 2


def test_citations_must_reference_the_supplied_evidence():
    from gradellm.evaluation.harness import _matches_evidence

    excerpts = {"README.md": ["# Setup", "Run pytest"]}
    assert _matches_evidence("README.md:1-2", set(), excerpts)
    assert _matches_evidence("tests.passed", {"tests.passed"}, excerpts)
    assert _matches_evidence("[tests.passed]", {"tests.passed"}, excerpts)
    assert not _matches_evidence("[tests.passed]", set(), excerpts)
    assert not _matches_evidence("README.md:2-1", set(), excerpts)
    assert not _matches_evidence("README.md:3", set(), excerpts)
    assert not _matches_evidence("missing.py", set(), excerpts)
