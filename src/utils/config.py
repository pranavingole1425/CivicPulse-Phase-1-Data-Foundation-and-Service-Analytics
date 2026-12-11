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
_VALID_SLA_CLOCK_STOPS = {
    "resolved_dt_client",
    "close_dt",
    "resolved_dt",
    "resolved_dt_if_valid_else_close_dt",
}
_VALID_INCIDENT_RES_RULES = {"threshold_90_pct", "last_resolved", "first_resolved"}
_VALID_CLOCK_TYPES = {"24X7", "WORKING"}


def _resolve_path(raw_path: str | Path, base_dir: Path = PROJECT_ROOT) -> Path:
    """Resolve a path relative to `base_dir` if it is not already absolute."""
    path = Path(raw_path)
    return path if path.is_absolute() else (base_dir / path).resolve()


def _parse_bool(raw: str, default: bool) -> bool:
    """Parse common boolean string flags from environment variables."""
    cleaned = raw.strip().lower()
    if not cleaned:
        return default
    return cleaned in {"1", "true", "yes", "on"}


class Settings(BaseModel):
    """Validated application and business-rule configuration loaded from environment."""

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

    targets_file: Path = Field(
        default=PROJECT_ROOT / "data" / "raw" / "KJSL_complaints_targets.csv"
    )
    holidays_file: Path | None = Field(default=None)

    log_dir: Path = Field(default=PROJECT_ROOT / "logs")
    app_log_file: Path = Field(default=PROJECT_ROOT / "logs" / "civicpulse_app.log")
    ingestion_log_dir: Path = Field(default=PROJECT_ROOT / "logs" / "ingestion")

    reports_dir: Path = Field(default=PROJECT_ROOT / "reports")
    snapshots_dir: Path = Field(default=PROJECT_ROOT / "reports" / "regulatory" / "snapshots")
    streamlit_server_port: int = Field(default=8501, ge=1, le=65535)

    # REST API deployment settings
    api_host: str = Field(default="0.0.0.0")
    api_port: int = Field(default=8000, ge=1, le=65535)
    api_workers: int = Field(default=1, ge=1)
    api_cors_origins: str = Field(default="*")

    # Configurable business rules aligned with confirmed client clarifications & pending items
    sla_clock_stop: str = Field(default="resolved_dt_client")
    incident_window_hours: float = Field(default=6.0, gt=0.0)
    incident_resolution_rule: str = Field(default="threshold_90_pct")
    incident_resolution_threshold: float = Field(default=0.90, gt=0.0, le=1.0)
    contaminated_water_clock: str = Field(default="24X7")
    include_tanker_requests: bool = Field(default=False)
    normalize_september_utc_offset: bool = Field(default=True)
    rollup_zone7_subzones: bool = Field(default=False)
    working_hours_start: str = Field(default="10:00")
    working_hours_end: str = Field(default="17:30")
    as_of_timestamp: str | None = Field(default="2026-11-01 00:00:00")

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

    @field_validator("sla_clock_stop")
    @classmethod
    def _validate_sla_clock_stop(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in _VALID_SLA_CLOCK_STOPS:
            raise ValueError(
                f"SLA_CLOCK_STOP must be one of {sorted(_VALID_SLA_CLOCK_STOPS)}, got '{value}'."
            )
        return normalized

    @field_validator("incident_resolution_rule")
    @classmethod
    def _validate_incident_resolution_rule(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in _VALID_INCIDENT_RES_RULES:
            raise ValueError(
                f"INCIDENT_RESOLUTION_RULE must be one of {sorted(_VALID_INCIDENT_RES_RULES)}, "
                f"got '{value}'."
            )
        return normalized

    @field_validator("contaminated_water_clock")
    @classmethod
    def _validate_contaminated_water_clock(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in _VALID_CLOCK_TYPES:
            raise ValueError(
                f"CONTAMINATED_WATER_CLOCK must be one of {sorted(_VALID_CLOCK_TYPES)}, "
                f"got '{value}'."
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
            self.reports_dir / "management",
            self.reports_dir / "regulatory",
            self.reports_dir / "data_quality",
            self.snapshots_dir,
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

    holidays_raw = os.getenv("HOLIDAYS_FILE", "").strip()
    holidays_path = _resolve_path(holidays_raw) if holidays_raw else None

    as_of_raw = os.getenv("AS_OF_TIMESTAMP", "2026-11-01 00:00:00").strip()
    as_of_val = as_of_raw if as_of_raw else None

    port_raw = os.getenv("STREAMLIT_SERVER_PORT", "8501").strip()
    window_raw = os.getenv("INCIDENT_WINDOW_HOURS", "6.0").strip()

    return Settings(
        project_root=PROJECT_ROOT,
        app_name=os.getenv("APP_NAME", "CivicPulse").strip() or "CivicPulse",
        app_env=os.getenv("APP_ENV", "development"),
        app_debug=_parse_bool(os.getenv("APP_DEBUG", "false"), False),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        duckdb_path=_env_path("DUCKDB_PATH", "data/warehouse/civicpulse.duckdb"),
        data_raw_dir=_env_path("DATA_RAW_DIR", "data/raw"),
        data_staging_dir=_env_path("DATA_STAGING_DIR", "data/staging"),
        data_validated_dir=_env_path("DATA_VALIDATED_DIR", "data/validated"),
        data_rejected_dir=_env_path("DATA_REJECTED_DIR", "data/rejected"),
        data_processed_dir=_env_path("DATA_PROCESSED_DIR", "data/processed"),
        parquet_dir=_env_path("PARQUET_DIR", "data/processed"),
        targets_file=_env_path("TARGETS_FILE", "data/raw/KJSL_complaints_targets.csv"),
        holidays_file=holidays_path,
        log_dir=_env_path("LOG_DIR", "logs"),
        app_log_file=_env_path("APP_LOG_FILE", "logs/civicpulse_app.log"),
        ingestion_log_dir=_env_path("INGESTION_LOG_DIR", "logs/ingestion"),
        reports_dir=_env_path("REPORTS_DIR", "reports"),
        snapshots_dir=_env_path("SNAPSHOTS_DIR", "reports/regulatory/snapshots"),
        streamlit_server_port=int(port_raw),
        api_host=os.getenv("API_HOST", "0.0.0.0").strip() or "0.0.0.0",
        api_port=int(os.getenv("API_PORT", "8000").strip() or "8000"),
        api_workers=int(os.getenv("API_WORKERS", "1").strip() or "1"),
        api_cors_origins=os.getenv("API_CORS_ORIGINS", "*").strip() or "*",
        sla_clock_stop=os.getenv("SLA_CLOCK_STOP", "resolved_dt_client"),
        incident_window_hours=float(window_raw),
        incident_resolution_rule=os.getenv("INCIDENT_RESOLUTION_RULE", "threshold_90_pct"),
        incident_resolution_threshold=float(
            os.getenv("INCIDENT_RESOLUTION_THRESHOLD", "0.90").strip() or "0.90"
        ),
        contaminated_water_clock=os.getenv("CONTAMINATED_WATER_CLOCK", "24X7"),
        include_tanker_requests=_parse_bool(os.getenv("INCLUDE_TANKER_REQUESTS", "false"), False),
        normalize_september_utc_offset=_parse_bool(
            os.getenv("NORMALIZE_SEPTEMBER_UTC_OFFSET", "true"), True
        ),
        rollup_zone7_subzones=_parse_bool(os.getenv("ROLLUP_ZONE7_SUBZONES", "false"), False),
        working_hours_start=os.getenv("WORKING_HOURS_START", "10:00").strip() or "10:00",
        working_hours_end=os.getenv("WORKING_HOURS_END", "17:30").strip() or "17:30",
        as_of_timestamp=as_of_val,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached Settings instance for the current process."""
    return load_settings()


def clear_settings_cache() -> None:
    """Clear the cached Settings instance (useful in tests after env overrides)."""
    get_settings.cache_clear()
