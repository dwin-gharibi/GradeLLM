from __future__ import annotations

import pytest

from gradellm.evaluation.course_benchmark import (
    DEFAULT_COURSES_DIR,
    list_courses,
    load_course_cases,
    run_course_benchmark,
)


def test_list_and_load_course_benchmarks():
    courses = list_courses(DEFAULT_COURSES_DIR)
    assert "cs101_python" in courses
    assert "web_dev" in courses

    cs101_cases = load_course_cases("cs101_python", courses_dir=DEFAULT_COURSES_DIR)
    assert len(cs101_cases) >= 4
    assert all(c["course"] == "cs101_python" for c in cs101_cases)

    all_cases = load_course_cases("all", courses_dir=DEFAULT_COURSES_DIR)
    assert len(all_cases) >= len(cs101_cases) + 2


def test_run_course_benchmark_offline_heuristic():
    report = run_course_benchmark(
        course="cs101_python",
        judge_name="heuristic",
        min_pass_fail_accuracy=0.6,
        max_mae=0.35,
    )
    assert report.case_count >= 4
    assert report.judge_name == "heuristic"


def test_course_benchmark_env_guards(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GRADELLM_ENABLE_COURSE_BENCHMARKS", "0")
    with pytest.raises(RuntimeError, match="disabled"):
        run_course_benchmark(course="cs101_python")

    monkeypatch.setenv("GRADELLM_ENABLE_COURSE_BENCHMARKS", "1")
    monkeypatch.delenv("GRADELLM_BENCHMARK_LIVE_MODEL", raising=False)
    with pytest.raises(RuntimeError, match="GRADELLM_BENCHMARK_LIVE_MODEL=1"):
        run_course_benchmark(course="cs101_python", use_live_model=True)


def test_unknown_course_raises_value_error():
    with pytest.raises(ValueError, match="Unknown course benchmark"):
        load_course_cases("nonexistent_course")
