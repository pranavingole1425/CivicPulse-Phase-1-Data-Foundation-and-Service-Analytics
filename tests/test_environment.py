"""Week 1 environment and baseline infrastructure verification tests for CivicPulse."""

from __future__ import annotations

import importlib
import logging
import sys
from pathlib import Path

import pytest
from src.database.connection import (
    DatabaseConnectionError,
    check_database_health,
    database_exists,
    duckdb_connection,
)
from src.utils.config import PROJECT_ROOT, clear_settings_cache, get_settings, load_settings
from src.utils.logger import get_ingestion_logger, get_logger

REQUIRED_PACKAGES = (
    "duckdb",
    "pandas",
    "polars",
    "pyarrow",
    "pandera",
    "streamlit",
    "plotly",
    "numpy",
    "pytest",
    "dotenv",
    "pydantic",
    "fastapi",
    "uvicorn",
)

EXPECTED_DIRECTORIES = (
    "data/raw",
    "data/staging",
    "data/validated",
    "data/rejected",
    "data/processed",
    "data/warehouse",
    "src/ingestion",
    "src/validation",
    "src/database",
    "src/transformation",
    "src/analytics",
    "src/reporting",
    "src/utils",
    "sql/schema",
    "sql/dimensions",
    "sql/facts",
    "sql/daily",
    "sql/analytics",
    "dashboard/pages",
    "dashboard/components",
    "tests/ingestion",
    "tests/validation",
    "tests/database",
    "tests/analytics",
    "reports/management",
    "reports/regulatory",
    "reports/data_quality",
    "docs",
    "logs",
    "config",
    "scripts",
    ".github/workflows",
)


@pytest.mark.env
def test_python_version_compatibility() -> None:
    """Verify Python runtime meets the >= 3.11 requirement."""
    assert sys.version_info >= (3, 11), (
        f"Python 3.11+ is required for CivicPulse, found {sys.version}."
    )


@pytest.mark.env
@pytest.mark.parametrize("package_name", REQUIRED_PACKAGES)
def test_required_package_imports(package_name: str) -> None:
    """Verify all required third-party dependencies can be imported."""
    module = importlib.import_module(package_name)
    assert module is not None


@pytest.mark.env
def test_project_directory_structure_exists() -> None:
    """Verify all required Week 1 directories are present in the repository."""
    missing = [rel for rel in EXPECTED_DIRECTORIES if not (PROJECT_ROOT / rel).is_dir()]
    assert not missing, f"Missing expected project directories: {missing}"


@pytest.mark.env
def test_filesystem_read_write_access(tmp_path: Path) -> None:
    """Verify temporary file creation, write, and read operations succeed."""
    probe_file = tmp_path / "fs_probe.txt"
    payload = "civicpulse-fs-check"
    probe_file.write_text(payload, encoding="utf-8")
    assert probe_file.read_text(encoding="utf-8") == payload


@pytest.mark.env
def test_configuration_loading_and_env_override(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Verify centralized configuration loads defaults and honors environment overrides."""
    clear_settings_cache()
    custom_db = tmp_path / "custom.duckdb"
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("DUCKDB_PATH", str(custom_db))

    settings = load_settings(env_file=tmp_path / "nonexistent.env")
    assert settings.app_env == "testing"
    assert settings.log_level == "DEBUG"
    assert settings.duckdb_path == custom_db
    assert settings.project_root == PROJECT_ROOT

    cached = get_settings()
    assert cached.app_env == "testing"
    clear_settings_cache()


@pytest.mark.env
def test_duckdb_connection_and_sql_execution(tmp_path: Path) -> None:
    """Verify DuckDB connection creation, SQL execution, existence checks, and closing."""
    db_file = tmp_path / "warehouse" / "test_civicpulse.duckdb"
    assert not database_exists(db_file)

    health = check_database_health(db_path=db_file)
    assert health["status"] == "ok"
    assert health["existed_before_check"] is False
    assert health["exists_after_check"] is True
    assert database_exists(db_file)

    with duckdb_connection(db_path=db_file) as conn:
        conn.execute("CREATE TABLE env_probe (id INTEGER, label VARCHAR)")
        conn.execute("INSERT INTO env_probe VALUES (1, 'kjsl_ujjain')")
        row = conn.execute("SELECT id, label FROM env_probe").fetchone()
        assert row == (1, "kjsl_ujjain")


@pytest.mark.env
def test_duckdb_readonly_missing_raises(tmp_path: Path) -> None:
    """Verify read-only connection fails cleanly if the database file does not exist."""
    missing_db = tmp_path / "missing.duckdb"
    with pytest.raises(DatabaseConnectionError):
        with duckdb_connection(db_path=missing_db, read_only=True):
            pass


@pytest.mark.env
def test_logging_utility_levels_and_pii_redaction(tmp_path: Path) -> None:
    """Verify application and ingestion loggers emit cleanly and redact PII patterns."""
    app_log = tmp_path / "app.log"
    app_logger = get_logger(
        name="tests.env.app_logger",
        level="DEBUG",
        log_file=app_log,
        enable_file_handler=True,
    )
    app_logger.debug("Debug message")
    app_logger.info("Info message for citizen@example.com and 9876543210")
    app_logger.warning("Warning message")
    app_logger.error("Error message")

    ingestion_dir = tmp_path / "ingestion_logs"
    ing_logger = get_ingestion_logger(run_id="2026_12_test", level="INFO", log_dir=ingestion_dir)
    ing_logger.info("Ingestion probe completed")

    for handler in list(app_logger.handlers) + list(ing_logger.handlers):
        handler.flush()
        handler.close()
    app_logger.handlers.clear()
    ing_logger.handlers.clear()

    content = app_log.read_text(encoding="utf-8")
    assert "Debug message" in content
    assert "Warning message" in content
    assert "Error message" in content
    assert "[REDACTED_EMAIL]" in content
    assert "[REDACTED_PHONE]" in content
    assert "citizen@example.com" not in content
    assert "9876543210" not in content

    ing_log_file = ingestion_dir / "ingestion_2026_12_test.log"
    assert ing_log_file.is_file()
    assert "Ingestion probe completed" in ing_log_file.read_text(encoding="utf-8")
    assert logging.getLogger("tests.env.app_logger") is app_logger
