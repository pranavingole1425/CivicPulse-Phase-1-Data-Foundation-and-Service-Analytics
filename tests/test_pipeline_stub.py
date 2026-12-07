"""Tests for the Week 1 pipeline stub and Makefile target configuration."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest
from scripts.run_pipeline import main as run_pipeline_main
from src.utils.config import PROJECT_ROOT


@pytest.mark.env
def test_run_pipeline_stub_main(capsys: pytest.CaptureFixture[str]) -> None:
    """Verify the pipeline stub main() prints the readiness message and returns 0."""
    exit_code = run_pipeline_main()
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "CivicPulse pipeline environment is ready." in captured.out


@pytest.mark.env
def test_run_pipeline_stub_cli() -> None:
    """Verify `scripts/run_pipeline.py` runs cleanly as a standalone CLI script."""
    script_path = PROJECT_ROOT / "scripts" / "run_pipeline.py"
    result = subprocess.run(
        [sys.executable, str(script_path)],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "CivicPulse pipeline environment is ready." in result.stdout


@pytest.mark.env
def test_makefile_has_tab_indented_run_target() -> None:
    """Verify Makefile defines a tab-indented `run` target invoking run_pipeline.py."""
    makefile_path: Path = PROJECT_ROOT / "Makefile"
    assert makefile_path.is_file()
    lines = makefile_path.read_text(encoding="utf-8").splitlines()
    assert "run:" in lines
    run_idx = lines.index("run:")
    assert run_idx + 1 < len(lines)
    recipe_line = lines[run_idx + 1]
    assert recipe_line.startswith("\t"), "Makefile recipe lines must use a leading TAB."
    assert "scripts/run_pipeline.py" in recipe_line
