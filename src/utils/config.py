"""Centralized configuration management for CivicPulse.

Loads settings from environment variables (and an optional `.env` file) using
`python-dotenv` and validates them with `pydantic`. Relative paths are resolved
against the repository root so no machine-specific paths are hardcoded.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

PROJECT_ROOT: Path = Path(__file__).resolve().parents[2]

_VALID_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
_VALID_ENVS = {"development", "testing", "staging", "production"}


def _resolve_path(raw_path: str | Path, base_dir: Path = PROJECT_ROOT) -> Path:
    """Resolve a path relative to `base_dir` if it is not already absolute."""
    path = Path(raw_path)
    return path if path.is_absolute() else (base_dir / path).resolve()


class Settings(BaseModel):
    """Validated application configuration loaded from environment variables."""

    project_root: Path = Field(default=PROJECT_ROOT)
    app_name: str = Field(default="CivicPulse")
    app_env: str = Field(default="development")
    app_debug: bool = Field(default=False)
    log_level: str = Field(default="INFO")

    duckdb_path: Path = Field(default=PROJECT_ROOT / "data" / "warehouse" / "civicpulse.duckdb")

    data_raw_dir: Path = Field(default=PROJECT_ROOT / "data" / "raw")
    data_staging_dir: Path = Field(default=PROJECT_ROOT / "data" / "staging")
    data_validated_dir: Path = Field(default=PROJECT_ROOT / "data" / "validated")
    data_rejected_dir: Path = Field(default=PROJECT_ROOT / "data" / "rejected")
    data_processed_dir: Path = Field(default=PROJECT_ROOT / "data" / "processed")
    parquet_dir: Path = Field(default=PROJECT_ROOT / "data" / "processed")

    log_dir: Path = Field(default=PROJECT_ROOT / "logs")
    app_log_file: Path = Field(default=PROJECT_ROOT / "logs" / "civicpulse_app.log")
    ingestion_log_dir: Path = Field(default=PROJECT_ROOT / "logs" / "ingestion")

    reports_dir: Path = Field(default=PROJECT_ROOT / "reports")
    streamlit_server_port: int = Field(default=8501, ge=1, le=65535)

    @field_validator("app_env")
    @classmethod
    def _validate_app_env(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in _VALID_ENVS:
            raise ValueError(f"APP_ENV must be one of {sorted(_VALID_ENVS)}, got '{value}'.")
        return normalized

    @field_validator("log_level")
    @classmethod
    def _validate_log_level(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in _VALID_LOG_LEVELS:
            raise ValueError(
                f"LOG_LEVEL must be one of {sorted(_VALID_LOG_LEVELS)}, got '{value}'."
            )
        return normalized

    def ensure_directories(self) -> None:
        """Ensure runtime data, warehouse, log, and report directories exist."""
        directories = (
            self.duckdb_path.parent,
            self.data_raw_dir,
            self.data_staging_dir,
            self.data_validated_dir,
            self.data_rejected_dir,
            self.data_processed_dir,
            self.parquet_dir,
            self.log_dir,
            self.app_log_file.parent,
            self.ingestion_log_dir,
            self.reports_dir,
        )
        for directory in directories:
            directory.mkdir(parents=True, exist_ok=True)


def load_settings(env_file: Path | str | None = None) -> Settings:
    """Load and validate Settings from environment variables and optional `.env` file."""
    dotenv_path = _resolve_path(env_file) if env_file is not None else PROJECT_ROOT / ".env"
    if dotenv_path.exists():
        load_dotenv(dotenv_path=dotenv_path, override=False)

    def _env_path(key: str, default_rel: str) -> Path:
        raw_value = os.getenv(key, default_rel).strip()
        return _resolve_path(raw_value or default_rel)

    app_debug_raw = os.getenv("APP_DEBUG", "false").strip().lower()
    app_debug = app_debug_raw in {"1", "true", "yes", "on"}

    port_raw = os.getenv("STREAMLIT_SERVER_PORT", "8501").strip()

    return Settings(
        project_root=PROJECT_ROOT,
        app_name=os.getenv("APP_NAME", "CivicPulse").strip() or "CivicPulse",
        app_env=os.getenv("APP_ENV", "development"),
        app_debug=app_debug,
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        duckdb_path=_env_path("DUCKDB_PATH", "data/warehouse/civicpulse.duckdb"),
        data_raw_dir=_env_path("DATA_RAW_DIR", "data/raw"),
        data_staging_dir=_env_path("DATA_STAGING_DIR", "data/staging"),
        data_validated_dir=_env_path("DATA_VALIDATED_DIR", "data/validated"),
        data_rejected_dir=_env_path("DATA_REJECTED_DIR", "data/rejected"),
        data_processed_dir=_env_path("DATA_PROCESSED_DIR", "data/processed"),
        parquet_dir=_env_path("PARQUET_DIR", "data/processed"),
        log_dir=_env_path("LOG_DIR", "logs"),
        app_log_file=_env_path("APP_LOG_FILE", "logs/civicpulse_app.log"),
        ingestion_log_dir=_env_path("INGESTION_LOG_DIR", "logs/ingestion"),
        reports_dir=_env_path("REPORTS_DIR", "reports"),
        streamlit_server_port=int(port_raw),
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance for the current process."""
    return load_settings()


def clear_settings_cache() -> None:
    """Clear the cached Settings instance (useful in tests after env overrides)."""
    get_settings.cache_clear()
