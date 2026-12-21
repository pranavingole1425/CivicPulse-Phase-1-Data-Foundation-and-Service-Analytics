"""Monthly CSV ingestion pipeline for CivicPulse.

Supports loading any individual reporting month (`--month YYYY-MM`) in any order,
loading all available monthly files (`--all`), idempotent duplicate-month
protection, safe forced reprocessing, and combined Parquet consolidation.
"""

from __future__ import annotations

import hashlib
import os
import re
import time
from datetime import datetime
from pathlib import Path

import pandas as pd

from src.ingestion.run_logger import (
    IngestionRunRecord,
    has_successful_load,
    record_ingestion_run,
)
from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger
from src.validation.clean_csv import (
    CleanCsvResult,
    clean_monthly_csv,
    clean_targets_csv,
    export_cleaned_monthly_csv,
    export_cleaned_tanker_csv,
    load_cleaned_monthly_csv,
    write_cleaning_manifest,
)
from src.validation.schemas import TargetsSchema
from src.validation.validate_data import validate_monthly_dataframe  # noqa: F401

logger = get_logger(__name__)

_MONTH_FILE_PATTERN = re.compile(r"KJSL_complaints_(\d{4})_(\d{2})\.csv$", re.IGNORECASE)


def extract_reporting_month(file_path: Path) -> str:
    """Extract `YYYY-MM` reporting month from a monthly KJSL CSV filename."""
    match = _MONTH_FILE_PATTERN.search(file_path.name)
    if not match:
        raise ValueError(
            f"Cannot infer reporting month from filename '{file_path.name}'. "
            "Expected pattern 'KJSL_complaints_YYYY_MM.csv'."
        )
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid month '{month}' in filename '{file_path.name}'.")
    return f"{year:04d}-{month:02d}"


def compute_file_checksum(file_path: Path) -> str:
    """Compute SHA-256 hex digest for a raw CSV file."""
    hasher = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def discover_monthly_files(raw_dir: Path | None = None) -> dict[str, Path]:
    """Return `{YYYY-MM: Path}` mapping sorted chronologically."""
    target_dir = raw_dir or get_settings().data_raw_dir
    discovered: dict[str, Path] = {}
    if not target_dir.is_dir():
        return discovered

    for path in sorted(target_dir.glob("KJSL_complaints_*.csv")):
        if path.name.lower() == "kjsl_complaints_targets.csv":
            continue
        match = _MONTH_FILE_PATTERN.search(path.name)
        if match:
            month_key = f"{match.group(1)}-{match.group(2)}"
            discovered[month_key] = path
    return dict(sorted(discovered.items()))


def load_targets(targets_file: Path | None = None) -> pd.DataFrame:
    """Load and validate SLA targets from `KJSL_complaints_targets.csv`."""
    path = targets_file or get_settings().targets_file
    if not path.is_file():
        raise FileNotFoundError(f"Targets file not found: '{path}'.")
    df = pd.read_csv(path, encoding="utf-8-sig")
    df["COMP_TYPE"] = df["COMP_TYPE"].astype(str).str.strip().str.upper()
    df["CLOCK"] = df["CLOCK"].astype(str).str.strip().str.upper()
    TargetsSchema.validate(df)
    return df


def _load_existing_comp_nos(processed_dir: Path, exclude_month: str) -> set[str]:
    """Collect COMP_NO identifiers already loaded in other months."""
    comp_nos: set[str] = set()
    for pq in processed_dir.glob("validated_????-??.parquet"):
        month_tag = pq.stem.replace("validated_", "")
        if month_tag == exclude_month:
            continue
        df = pd.read_parquet(pq, columns=["comp_no"], memory_map=False)
        comp_nos.update(df["comp_no"].astype(str).tolist())
    return comp_nos


def _write_parquet_atomic(df: pd.DataFrame, target_path: Path) -> None:
    """Write a DataFrame to Parquet via temp file + atomic replace (Windows-safe)."""
    tmp_path = target_path.with_name(f".{target_path.name}.tmp")
    df.to_parquet(tmp_path, index=False)
    os.replace(tmp_path, target_path)


def export_data_quality_note(rejected_df: pd.DataFrame, settings: Settings) -> tuple[Path, Path]:
    """Write consolidated PII-free data quality summary CSV and Markdown note."""
    dq_dir = settings.reports_dir / "data_quality"
    dq_dir.mkdir(parents=True, exist_ok=True)
    summary_csv = dq_dir / "data_quality_summary.csv"
    note_md = dq_dir / "data_quality_note.md"

    if rejected_df.empty:
        summary_df = pd.DataFrame(
            columns=["reporting_month", "reason_code", "row_count", "sample_comp_nos"]
        )
    else:
        rows: list[dict[str, object]] = []
        for (month, code), grp in rejected_df.groupby(
            ["reporting_month", "reason_code"], sort=True
        ):
            samples = [c for c in grp["comp_no"].dropna().astype(str).tolist() if c][:3]
            rows.append(
                {
                    "reporting_month": str(month),
                    "reason_code": str(code),
                    "row_count": int(len(grp)),
                    "sample_comp_nos": ", ".join(samples),
                }
            )
        summary_df = pd.DataFrame(rows).sort_values(
            ["reporting_month", "row_count"], ascending=[True, False]
        )

    summary_df.to_csv(summary_csv, index=False)

    lines = [
        "# CivicPulse Phase 1 – Data Quality & Quarantine Note",
        "",
        f"- **Total Quarantined / Excluded Rows:** {len(rejected_df):,}",
        "",
    ]
    if not summary_df.empty:
        by_code = (
            summary_df.groupby("reason_code", as_index=False)["row_count"]
            .sum()
            .sort_values("row_count", ascending=False)
        )
        lines.extend(
            [
                "## Totals by Reason Code",
                "| Reason Code | Rows |",
                "| :--- | ---: |",
            ]
        )
        for r in by_code.itertuples(index=False):
            lines.append(f"| {r.reason_code} | {int(r.row_count):,} |")
        lines.extend(
            [
                "",
                "## Monthly Breakdown with Sample Complaint Numbers (Zero PII)",
                "| Reporting Month | Reason Code | Rows | Sample `COMP_NO` |",
                "| :--- | :--- | ---: | :--- |",
            ]
        )
        for r in summary_df.itertuples(index=False):
            lines.append(
                f"| {r.reporting_month} | {r.reason_code} | {int(r.row_count):,} | {r.sample_comp_nos} |"
            )
    note_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary_csv, note_md


def _consolidate_monthly_parquets(settings: Settings) -> tuple[Path, Path]:
    """Combine all per-month validated and rejected Parquets into consolidated outputs."""
    validated_parts = sorted(settings.data_processed_dir.glob("validated_????-??.parquet"))
    rejected_parts = sorted(settings.data_rejected_dir.glob("rejected_????-??.parquet"))

    validated_all_path = settings.data_processed_dir / "validated_complaints.parquet"
    rejected_all_path = settings.data_rejected_dir / "rejected_records.parquet"
    rejected_all_csv = settings.data_rejected_dir / "rejected_records.csv"

    if validated_parts:
        val_df = pd.concat(
            [pd.read_parquet(p, memory_map=False) for p in validated_parts], ignore_index=True
        )
        val_df = val_df.sort_values(["reg_dt", "comp_no"]).reset_index(drop=True)
        _write_parquet_atomic(val_df, validated_all_path)
    else:
        _write_parquet_atomic(pd.DataFrame(), validated_all_path)

    if rejected_parts:
        rej_df = pd.concat(
            [pd.read_parquet(p, memory_map=False) for p in rejected_parts], ignore_index=True
        )
        _write_parquet_atomic(rej_df, rejected_all_path)
        rej_df.to_csv(rejected_all_csv, index=False)
    else:
        rej_df = pd.DataFrame()
        _write_parquet_atomic(rej_df, rejected_all_path)
        rej_df.to_csv(rejected_all_csv, index=False)

    export_data_quality_note(rej_df, settings=settings)
    return validated_all_path, rejected_all_path


def _ingest_month_internal(
    reporting_month: str,
    settings: Settings | None = None,
    force_reprocess: bool = False,
    consolidate: bool = True,
) -> tuple[IngestionRunRecord, CleanCsvResult | None]:
    """Ingest, validate, and store a single reporting month (`YYYY-MM`).

    If the exact same file checksum was already loaded successfully and
    `force_reprocess` is False, skips mutation and records a `SKIPPED_ALREADY_LOADED`
    entry so reloading a month twice changes nothing.
    """
    cfg = settings or get_settings()
    cfg.ensure_directories()

    available = discover_monthly_files(cfg.data_raw_dir)
    if reporting_month not in available:
        raise FileNotFoundError(
            f"No raw CSV found for reporting month '{reporting_month}' in '{cfg.data_raw_dir}'."
        )

    csv_path = available[reporting_month]
    checksum = compute_file_checksum(csv_path)
    started_at = datetime.now()
    t0 = time.perf_counter()
    run_id = f"{reporting_month.replace('-', '_')}_{started_at.strftime('%Y%m%d_%H%M%S_%f')}"

    month_val_pq = cfg.data_processed_dir / f"validated_{reporting_month}.parquet"
    month_rej_pq = cfg.data_rejected_dir / f"rejected_{reporting_month}.parquet"
    month_rej_csv = cfg.data_rejected_dir / f"rejected_{reporting_month}.csv"
    month_clean_csv = cfg.data_validated_dir / f"cleaned_{csv_path.name}"
    month_tanker_csv = cfg.data_validated_dir / f"cleaned_tanker_requests_{reporting_month}.csv"

    if (
        not force_reprocess
        and month_val_pq.is_file()
        and month_rej_pq.is_file()
        and has_successful_load(reporting_month, checksum, db_path=cfg.duckdb_path)
    ):
        existing_val = pd.read_parquet(month_val_pq)
        existing_rej = pd.read_parquet(month_rej_pq)
        if not month_clean_csv.is_file():
            export_cleaned_monthly_csv(existing_val, month_clean_csv)
        if not month_tanker_csv.is_file():
            export_cleaned_tanker_csv(
                existing_rej, month_tanker_csv, rollup_zone7=cfg.rollup_zone7_subzones
            )
        elapsed = time.perf_counter() - t0
        record = IngestionRunRecord(
            run_id=run_id,
            reporting_month=reporting_month,
            file_name=csv_path.name,
            file_checksum=checksum,
            started_at=started_at,
            completed_at=datetime.now(),
            duration_seconds=elapsed,
            rows_read=len(existing_val) + len(existing_rej),
            rows_loaded=0,
            rows_rejected=0,
            status="SKIPPED_ALREADY_LOADED",
            notes="Checksum already loaded; data unchanged (idempotent skip).",
        )
        record_ingestion_run(record, settings=cfg)
        logger.info("Month %s already loaded (checksum match); skipped.", reporting_month)
        return record, None

    existing_comp_nos = _load_existing_comp_nos(
        cfg.data_processed_dir, exclude_month=reporting_month
    )
    clean_res, validated_df, rejected_df, quality_summary = clean_monthly_csv(
        csv_path=csv_path,
        settings=cfg,
        existing_comp_nos=existing_comp_nos,
        write_rejected=True,
    )
    rows_read = clean_res.raw_rows
    # Consume the cleaned per-month CSV into downstream Parquet storage
    cleaned_frame = load_cleaned_monthly_csv(Path(clean_res.cleaned_csv_path))
    if not cleaned_frame.empty:
        validated_df = cleaned_frame

    _write_parquet_atomic(validated_df, month_val_pq)
    _write_parquet_atomic(rejected_df, month_rej_pq)
    if not month_rej_csv.is_file():
        rejected_df.to_csv(month_rej_csv, index=False)
    if consolidate:
        _consolidate_monthly_parquets(cfg)

    elapsed = time.perf_counter() - t0
    status = "REPROCESSED" if force_reprocess else "SUCCESS"
    record = IngestionRunRecord(
        run_id=run_id,
        reporting_month=reporting_month,
        file_name=csv_path.name,
        file_checksum=checksum,
        started_at=started_at,
        completed_at=datetime.now(),
        duration_seconds=elapsed,
        rows_read=rows_read,
        rows_loaded=len(validated_df),
        rows_rejected=len(rejected_df),
        status=status,
        notes=(
            "Approved reprocess completed."
            if force_reprocess
            else "Monthly CSV ingested and reconciled."
        ),
    )
    record_ingestion_run(record, quality_summary=quality_summary, settings=cfg)
    logger.info(
        "Ingested %s: read=%d, loaded=%d, rejected=%d in %.3fs.",
        reporting_month,
        record.rows_read,
        record.rows_loaded,
        record.rows_rejected,
        elapsed,
    )
    return record, clean_res


def ingest_month(
    reporting_month: str,
    settings: Settings | None = None,
    force_reprocess: bool = False,
    consolidate: bool = True,
) -> IngestionRunRecord:
    """Ingest, validate, and store a single reporting month (`YYYY-MM`)."""
    record, _ = _ingest_month_internal(
        reporting_month=reporting_month,
        settings=settings,
        force_reprocess=force_reprocess,
        consolidate=consolidate,
    )
    return record


def ingest_all_months(
    settings: Settings | None = None,
    force_reprocess: bool = False,
) -> list[IngestionRunRecord]:
    """Ingest all discovered monthly raw CSV files in chronological order."""
    cfg = settings or get_settings()
    available = discover_monthly_files(cfg.data_raw_dir)
    if not available:
        raise FileNotFoundError(
            f"No KJSL_complaints_YYYY_MM.csv files found in '{cfg.data_raw_dir}'."
        )

    results: list[IngestionRunRecord] = []
    clean_results: list[CleanCsvResult] = []
    changed = False
    for month_key in sorted(available):
        rec, clean_res = _ingest_month_internal(
            reporting_month=month_key,
            settings=cfg,
            force_reprocess=force_reprocess,
            consolidate=False,
        )
        results.append(rec)
        if clean_res is not None:
            clean_results.append(clean_res)
        if rec.status in {"SUCCESS", "REPROCESSED"}:
            changed = True

    consolidated_val = cfg.data_processed_dir / "validated_complaints.parquet"
    if changed or not consolidated_val.is_file():
        _consolidate_monthly_parquets(cfg)

    manifest_csv = cfg.data_validated_dir / "cleaning_manifest.csv"
    if len(clean_results) == len(available):
        all_manifest = (
            [clean_targets_csv(cfg.targets_file, settings=cfg)]
            if cfg.targets_file.is_file()
            else []
        ) + clean_results
        write_cleaning_manifest(all_manifest, settings=cfg)
    elif not manifest_csv.is_file():
        from src.validation.clean_csv import clean_all_csvs

        clean_all_csvs(settings=cfg, write_rejected=False)
    return results
