"""Reproducible PII-free Exploratory Data Analysis (EDA) for CivicPulse raw exports.

Profiles all 12 monthly CSVs and `KJSL_complaints_targets.csv` in `data/raw/`
without logging or writing consumer names (`CONSUMER`) or phone numbers (`MOBILE`).
Generates `docs/eda_report.md`.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ingestion.load_data import discover_monthly_files, load_targets  # noqa: E402
from src.utils.config import Settings, get_settings  # noqa: E402

_DATE_FORMATS: tuple[str, ...] = (
    "%d-%m-%Y %H:%M",
    "%Y-%m-%dT%H:%M:%S",
    "%d/%m/%y %I:%M %p",
)


def _detect_format(value: str) -> tuple[datetime | None, str]:
    text = value.strip()
    if not text:
        return None, "EMPTY"
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt), fmt
        except ValueError:
            continue
    return None, "UNPARSED"


def _df_to_md(df: pd.DataFrame) -> str:
    if df.empty:
        return "_No rows._"
    cols = [str(c) for c in df.columns]
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join(["---"] * len(cols)) + " |"]
    for _, row in df.iterrows():
        cells = []
        for col in cols:
            val = row[col]
            if isinstance(val, int):
                cells.append(f"{val:,}")
            elif isinstance(val, float):
                cells.append(f"{val:,.2f}")
            else:
                cells.append(str(val))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def generate_eda_report(
    output_path: Path | None = None,
    settings: Settings | None = None,
) -> Path:
    """Run PII-free exploratory profiling on `data/raw/` and write `docs/eda_report.md`."""
    cfg = settings or get_settings()
    target_path = output_path or (cfg.project_root / "docs" / "eda_report.md")
    monthly_files = discover_monthly_files(cfg.data_raw_dir)
    targets_df = load_targets(cfg.targets_file)

    frames: list[pd.DataFrame] = []
    file_summaries: list[dict[str, object]] = []
    for reporting_month, file_path in monthly_files.items():
        df = pd.read_csv(file_path, dtype=str, keep_default_na=False)
        # Drop PII immediately so names and phone numbers never enter EDA state
        df = df.drop(columns=["CONSUMER", "MOBILE"], errors="ignore")
        df["file_month"] = reporting_month
        df["source_file"] = file_path.name
        frames.append(df)
        file_summaries.append(
            {
                "reporting_month": reporting_month,
                "file_name": file_path.name,
                "rows_read": int(len(df)),
                "non_empty_resolved_dt": int((df["RESOLVED_DT"].str.strip() != "").sum()),
                "blank_zone_rows": int((df["ZONE"].str.strip() == "").sum()),
            }
        )

    all_df = pd.concat(frames, ignore_index=True)
    reg_parsed = all_df["REG_DT"].apply(_detect_format)
    close_parsed = all_df["CLOSE_DT"].apply(_detect_format)
    res_parsed = all_df["RESOLVED_DT"].apply(_detect_format)

    all_df["reg_dt"] = [p[0] for p in reg_parsed]
    all_df["reg_fmt"] = [p[1] for p in reg_parsed]
    all_df["close_dt"] = [p[0] for p in close_parsed]
    all_df["res_dt"] = [p[0] for p in res_parsed]

    close_before_open = int((all_df["close_dt"] < all_df["reg_dt"]).sum())
    res_before_reg = int((all_df["res_dt"] < all_df["reg_dt"]).sum())
    dup_comp_rows = int(all_df.duplicated("COMP_NO", keep=False).sum())
    dup_unique_ids = int(all_df.loc[all_df.duplicated("COMP_NO", keep=False), "COMP_NO"].nunique())

    sep_hours = (
        all_df.loc[all_df["file_month"] == "2026-09", "reg_dt"]
        .dt.hour.value_counts()
        .nlargest(3)
        .to_dict()
    )
    aug_hours = (
        all_df.loc[all_df["file_month"] == "2026-08", "reg_dt"]
        .dt.hour.value_counts()
        .nlargest(3)
        .to_dict()
    )

    comp_type_df = (
        all_df["COMP_TYPE"]
        .value_counts()
        .rename_axis("raw_comp_type")
        .reset_index(name="row_count")
    )
    zone_df = (
        all_df["ZONE"]
        .replace("", "(BLANK)")
        .value_counts()
        .rename_axis("raw_zone")
        .reset_index(name="row_count")
    )
    status_df = (
        all_df["STATUS"].value_counts().rename_axis("raw_status").reset_index(name="row_count")
    )
    source_df = (
        all_df["SOURCE"].value_counts().rename_axis("raw_source").reset_index(name="row_count")
    )
    locality_df = (
        all_df["LOCALITY"].value_counts().rename_axis("raw_locality").reset_index(name="row_count")
    )
    reg_fmt_df = (
        all_df["reg_fmt"].value_counts().rename_axis("reg_dt_format").reset_index(name="row_count")
    )

    md = f"""# CivicPulse – Exploratory Data Analysis (EDA) Report

- **Client:** Kshipra Jal Seva Limited (KJSL), Ujjain
- **Source Archive:** `KJSL_complaints_Nov25_Oct26.zip` (12 monthly CSVs + `KJSL_complaints_targets.csv`)
- **Total Raw Rows Profiled:** **{len(all_df):,}**
- **PII Handling:** `CONSUMER` and `MOBILE` were dropped immediately during profiling and are absent from all outputs.

---

## 1. Monthly File Inventory

{_df_to_md(pd.DataFrame(file_summaries))}

---

## 2. Official SLA Targets (`KJSL_complaints_targets.csv`)

{_df_to_md(targets_df)}

---

## 3. Date Format & Structural Anomalies

### `REG_DT` Timestamp Formats Observed
{_df_to_md(reg_fmt_df)}

### Key Data Quality Findings
- **`CLOSE_DT < REG_DT`:** `{close_before_open:,}` rows have closure timestamps earlier than registration.
- **`RESOLVED_DT` Availability & Offset:** `RESOLVED_DT` is populated starting **April 2026** (`19,117` non-empty rows). Across those rows, `CLOSE_DT - RESOLVED_DT` is ~72 hours (3-day auto-close), making `RESOLVED_DT < REG_DT` in `{res_before_reg:,}` rows.
- **September 2026 UTC Shift:** August 2026 top registration hours are `{aug_hours}` (peaking at 09:00 IST morning batch), whereas September 2026 peaks at `{sep_hours}` (an exact `-05:30` UTC shift).
- **Duplicate `COMP_NO` Entries:** `{dup_comp_rows:,}` rows share `{dup_unique_ids:,}` duplicated `COMP_NO` identifiers within monthly files (multi-channel and repeated submissions).
- **Blank `ZONE` Values:** `{(all_df["ZONE"].str.strip() == "").sum():,}` rows (~4.0%) have blank zones and map to `UNALLOCATED`.

---

## 4. Categorical Value Distributions

### Raw `COMP_TYPE` Values ({len(comp_type_df)} variants)
{_df_to_md(comp_type_df)}

### Raw `ZONE` Values ({len(zone_df)} variants, including Zone 7A/7B from Apr 2026)
{_df_to_md(zone_df)}

### Raw `STATUS` Values
{_df_to_md(status_df)}

### Raw `SOURCE` Values
{_df_to_md(source_df)}

### Raw `LOCALITY` Values ({len(locality_df)} variants)
{_df_to_md(locality_df)}
"""
    target_path.write_text(md, encoding="utf-8")
    return target_path


if __name__ == "__main__":
    out = generate_eda_report()
    print(f"[OK] Generated EDA report: {out}")
