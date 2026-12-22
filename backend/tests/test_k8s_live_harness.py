from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "infra" / "scripts" / "test-k8s-live.sh"
MAKEFILE_PATH = REPO_ROOT / "Makefile"


def test_k8s_live_harness_script_exists_and_is_safe():
    assert SCRIPT_PATH.is_file()
    text = SCRIPT_PATH.read_text(encoding="utf-8")
    assert "set -euo pipefail" in text
    assert "--dry-run" in text
    assert "trap cleanup EXIT" in text
    assert "runAsNonRoot" in text
    assert "readOnlyRootFilesystem" in text
    assert "gradellm-live-test" in text


def test_makefile_exposes_optional_test_k8s_live_target():
    text = MAKEFILE_PATH.read_text(encoding="utf-8")
    assert "test-k8s-live" in text
    assert "./infra/scripts/test-k8s-live.sh" in text


def test_k8s_live_harness_dry_run_executes():
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not installed")
    result = subprocess.run(
        [bash, "infra/scripts/test-k8s-live.sh", "--dry-run"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode == 0, result.stderr
    assert "[dry-run]" in result.stdout
    assert "gradellm-live-test" in result.stdout
