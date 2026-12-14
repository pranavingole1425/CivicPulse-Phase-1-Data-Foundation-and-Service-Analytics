"""Per-file CSV cleaning module for CivicPulse.

Cleans every raw CSV file in `data/raw/` individually into PII-free, normalized,
validated CSV files in `data/validated/` alongside a per-file cleaning manifest
(`cleaning_manifest.csv`) and human-readable summary (`cleaning_report.md`).
"""

from __future__ import annotations

import hashlib
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger
from src.validation.schemas import TargetsSchema
from src.validation.validate_data import (
    normalize_locality,
    normalize_zone,
    validate_monthly_dataframe,
)

logger = get_logger(__name__)

_MONTH_FILE_PATTERN = re.compile(r"KJSL_complaints_(\d{4})_(\d{2})\.csv$", re.IGNORECASE)


@dataclass(frozen=True)
class CleanCsvResult:
    """Audit summary produced after cleaning a single raw CSV file."""

    file_name: str
    file_kind: str
    reporting_month: str
    source_path: str
    cleaned_csv_path: str
    rejected_csv_path: str
    tanker_csv_path: str
    source_sha256: str
    cleaned_sha256: str
    raw_rows: int
    cleaned_rows: int
    rejected_rows: int
    tanker_rows: int
    acceptance_rate_pct: float
    category_variants_normalized: int
    zone_variants_normalized: int
    locality_variants_normalized: int
    status_variants_normalized: int
    unallocated_zone_rows: int
    test_rows_removed: int
    billing_rows_excluded: int
    duplicate_rows_removed: int
    close_before_open_rows: int
    tz_adjusted_rows: int
    resolved_before_reg_rows: int


def _sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest for a file."""
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _write_csv_atomic(df: pd.DataFrame, target_path: Path) -> str:
    """Write a DataFrame to CSV atomically and return its SHA-256 digest."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.tmp")
    df.to_csv(tmp_path, index=False, encoding="utf-8")
    os.replace(tmp_path, target_path)
    return _sha256_file(target_path)


def _format_datetime_columns_for_csv(df: pd.DataFrame) -> pd.DataFrame:
    """Format timestamp columns as clean ISO strings (`YYYY-MM-DD HH:MM:SS`) for CSV export."""
    out = df.copy()
    for col in ("reg_dt", "close_dt", "resolved_dt"):
        if col not in out.columns:
            continue
        series = pd.to_datetime(out[col], errors="coerce")
        out[col] = series.dt.strftime("%Y-%m-%d %H:%M:%S").fillna("")
    return out


def export_cleaned_monthly_csv(validated_df: pd.DataFrame, target_csv: Path) -> str:
    """Write a cleaned, PII-free monthly complaint DataFrame to CSV."""
    formatted = _format_datetime_columns_for_csv(validated_df)
    return _write_csv_atomic(formatted, target_csv)


def export_cleaned_tanker_csv(
    rejected_df: pd.DataFrame,
    target_csv: Path,
    *,
    rollup_zone7: bool = False,
) -> int:
    """Extract excluded `TANKER REQUEST` rows into a clean, PII-free per-month CSV."""
    columns = [
        "comp_no",
        "reporting_month",
        "zone_name",
        "zone_group",
        "raw_zone",
        "locality",
        "status",
        "primary_source",
        "raw_reg_dt",
        "raw_close_dt",
    ]
    if rejected_df.empty or "reason_code" not in rejected_df.columns:
        _write_csv_atomic(pd.DataFrame(columns=columns), target_csv)
        return 0

    tanker_rows = rejected_df[rejected_df["reason_code"] == "EXCLUDED_TANKER_REQUEST"]
    if tanker_rows.empty:
        _write_csv_atomic(pd.DataFrame(columns=columns), target_csv)
        return 0

    records: list[dict[str, str]] = []
    for row in tanker_rows.itertuples(index=False):
        raw_zone = str(getattr(row, "raw_zone", "") or "").strip()
        zone_name, zone_group = normalize_zone(raw_zone, rollup_zone7=rollup_zone7)
        records.append(
            {
                "comp_no": str(getattr(row, "comp_no", "") or "").strip(),
                "reporting_month": str(getattr(row, "reporting_month", "") or "").strip(),
                "zone_name": zone_name,
                "zone_group": zone_group,
                "raw_zone": raw_zone,
                "locality": normalize_locality(getattr(row, "raw_locality", "")),
                "status": str(getattr(row, "raw_status", "") or "").strip().upper(),
                "primary_source": str(getattr(row, "raw_source", "") or "").strip().upper(),
                "raw_reg_dt": str(getattr(row, "raw_reg_dt", "") or "").strip(),
                "raw_close_dt": str(getattr(row, "raw_close_dt", "") or "").strip(),
            }
        )

    out_df = pd.DataFrame(records, columns=columns)
    _write_csv_atomic(out_df, target_csv)
    return len(out_df)


def clean_targets_csv(
    targets_path: Path | None = None,
    settings: Settings | None = None,
) -> CleanCsvResult:
    """Clean and validate `KJSL_complaints_targets.csv` into `data/validated/`."""
    cfg = settings or get_settings()
    cfg.ensure_directories()
    src_path = targets_path or cfg.targets_file
    if not src_path.is_file():
        raise FileNotFoundError(f"Targets CSV not found: '{src_path}'.")

    raw_df = pd.read_csv(src_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")
    cleaned_df = raw_df.copy()
    cleaned_df["COMP_TYPE"] = cleaned_df["COMP_TYPE"].astype(str).str.strip().str.upper()
    cleaned_df["CLOCK"] = cleaned_df["CLOCK"].astype(str).str.strip().str.upper()
    cleaned_df["TIME_ALLOWED_HRS"] = pd.to_numeric(
        cleaned_df["TIME_ALLOWED_HRS"].astype(str).str.strip(), errors="raise"
    ).astype(int)
    TargetsSchema.validate(cleaned_df)

    out_csv = cfg.data_validated_dir / f"cleaned_{src_path.name}"
    cleaned_sha = _write_csv_atomic(cleaned_df, out_csv)

    return CleanCsvResult(
        file_name=src_path.name,
        file_kind="sla_targets",
        reporting_month="ALL",
        source_path=str(src_path),
        cleaned_csv_path=str(out_csv),
        rejected_csv_path="",
        tanker_csv_path="",
        source_sha256=_sha256_file(src_path),
        cleaned_sha256=cleaned_sha,
        raw_rows=len(raw_df),
        cleaned_rows=len(cleaned_df),
        rejected_rows=0,
        tanker_rows=0,
        acceptance_rate_pct=100.0 if len(raw_df) > 0 else 0.0,
        category_variants_normalized=int((raw_df["COMP_TYPE"] != cleaned_df["COMP_TYPE"]).sum()),
        zone_variants_normalized=0,
        locality_variants_normalized=0,
        status_variants_normalized=0,
        unallocated_zone_rows=0,
        test_rows_removed=0,
        billing_rows_excluded=0,
        duplicate_rows_removed=0,
        close_before_open_rows=0,
        tz_adjusted_rows=0,
        resolved_before_reg_rows=0,
    )


def _infer_reporting_month(csv_path: Path) -> str:
    """Extract `YYYY-MM` from `KJSL_complaints_YYYY_MM.csv`."""
    match = _MONTH_FILE_PATTERN.search(csv_path.name)
    if not match:
        raise ValueError(
            f"Cannot infer reporting month from filename '{csv_path.name}'. "
            "Expected pattern 'KJSL_complaints_YYYY_MM.csv'."
        )
    year, month = int(match.group(1)), int(match.group(2))
    if not 1 <= month <= 12:
        raise ValueError(f"Invalid month '{month}' in filename '{csv_path.name}'.")
    return f"{year:04d}-{month:02d}"


def clean_monthly_csv(
    csv_path: Path,
    settings: Settings | None = None,
    existing_comp_nos: set[str] | None = None,
    *,
    write_rejected: bool = True,
) -> tuple[CleanCsvResult, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Clean a single raw monthly complaint CSV separately into `data/validated/`."""
    cfg = settings or get_settings()
    cfg.ensure_directories()

    reporting_month = _infer_reporting_month(csv_path)
    raw_df = pd.read_csv(csv_path, dtype=str, keep_default_na=False, encoding="utf-8-sig")

    validated_df, rejected_df, quality_summary = validate_monthly_dataframe(
        raw_df=raw_df,
        reporting_month=reporting_month,
        source_file=csv_path.name,
        settings=cfg,
        existing_comp_nos=existing_comp_nos,
    )

    raw_rows = len(raw_df)
    cleaned_rows = len(validated_df)
    rejected_rows = len(rejected_df)
    if raw_rows != cleaned_rows + rejected_rows:
        raise RuntimeError(
            f"Reconciliation mismatch in {csv_path.name}: "
            f"raw={raw_rows} != cleaned={cleaned_rows} + rejected={rejected_rows}"
        )

    cleaned_csv = cfg.data_validated_dir / f"cleaned_{csv_path.name}"
    cleaned_sha = export_cleaned_monthly_csv(validated_df, cleaned_csv)

    tanker_csv = cfg.data_validated_dir / f"cleaned_tanker_requests_{reporting_month}.csv"
    tanker_rows = export_cleaned_tanker_csv(
        rejected_df, tanker_csv, rollup_zone7=cfg.rollup_zone7_subzones
    )

    rejected_csv_str = ""
    if write_rejected:
        rejected_csv = cfg.data_rejected_dir / f"rejected_{reporting_month}.csv"
        _write_csv_atomic(rejected_df, rejected_csv)
        rejected_csv_str = str(rejected_csv)

    reason_counts: dict[str, int] = {}
    if not rejected_df.empty and "reason_code" in rejected_df.columns:
        reason_counts = {
            str(k): int(v) for k, v in rejected_df["reason_code"].value_counts().items()
        }

    # Count normalization changes performed on accepted records
    cat_norm = (
        int(
            (validated_df["raw_category"].astype(str) != validated_df["category"].astype(str)).sum()
        )
        if not validated_df.empty
        else 0
    )
    zone_norm = (
        int((validated_df["raw_zone"].astype(str) != validated_df["zone_name"].astype(str)).sum())
        if not validated_df.empty
        else 0
    )
    loc_norm = 0
    stat_norm = 0
    if not validated_df.empty:
        non_test_raw = raw_df[
            raw_df["COMP_TYPE"].astype(str).str.strip().str.upper() != "TEST"
        ].copy()
        non_test_raw["_comp_no_key"] = non_test_raw["COMP_NO"].astype(str).str.strip()
        raw_by_comp = non_test_raw.drop_duplicates(subset=["_comp_no_key"], keep="first").set_index(
            "_comp_no_key"
        )
        matched = raw_by_comp.reindex(validated_df["comp_no"].tolist())
        raw_loc_series = matched["LOCALITY"].fillna("").astype(str).reset_index(drop=True)
        raw_stat_series = matched["STATUS"].fillna("").astype(str).reset_index(drop=True)
        loc_norm = int((raw_loc_series != validated_df["locality"].reset_index(drop=True)).sum())
        stat_norm = int((raw_stat_series != validated_df["status"].reset_index(drop=True)).sum())

    unallocated = (
        int((validated_df["zone_name"] == "UNALLOCATED").sum()) if not validated_df.empty else 0
    )
    tz_adjusted = int(validated_df["is_tz_adjusted"].sum()) if not validated_df.empty else 0
    res_before_reg = (
        int(validated_df["has_resolved_before_reg_anomaly"].sum()) if not validated_df.empty else 0
    )
    acceptance_pct = round((cleaned_rows / raw_rows) * 100.0, 1) if raw_rows > 0 else 0.0

    result = CleanCsvResult(
        file_name=csv_path.name,
        file_kind="monthly_complaints",
        reporting_month=reporting_month,
        source_path=str(csv_path),
        cleaned_csv_path=str(cleaned_csv),
        rejected_csv_path=rejected_csv_str,
        tanker_csv_path=str(tanker_csv),
        source_sha256=_sha256_file(csv_path),
        cleaned_sha256=cleaned_sha,
        raw_rows=raw_rows,
        cleaned_rows=cleaned_rows,
        rejected_rows=rejected_rows,
        tanker_rows=tanker_rows,
        acceptance_rate_pct=acceptance_pct,
        category_variants_normalized=cat_norm,
        zone_variants_normalized=zone_norm,
        locality_variants_normalized=loc_norm,
        status_variants_normalized=stat_norm,
        unallocated_zone_rows=unallocated,
        test_rows_removed=reason_counts.get("TEST_RECORD", 0),
        billing_rows_excluded=reason_counts.get("EXCLUDED_BILLING", 0),
        duplicate_rows_removed=reason_counts.get("DUPLICATE_RECORD", 0),
        close_before_open_rows=reason_counts.get("CLOSE_BEFORE_OPEN", 0),
        tz_adjusted_rows=tz_adjusted,
        resolved_before_reg_rows=res_before_reg,
    )
    return result, validated_df, rejected_df, quality_summary


def write_cleaning_manifest(
    results: list[CleanCsvResult],
    settings: Settings | None = None,
) -> tuple[Path, Path]:
    """Write `cleaning_manifest.csv` and `cleaning_report.md` in `data/validated/`."""
    cfg = settings or get_settings()
    cfg.ensure_directories()

    manifest_df = pd.DataFrame([asdict(r) for r in results])
    manifest_csv = cfg.data_validated_dir / "cleaning_manifest.csv"
    _write_csv_atomic(manifest_df, manifest_csv)

    monthly_rows = [r for r in results if r.file_kind == "monthly_complaints"]
    tot_raw = sum(r.raw_rows for r in monthly_rows)
    tot_clean = sum(r.cleaned_rows for r in monthly_rows)
    tot_rej = sum(r.rejected_rows for r in monthly_rows)
    tot_tanker = sum(r.tanker_rows for r in monthly_rows)
    tot_cat_norm = sum(r.category_variants_normalized for r in monthly_rows)
    tot_zone_norm = sum(r.zone_variants_normalized for r in monthly_rows)
    tot_loc_norm = sum(r.locality_variants_normalized for r in monthly_rows)
    tot_stat_norm = sum(r.status_variants_normalized for r in monthly_rows)
    overall_acc = round((tot_clean / tot_raw) * 100.0, 1) if tot_raw > 0 else 0.0

    lines = [
        "# CivicPulse – Per-CSV Cleaning Manifest & Quality Report",
        "",
        f"- **Files Cleaned Individually:** {len(results)} ({len(monthly_rows)} monthly registers + SLA targets)",
        f"- **Monthly Raw Rows Read:** {tot_raw:,}",
        f"- **Cleaned Validated Complaint Rows:** {tot_clean:,} ({overall_acc}%)",
        f"- **Quarantined / Excluded Rows:** {tot_rej:,} (includes {tot_tanker:,} tanker requests)",
        f"- **Field Normalizations Applied:** categories={tot_cat_norm:,}, zones={tot_zone_norm:,}, localities={tot_loc_norm:,}, statuses={tot_stat_norm:,}",
        "- **PII Protection:** `CONSUMER` and `MOBILE` stripped from every cleaned CSV.",
        "",
        "## Per-File Cleaning Summary",
        "| File | Month | Raw Rows | Cleaned Rows | Rejected Rows | Tanker Rows | Cat Norm | Zone Norm | Loc Norm | Status Norm | TZ Shift |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in results:
        lines.append(
            f"| `{r.file_name}` | {r.reporting_month} | {r.raw_rows:,} | {r.cleaned_rows:,} | "
            f"{r.rejected_rows:,} | {r.tanker_rows:,} | {r.category_variants_normalized:,} | "
            f"{r.zone_variants_normalized:,} | {r.locality_variants_normalized:,} | "
            f"{r.status_variants_normalized:,} | {r.tz_adjusted_rows:,} |"
        )

    report_md = cfg.data_validated_dir / "cleaning_report.md"
    report_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return manifest_csv, report_md


def clean_all_csvs(
    settings: Settings | None = None,
    *,
    write_rejected: bool = True,
) -> dict[str, Any]:
    """Discover and clean every CSV file in `data/raw/` separately into `data/validated/`."""
    cfg = settings or get_settings()
    cfg.ensure_directories()

    results: list[CleanCsvResult] = []
    if cfg.targets_file.is_file():
        results.append(clean_targets_csv(cfg.targets_file, settings=cfg))

    monthly_files: list[tuple[str, Path]] = []
    for path in sorted(cfg.data_raw_dir.glob("KJSL_complaints_*.csv")):
        if path.name.lower() == "kjsl_complaints_targets.csv":
            continue
        if _MONTH_FILE_PATTERN.search(path.name):
            monthly_files.append((_infer_reporting_month(path), path))
    monthly_files.sort(key=lambda item: item[0])

    if not monthly_files:
        raise FileNotFoundError(
            f"No raw monthly CSV files (KJSL_complaints_YYYY_MM.csv) found in '{cfg.data_raw_dir}'."
        )

    seen_comp_nos: set[str] = set()
    for month_key, csv_path in monthly_files:
        res, val_df, _, _ = clean_monthly_csv(
            csv_path=csv_path,
            settings=cfg,
            existing_comp_nos=seen_comp_nos,
            write_rejected=write_rejected,
        )
        if not val_df.empty:
            seen_comp_nos.update(val_df["comp_no"].astype(str).tolist())
        results.append(res)
        logger.info(
            "Cleaned %s (%s): raw=%d, cleaned=%d, rejected=%d -> %s",
            csv_path.name,
            month_key,
            res.raw_rows,
            res.cleaned_rows,
            res.rejected_rows,
            Path(res.cleaned_csv_path).name,
        )

    manifest_csv, report_md = write_cleaning_manifest(results, settings=cfg)
    monthly_only = [r for r in results if r.file_kind == "monthly_complaints"]
    return {
        "files_cleaned": len(results),
        "monthly_files_cleaned": len(monthly_only),
        "total_raw_rows": sum(r.raw_rows for r in monthly_only),
        "total_cleaned_rows": sum(r.cleaned_rows for r in monthly_only),
        "total_rejected_rows": sum(r.rejected_rows for r in monthly_only),
        "manifest_csv": str(manifest_csv),
        "report_md": str(report_md),
        "results": [asdict(r) for r in results],
    }


def load_cleaned_monthly_csv(csv_path: Path) -> pd.DataFrame:
    """Load a single cleaned monthly CSV from `data/validated/` with typed columns."""
    df = pd.read_csv(csv_path, dtype=str, keep_default_na=False, encoding="utf-8")
    if df.empty:
        return df
    for dt_col in ("reg_dt", "close_dt", "resolved_dt"):
        if dt_col in df.columns:
            df[dt_col] = pd.to_datetime(df[dt_col], errors="coerce")
    if "channel_count" in df.columns:
        df["channel_count"] = (
            pd.to_numeric(df["channel_count"], errors="coerce").fillna(1).astype(int)
        )
    for bool_col in ("is_tz_adjusted", "has_resolved_before_reg_anomaly"):
        if bool_col in df.columns:
            df[bool_col] = df[bool_col].astype(str).str.strip().str.lower().isin({"true", "1"})
    return df
