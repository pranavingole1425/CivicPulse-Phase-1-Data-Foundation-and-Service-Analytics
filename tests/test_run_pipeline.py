"""Tests for the root one-command pipeline (`run_pipeline.py`), Python version, and Docker files."""

from __future__ import annotations

import logging
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from src.database.connection import DatabaseConnectionError
from src.utils.config import PROJECT_ROOT, clear_settings_cache

import run_pipeline as pipeline_mod


@pytest.fixture(autouse=True)
def _reset_pipeline_state() -> Iterator[None]:
    """Ensure settings cache and pipeline logger handlers are clean before and after each test."""
    clear_settings_cache()
    yield
    clear_settings_cache()
    pipeline_logger = logging.getLogger("civicpulse.pipeline")
    for handler in list(pipeline_logger.handlers):
        if isinstance(handler, logging.FileHandler):
            handler.flush()
            handler.close()
    pipeline_logger.handlers.clear()
    pipeline_logger.propagate = True


@pytest.mark.unit
def test_run_pipeline_succeeds_with_temp_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify all 4 pipeline stages pass and emit a clear execution summary."""
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    log_dir = tmp_path / "logs"

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "warehouse" / "test.duckdb"))
    monkeypatch.setenv("DATA_RAW_DIR", str(raw_dir))
    monkeypatch.setenv("DATA_STAGING_DIR", str(tmp_path / "data" / "staging"))
    monkeypatch.setenv("DATA_VALIDATED_DIR", str(tmp_path / "data" / "validated"))
    monkeypatch.setenv("DATA_REJECTED_DIR", str(tmp_path / "data" / "rejected"))
    monkeypatch.setenv("DATA_PROCESSED_DIR", str(tmp_path / "data" / "processed"))
    monkeypatch.setenv("PARQUET_DIR", str(tmp_path / "data" / "processed"))
    monkeypatch.setenv("LOG_DIR", str(log_dir))
    monkeypatch.setenv("APP_LOG_FILE", str(log_dir / "pipeline.log"))
    monkeypatch.setenv("INGESTION_LOG_DIR", str(log_dir / "ingestion"))
    monkeypatch.setenv("REPORTS_DIR", str(tmp_path / "reports"))

    exit_code = pipeline_mod.run_pipeline(env_file=None)
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "[PASS] Stage 1: Configuration & Directories" in captured.out
    assert "[PASS] Stage 2: Environment & Dependencies" in captured.out
    assert "[PASS] Stage 3: Database Connectivity" in captured.out
    assert "[PASS] Stage 4: Ingestion & Validation" in captured.out
    assert "[PASS] Stage 5: Transformation & DuckDB Warehouse" in captured.out
    assert "[PASS] Stage 6: Regulatory, Weekly & Findings Reports" in captured.out
    assert "Overall Status: SUCCESS" in captured.out
    assert (log_dir / "pipeline.log").is_file()


@pytest.mark.unit
def test_run_pipeline_cli_execution(tmp_path: Path) -> None:
    """Verify `python run_pipeline.py` runs end-to-end as a standalone CLI command."""
    import os

    db_path = tmp_path / "cli_pipeline.duckdb"
    env = os.environ.copy()
    env["DATA_STAGING_DIR"] = str(tmp_path / "data" / "staging")
    env["DATA_VALIDATED_DIR"] = str(tmp_path / "data" / "validated")
    env["DATA_REJECTED_DIR"] = str(tmp_path / "data" / "rejected")
    env["DATA_PROCESSED_DIR"] = str(tmp_path / "data" / "processed")
    env["PARQUET_DIR"] = str(tmp_path / "data" / "processed")
    env["LOG_DIR"] = str(tmp_path / "logs")
    env["APP_LOG_FILE"] = str(tmp_path / "logs" / "pipeline.log")
    env["INGESTION_LOG_DIR"] = str(tmp_path / "logs" / "ingestion")
    env["REPORTS_DIR"] = str(tmp_path / "reports")
    env["SNAPSHOTS_DIR"] = str(tmp_path / "reports" / "regulatory" / "snapshots")

    result = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "run_pipeline.py"), "--db-path", str(db_path)],
        cwd=PROJECT_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "Overall Status: SUCCESS" in result.stdout
    assert db_path.is_file()


@pytest.mark.unit
def test_run_pipeline_invalid_config_returns_nonzero(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify invalid configuration fails Stage 1 gracefully with exit code 1."""
    monkeypatch.setenv("APP_ENV", "invalid_environment")

    exit_code = pipeline_mod.run_pipeline()
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "[FAIL] Stage 1: Configuration & Directories" in captured.out
    assert "Overall Status: FAILED" in captured.out


@pytest.mark.unit
def test_run_pipeline_missing_env_file_returns_nonzero(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify an explicit nonexistent --env-file fails Stage 1 with exit code 1."""
    missing_env = tmp_path / "does_not_exist.env"
    exit_code = pipeline_mod.main(["--env-file", str(missing_env)])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "[FAIL] Stage 1: Configuration & Directories" in captured.out
    assert "Overall Status: FAILED" in captured.out


@pytest.mark.unit
def test_run_pipeline_database_error_returns_nonzero(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify a DuckDB connection failure fails Stage 3 cleanly with exit code 1."""
    log_dir = tmp_path / "logs"
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("LOG_DIR", str(log_dir))
    monkeypatch.setenv("APP_LOG_FILE", str(log_dir / "pipeline.log"))
    monkeypatch.setenv("INGESTION_LOG_DIR", str(log_dir / "ingestion"))

    def _raise_db_error(*args: object, **kwargs: object) -> dict[str, object]:
        raise DatabaseConnectionError("Simulated DuckDB lock failure")

    monkeypatch.setattr(pipeline_mod, "check_database_health", _raise_db_error)

    exit_code = pipeline_mod.run_pipeline()
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "[FAIL] Stage 3: Database Connectivity" in captured.out
    assert "Simulated DuckDB lock failure" in captured.out
    assert "Overall Status: FAILED" in captured.out


@pytest.mark.unit
def test_run_pipeline_require_raw_data_empty_returns_nonzero(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify `--require-raw-data` returns non-zero when data/raw has no dataset files."""
    empty_raw = tmp_path / "empty_raw"
    empty_raw.mkdir(parents=True)
    log_dir = tmp_path / "logs"

    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DATA_RAW_DIR", str(empty_raw))
    monkeypatch.setenv("DUCKDB_PATH", str(tmp_path / "test.duckdb"))
    monkeypatch.setenv("LOG_DIR", str(log_dir))
    monkeypatch.setenv("APP_LOG_FILE", str(log_dir / "pipeline.log"))
    monkeypatch.setenv("INGESTION_LOG_DIR", str(log_dir / "ingestion"))

    exit_code = pipeline_mod.main(["--require-raw-data"])
    captured = capsys.readouterr()

    assert exit_code == 1
    assert "[FAIL] Stage 4: Ingestion & Validation" in captured.out
    assert "Overall Status: FAILED" in captured.out


@pytest.mark.unit
def test_run_pipeline_all_rebuilds_from_processed_parquet_without_raw_csvs(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify `--all` rebuilds DuckDB & reports from PII-free Parquet when raw CSVs are absent."""
    import pandas as pd

    raw_dir = tmp_path / "data" / "raw"
    processed_dir = tmp_path / "data" / "processed"
    log_dir = tmp_path / "logs"
    raw_dir.mkdir(parents=True)
    processed_dir.mkdir(parents=True)

    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\n",
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            {
                "comp_no": "KJ_REPO_1",
                "reporting_month": "2026-04",
                "reg_month": "2026-04",
                "source_file": "KJSL_complaints_2026_04.csv",
                "reg_dt": pd.Timestamp("2026-04-10 10:00:00"),
                "close_dt": pd.Timestamp("2026-04-10 13:00:00"),
                "resolved_dt": pd.NaT,
                "category": "LEAKAGE",
                "raw_category": "LEAKAGE",
                "zone_name": "ZONE 4",
                "zone_group": "ZONE 4",
                "raw_zone": "ZONE 4",
                "locality": "Mahakal",
                "status": "CLOSED",
                "primary_source": "APP",
                "all_sources": "APP",
                "channel_count": 1,
                "is_tz_adjusted": False,
                "tz_adjustment_note": "",
                "has_resolved_before_reg_anomaly": False,
            }
        ]
    ).to_parquet(processed_dir / "validated_complaints.parquet", index=False)

    db_path = tmp_path / "warehouse" / "repo.duckdb"
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DUCKDB_PATH", str(db_path))
    monkeypatch.setenv("DATA_RAW_DIR", str(raw_dir))
    monkeypatch.setenv("DATA_STAGING_DIR", str(tmp_path / "data" / "staging"))
    monkeypatch.setenv("DATA_VALIDATED_DIR", str(tmp_path / "data" / "validated"))
    monkeypatch.setenv("DATA_REJECTED_DIR", str(tmp_path / "data" / "rejected"))
    monkeypatch.setenv("DATA_PROCESSED_DIR", str(processed_dir))
    monkeypatch.setenv("PARQUET_DIR", str(processed_dir))
    monkeypatch.setenv("TARGETS_FILE", str(targets))
    monkeypatch.setenv("LOG_DIR", str(log_dir))
    monkeypatch.setenv("APP_LOG_FILE", str(log_dir / "pipeline.log"))
    monkeypatch.setenv("INGESTION_LOG_DIR", str(log_dir / "ingestion"))
    monkeypatch.setenv("REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("SNAPSHOTS_DIR", str(tmp_path / "reports" / "regulatory" / "snapshots"))

    exit_code = pipeline_mod.main(["--all"])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "using PII-free validated_complaints.parquet" in captured.out
    assert "Overall Status: SUCCESS" in captured.out
    assert db_path.is_file()


@pytest.mark.env
def test_python_version_file_and_docker_config() -> None:
    """Verify `.python-version`, `Dockerfile`, `.dockerignore`, and `run.ps1` exist and align."""
    py_ver_file = PROJECT_ROOT / ".python-version"
    assert py_ver_file.is_file()
    assert py_ver_file.read_text(encoding="utf-8").strip().startswith("3.11")

    dockerfile = (PROJECT_ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert "FROM python:3.12-slim" in dockerfile
    assert "run_pipeline.py" in dockerfile
    assert 'CMD ["python", "run_pipeline.py"]' in dockerfile

    dockerignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8")
    for pattern in (".venv/", ".git/", "__pycache__/", "data/raw/*"):
        assert pattern in dockerignore

    assert (PROJECT_ROOT / "run.ps1").is_file()
