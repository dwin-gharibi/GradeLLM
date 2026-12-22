"""Optional course-specific benchmark runner.

This module wraps :func:`gradellm.evaluation.harness.run_benchmark` without
modifying the core grading pipeline or default offline behavior.
"""

from __future__ import annotations

import os
from pathlib import Path

from gradellm.evaluation.harness import EvalHarnessReport, load_benchmark_cases, run_benchmark

DEFAULT_COURSES_DIR = (
    Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "benchmarks" / "courses"
)


def _env_flag(name: str, *, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def list_courses(courses_dir: Path = DEFAULT_COURSES_DIR) -> list[str]:
    """Return sorted available course benchmark fixture names."""
    if not courses_dir.is_dir():
        return []
    return sorted(path.stem for path in courses_dir.glob("*.json"))


def load_course_cases(
    course: str = "all",
    *,
    courses_dir: Path = DEFAULT_COURSES_DIR,
) -> list[dict]:
    """Load benchmark cases for a single course or all courses."""
    if not courses_dir.is_dir():
        return []
    if course == "all":
        return load_benchmark_cases(courses_dir)
    target = courses_dir / f"{course}.json"
    if not target.is_file():
        available = ", ".join(list_courses(courses_dir)) or "none"
        raise ValueError(f"Unknown course benchmark {course!r}. Available: {available}")
    import json

    payload = json.loads(target.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and "cases" in payload:
        return list(payload["cases"])
    return []


def run_course_benchmark(
    course: str = "all",
    *,
    courses_dir: Path = DEFAULT_COURSES_DIR,
    judge_name: str = "heuristic",
    use_live_model: bool = False,
    min_pass_fail_accuracy: float = 0.6,
    max_mae: float = 0.35,
) -> EvalHarnessReport:
    """Run course-specific grader benchmarks without altering default grading.

    Guards:
    - Set ``GRADELLM_ENABLE_COURSE_BENCHMARKS=0`` to disable execution.
    - ``use_live_model=True`` requires ``GRADELLM_BENCHMARK_LIVE_MODEL=1`` so
      automated runs never invoke external LLM providers unexpectedly.
    """
    if not _env_flag("GRADELLM_ENABLE_COURSE_BENCHMARKS", default=True):
        raise RuntimeError(
            "Course benchmarks are disabled via GRADELLM_ENABLE_COURSE_BENCHMARKS=0."
        )

    if use_live_model and not _env_flag("GRADELLM_BENCHMARK_LIVE_MODEL", default=False):
        raise RuntimeError(
            "Live-model benchmark mode requires GRADELLM_BENCHMARK_LIVE_MODEL=1."
        )

    selected_dir = courses_dir
    if course != "all":
        # Validate course name early and isolate a single-course fixture directory view.
        target = courses_dir / f"{course}.json"
        if not target.is_file():
            available = ", ".join(list_courses(courses_dir)) or "none"
            raise ValueError(f"Unknown course benchmark {course!r}. Available: {available}")
        import tempfile

        with tempfile.TemporaryDirectory(prefix="gradellm_bench_") as tmp:
            tmp_path = Path(tmp) / f"{course}.json"
            tmp_path.write_text(target.read_text(encoding="utf-8"), encoding="utf-8")
            return run_benchmark(
                Path(tmp),
                judge_name=judge_name,
                min_pass_fail_accuracy=min_pass_fail_accuracy,
                max_mae=max_mae,
            )

    return run_benchmark(
        selected_dir,
        judge_name=judge_name,
        min_pass_fail_accuracy=min_pass_fail_accuracy,
        max_mae=max_mae,
    )
