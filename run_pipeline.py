"""One-command end-to-end pipeline entrypoint for CivicPulse Phase 1.

Supports:
    python run_pipeline.py                  # Full rebuild when raw CSVs exist, readiness check otherwise
    python run_pipeline.py --all            # Rebuild all discovered monthly CSVs end-to-end
    python run_pipeline.py --month 2025-11  # Ingest a specific reporting month and refresh warehouse
    python run_pipeline.py --force-reprocess --all

Organizes execution into clear stages, logs timestamps and metrics to console
and `APP_LOG_FILE`, enforces `rows_read == rows_loaded + rows_rejected`, and
returns a non-zero exit code on any stage failure.
"""

from __future__ import annotations

import argparse
import importlib
import logging
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.database.connection import DatabaseConnectionError, check_database_health  # noqa: E402
from src.database.create_tables import build_warehouse  # noqa: E402
from src.ingestion.load_data import (  # noqa: E402
    discover_monthly_files,
    ingest_all_months,
    ingest_month,
)
from src.reporting.findings_report import generate_management_findings_report  # noqa: E402
from src.reporting.monthly_return import (  # noqa: E402
    export_monthly_return_bundle,
    file_all_available_snapshots,
)
from src.reporting.weekly_report import export_weekly_report_bundle  # noqa: E402
from src.transformation.transform import transform_complaints  # noqa: E402
from src.utils.config import Settings, clear_settings_cache, load_settings  # noqa: E402
from src.utils.logger import get_logger  # noqa: E402

_MIN_PYTHON_VERSION: tuple[int, int] = (3, 11)

_CORE_PACKAGES: tuple[str, ...] = (
    "duckdb",
    "pandas",
    "polars",
    "pyarrow",
    "pandera",
    "pydantic",
    "dotenv",
    "numpy",
    "streamlit",
    "plotly",
    "openpyxl",
    "fpdf",
)

_PROJECT_MODULES: tuple[str, ...] = (
    "src.utils.config",
    "src.utils.logger",
    "src.database.connection",
    "src.database.create_tables",
    "src.ingestion.load_data",
    "src.ingestion.run_logger",
    "src.validation.schemas",
    "src.validation.validate_data",
    "src.transformation.transform",
    "src.analytics.complaint_metrics",
    "src.analytics.sla_metrics",
    "src.analytics.incident_metrics",
    "src.analytics.backlog_metrics",
    "src.reporting.monthly_return",
    "src.reporting.weekly_report",
    "src.reporting.findings_report",
)


class PipelineStageError(RuntimeError):
    """Raised when an individual pipeline stage fails validation or execution."""


@dataclass(frozen=True)
class StageResult:
    """Captured outcome of a single pipeline stage."""

    stage_number: int
    name: str
    status: str
    duration_seconds: float
    detail: str


def _create_bootstrap_logger() -> logging.Logger:
    """Create a console-only fallback logger for errors occurring before config loads."""
    bootstrap = logging.getLogger("civicpulse.pipeline.bootstrap")
    bootstrap.setLevel(logging.INFO)
    bootstrap.propagate = False
    if not bootstrap.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        bootstrap.addHandler(handler)
    return bootstrap


def _stage_configuration(
    env_file: Path | str | None,
    db_path_override: str | None,
) -> tuple[Settings, str]:
    """Stage 1: Load and validate configuration and ensure runtime directories exist."""
    if env_file is not None:
        resolved_env = Path(env_file)
        if not resolved_env.is_absolute():
            resolved_env = (PROJECT_ROOT / resolved_env).resolve()
        if not resolved_env.is_file():
            raise PipelineStageError(f"Specified environment file not found: '{resolved_env}'.")
        env_arg: Path | None = resolved_env
    else:
        env_arg = None

    clear_settings_cache()
    try:
        settings = load_settings(env_file=env_arg)
        if db_path_override is not None:
            override_p = Path(db_path_override)
            settings = settings.model_copy(
                update={
                    "duckdb_path": override_p
                    if override_p.is_absolute()
                    else (PROJECT_ROOT / override_p).resolve()
                }
            )
        settings.ensure_directories()
    except (ValidationError, ValueError, OSError) as exc:
        raise PipelineStageError(f"Configuration initialization failed: {exc}") from exc

    return settings, (
        f"env={settings.app_env}, log_level={settings.log_level}, "
        f"warehouse={settings.duckdb_path.name}, sla_stop={settings.sla_clock_stop}"
    )


def _stage_environment(settings: Settings) -> str:
    """Stage 2: Verify Python 3.11+ runtime, dependencies, and filesystem access."""
    if sys.version_info[:2] < _MIN_PYTHON_VERSION:
        raise PipelineStageError(
            f"Python 3.11+ is required, found {sys.version_info.major}.{sys.version_info.minor}."
        )

    missing_packages: list[str] = []
    for pkg in _CORE_PACKAGES:
        try:
            importlib.import_module(pkg)
        except ImportError:
            missing_packages.append(pkg)

    if missing_packages:
        raise PipelineStageError(
            f"Missing required Python packages: {', '.join(missing_packages)}. "
            "Run 'pip install -r requirements.txt'."
        )

    missing_modules: list[str] = []
    for mod in _PROJECT_MODULES:
        try:
            importlib.import_module(mod)
        except ImportError:
            missing_modules.append(mod)

    if missing_modules:
        raise PipelineStageError(
            f"Failed to import CivicPulse modules: {', '.join(missing_modules)}"
        )

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=settings.log_dir,
            prefix=".pipeline_probe_",
            suffix=".tmp",
            delete=True,
        ) as probe:
            probe.write("ok")
            probe.flush()
    except OSError as exc:
        raise PipelineStageError(
            f"Filesystem write check failed in '{settings.log_dir}': {exc}"
        ) from exc

    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    return (
        f"Python {py_ver}, {len(_CORE_PACKAGES)} packages & {len(_PROJECT_MODULES)} "
        "project modules verified"
    )


def _stage_database(settings: Settings) -> str:
    """Stage 3: Verify DuckDB connectivity and basic SQL execution."""
    try:
        health = check_database_health(db_path=settings.duckdb_path)
    except (DatabaseConnectionError, OSError) as exc:
        raise PipelineStageError(f"DuckDB connectivity check failed: {exc}") from exc

    return f"DuckDB {health['duckdb_version']} connected ({Path(health['database_path']).name})"


def _stage_ingestion_and_validation(
    settings: Settings,
    month: str | None,
    run_all: bool,
    force_reprocess: bool,
    require_raw_data: bool,
) -> tuple[bool, str]:
    """Stage 4: Ingest and validate raw monthly CSV(s) into Parquet."""
    discovered = discover_monthly_files(settings.data_raw_dir)
    if not discovered:
        has_validated = (settings.data_processed_dir / "validated_complaints.parquet").is_file()
        if require_raw_data or month is not None or (run_all and not has_validated):
            raise PipelineStageError(
                f"No raw KJSL_complaints_YYYY_MM.csv files found in '{settings.data_raw_dir}'."
            )
        if has_validated:
            return (
                False,
                "0 raw CSVs in data/raw; using PII-free validated_complaints.parquet",
            )
        return False, "0 raw monthly files in data/raw (readiness mode; skipped data load)"

    if month is not None:
        if month not in discovered:
            raise PipelineStageError(
                f"Requested month '{month}' not found in '{settings.data_raw_dir}'. "
                f"Available: {sorted(discovered)}"
            )
        runs = [ingest_month(month, settings=settings, force_reprocess=force_reprocess)]
    else:
        runs = ingest_all_months(settings=settings, force_reprocess=force_reprocess)

    total_read = sum(r.rows_read for r in runs)
    total_loaded = sum(r.rows_loaded for r in runs)
    total_rejected = sum(r.rows_rejected for r in runs)
    skipped = sum(1 for r in runs if r.status == "SKIPPED_ALREADY_LOADED")
    return True, (
        f"{len(runs)} month(s) processed (skipped={skipped}): "
        f"read={total_read}, loaded={total_loaded}, rejected={total_rejected}"
    )


def _stage_transform_and_warehouse(settings: Settings, has_data: bool) -> str:
    """Stage 5: Transform validated Parquet, group incidents, and build DuckDB warehouse."""
    if (
        not has_data
        and not (settings.data_processed_dir / "validated_complaints.parquet").is_file()
    ):
        return "Skipped warehouse build (no raw/validated datasets present)"

    fact_complaints, fact_incidents = transform_complaints(settings=settings)
    counts = build_warehouse(settings=settings)
    return (
        f"fact_complaints={len(fact_complaints)}, fact_incidents={len(fact_incidents)}, "
        f"daily_service_metrics={counts['daily_service_metrics']}"
    )


def _stage_reporting(settings: Settings, has_data: bool, skip_reports: bool) -> str:
    """Stage 6: File immutable regulatory snapshots and generate weekly/findings reports."""
    if skip_reports:
        return "Skipped reporting (--skip-reports set)"
    if not has_data and not (settings.data_processed_dir / "fact_complaints.parquet").is_file():
        return "Skipped reporting (no warehouse data present)"

    newly_filed = file_all_available_snapshots(settings=settings)
    from src.reporting.monthly_return import list_filed_months

    filed_df = list_filed_months(db_path=settings.duckdb_path)
    filed_months = filed_df["reporting_month"].tolist() if not filed_df.empty else []
    for reporting_month in filed_months:
        export_monthly_return_bundle(reporting_month, settings=settings)

    # Latest 7-day window in dataset (2026-10-25..2026-10-31 when 2026-10 is present)
    with check_latest_week_end(settings) as week_end_str:
        export_weekly_report_bundle(week_end_str, settings=settings)

    findings = generate_management_findings_report(settings=settings)
    return (
        f"Snapshots newly filed={len(newly_filed)}, monthly bundles exported={len(filed_months)}, "
        f"weekly bundle exported, findings report generated ({len(findings['charts'])} charts)"
    )


class _WeekEndResolver:
    """Context helper resolving the latest date in `fact_complaints` for weekly export."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def __enter__(self) -> str:
        from src.database.connection import duckdb_connection

        with duckdb_connection(db_path=self._settings.duckdb_path, read_only=True) as conn:
            row = conn.execute("SELECT MAX(reg_date) FROM fact_complaints").fetchone()
        if row and row[0] is not None:
            return str(row[0])
        return "2026-10-31"

    def __exit__(self, *args: object) -> None:
        return None


def check_latest_week_end(settings: Settings) -> _WeekEndResolver:
    """Resolve the latest date in `fact_complaints` for default weekly reporting."""
    return _WeekEndResolver(settings)


def _run_stage(
    stage_number: int,
    name: str,
    action: Callable[[], Any],
    logger_obj: logging.Logger,
) -> tuple[StageResult, Any]:
    """Execute a pipeline stage, measuring duration and capturing failures."""
    logger_obj.info("Starting Stage %d: %s", stage_number, name)
    started = time.perf_counter()
    try:
        output = action()
        elapsed = time.perf_counter() - started
        detail = output[1] if isinstance(output, tuple) else str(output)
        result = StageResult(
            stage_number=stage_number,
            name=name,
            status="PASS",
            duration_seconds=elapsed,
            detail=detail,
        )
        logger_obj.info("Completed Stage %d (%s) in %.3fs: %s", stage_number, name, elapsed, detail)
        return result, output
    except Exception as exc:
        elapsed = time.perf_counter() - started
        logger_obj.error("Stage %d (%s) failed after %.3fs: %s", stage_number, name, elapsed, exc)
        result = StageResult(
            stage_number=stage_number,
            name=name,
            status="FAIL",
            duration_seconds=elapsed,
            detail=str(exc),
        )
        return result, None


def _print_summary(results: Sequence[StageResult], total_seconds: float, succeeded: bool) -> None:
    """Display human-readable pipeline execution status on stdout."""
    print("\n=== CivicPulse Pipeline Execution Summary ===")
    for item in results:
        print(
            f"[{item.status}] Stage {item.stage_number}: {item.name} "
            f"({item.duration_seconds:.3f}s) - {item.detail}"
        )
    overall = "SUCCESS" if succeeded else "FAILED"
    print(f"Overall Status: {overall} | Total Duration: {total_seconds:.3f}s")


def run_pipeline(
    env_file: Path | str | None = None,
    db_path: str | None = None,
    require_raw_data: bool = False,
    month: str | None = None,
    run_all: bool = False,
    force_reprocess: bool = False,
    skip_reports: bool = False,
    clean_only: bool = False,
) -> int:
    """Run all CivicPulse pipeline stages in sequence and return an exit code."""
    pipeline_start = time.perf_counter()
    bootstrap_logger = _create_bootstrap_logger()
    results: list[StageResult] = []

    stage1_result, stage1_output = _run_stage(
        1,
        "Configuration & Directories",
        lambda: _stage_configuration(env_file=env_file, db_path_override=db_path),
        bootstrap_logger,
    )
    results.append(stage1_result)
    if stage1_result.status != "PASS" or stage1_output is None:
        _print_summary(results, time.perf_counter() - pipeline_start, succeeded=False)
        return 1

    settings: Settings = stage1_output[0]
    pipe_logger = get_logger(
        "civicpulse.pipeline",
        level=settings.log_level,
        log_file=settings.app_log_file,
        enable_file_handler=True,
    )
    pipe_logger.info(
        "CivicPulse pipeline initialized (app=%s, env=%s).",
        settings.app_name,
        settings.app_env,
    )

    for stage_num, stage_name, stage_fn in (
        (2, "Environment & Dependencies", lambda: _stage_environment(settings)),
        (3, "Database Connectivity", lambda: _stage_database(settings)),
    ):
        result, _ = _run_stage(stage_num, stage_name, stage_fn, pipe_logger)
        results.append(result)
        if result.status != "PASS":
            _print_summary(results, time.perf_counter() - pipeline_start, succeeded=False)
            return 1

    if clean_only:
        from src.validation.clean_csv import clean_all_csvs

        clean_result, _ = _run_stage(
            4,
            "Per-File CSV Cleaning",
            lambda: (
                lambda summary: (
                    f"Cleaned {summary['files_cleaned']} CSVs "
                    f"(raw={summary['total_raw_rows']}, cleaned={summary['total_cleaned_rows']}, "
                    f"rejected={summary['total_rejected_rows']})"
                )
            )(clean_all_csvs(settings=settings, write_rejected=True)),
            pipe_logger,
        )
        results.append(clean_result)
        _print_summary(
            results,
            time.perf_counter() - pipeline_start,
            succeeded=(clean_result.status == "PASS"),
        )
        return 0 if clean_result.status == "PASS" else 1

    stage4_result, stage4_out = _run_stage(
        4,
        "Ingestion & Validation",
        lambda: _stage_ingestion_and_validation(
            settings=settings,
            month=month,
            run_all=run_all,
            force_reprocess=force_reprocess,
            require_raw_data=require_raw_data,
        ),
        pipe_logger,
    )
    results.append(stage4_result)
    if stage4_result.status != "PASS" or stage4_out is None:
        _print_summary(results, time.perf_counter() - pipeline_start, succeeded=False)
        return 1

    has_data = bool(stage4_out[0])

    for stage_num, stage_name, stage_fn in (
        (
            5,
            "Transformation & DuckDB Warehouse",
            lambda: _stage_transform_and_warehouse(settings, has_data=has_data),
        ),
        (
            6,
            "Regulatory, Weekly & Findings Reports",
            lambda: _stage_reporting(settings, has_data=has_data, skip_reports=skip_reports),
        ),
    ):
        result, _ = _run_stage(stage_num, stage_name, stage_fn, pipe_logger)
        results.append(result)
        if result.status != "PASS":
            _print_summary(results, time.perf_counter() - pipeline_start, succeeded=False)
            return 1

    total_elapsed = time.perf_counter() - pipeline_start
    pipe_logger.info("CivicPulse pipeline completed successfully in %.3fs.", total_elapsed)
    _print_summary(results, total_elapsed, succeeded=True)
    return 0


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line options for the CivicPulse pipeline."""
    parser = argparse.ArgumentParser(
        description="Run the CivicPulse Phase 1 end-to-end data & analytics pipeline."
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--month",
        type=str,
        default=None,
        help="Ingest a specific reporting month (YYYY-MM, e.g. 2025-11) and refresh warehouse.",
    )
    group.add_argument(
        "--all",
        action="store_true",
        help="Ingest and rebuild all discovered monthly CSV files end-to-end.",
    )
    parser.add_argument(
        "--force-reprocess",
        action="store_true",
        help="Force reprocessing of already-loaded monthly CSVs (approved corrections).",
    )
    parser.add_argument(
        "--clean-only",
        action="store_true",
        help="Clean every raw CSV file separately into data/validated/ and exit.",
    )
    parser.add_argument(
        "--skip-reports",
        action="store_true",
        help="Skip exporting regulatory, weekly, and management findings reports.",
    )
    parser.add_argument(
        "--env-file",
        type=str,
        default=None,
        help="Optional path to a .env configuration file (defaults to project .env).",
    )
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Optional DuckDB file path override (defaults to configured DUCKDB_PATH).",
    )
    parser.add_argument(
        "--require-raw-data",
        action="store_true",
        help="Fail Stage 4 if no raw monthly CSV files are present in data/raw.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint returning process exit code (0 on success, non-zero on failure)."""
    args = parse_args(argv)
    return run_pipeline(
        env_file=args.env_file,
        db_path=args.db_path,
        require_raw_data=args.require_raw_data,
        month=args.month,
        run_all=args.all,
        force_reprocess=args.force_reprocess,
        skip_reports=args.skip_reports,
        clean_only=args.clean_only,
    )


if __name__ == "__main__":
    raise SystemExit(main())
