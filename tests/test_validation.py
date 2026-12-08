"""Tests for Pandera validation, normalization rules, rejection codes, and Sept TZ fix."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from src.utils.config import Settings
from src.validation.validate_data import (
    normalize_category,
    normalize_zone,
    validate_monthly_dataframe,
)


def _testing_settings(tmp_path: Path) -> Settings:
    return Settings(
        app_env="testing",
        duckdb_path=tmp_path / "test.duckdb",
        data_raw_dir=tmp_path / "raw",
        data_staging_dir=tmp_path / "staging",
        data_validated_dir=tmp_path / "validated",
        data_rejected_dir=tmp_path / "rejected",
        data_processed_dir=tmp_path / "processed",
        parquet_dir=tmp_path / "processed",
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "snapshots",
    )


@pytest.mark.unit
def test_category_and_zone_normalization() -> None:
    """Verify canonical category aliases and zone mapping (including blank -> UNALLOCATED)."""
    assert normalize_category("Leakage") == "LEAKAGE"
    assert normalize_category("LOW PR.") == "LOW PRESSURE"
    assert normalize_category("Unknown Category") is None

    assert normalize_zone("Z-01") == ("ZONE 1", "ZONE 1")
    assert normalize_zone("Zone-4") == ("ZONE 4", "ZONE 4")
    assert normalize_zone("") == ("UNALLOCATED", "UNALLOCATED")
    assert normalize_zone(None) == ("UNALLOCATED", "UNALLOCATED")
    assert normalize_zone("ZONE 7A", rollup_zone7=False) == ("ZONE 7A", "ZONE 7")
    assert normalize_zone("ZONE 7B", rollup_zone7=True) == ("ZONE 7", "ZONE 7")


@pytest.mark.unit
def test_validation_rejection_codes_and_reconciliation(tmp_path: Path) -> None:
    """Verify date, category, status, blank-zone, and CLOSE_BEFORE_OPEN rules."""
    cfg = _testing_settings(tmp_path)
    raw_df = pd.DataFrame(
        [
            # 1. Valid ISO timestamp + blank zone -> retained as UNALLOCATED
            {
                "COMP_NO": "KJ9001",
                "REG_DT": "2026-01-10T11:00:00",
                "CLOSE_DT": "2026-01-10T15:00:00",
                "COMP_TYPE": "Leakage",
                "ZONE": "",
                "STATUS": "closed",
                "SOURCE": "APP",
                "CONSUMER": "Private Name",
                "MOBILE": "9876501234",
                "LOCALITY": "freeganj",
                "RESOLVED_DT": "",
            },
            # 2. Invalid date -> INVALID_DATE
            {
                "COMP_NO": "KJ9002",
                "REG_DT": "not-a-date",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 1",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "Private Name 2",
                "MOBILE": "9876501235",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            # 3. Close before open -> CLOSE_BEFORE_OPEN
            {
                "COMP_NO": "KJ9003",
                "REG_DT": "10-01-2026 14:00",
                "CLOSE_DT": "10-01-2026 12:00",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 2",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Private Name 3",
                "MOBILE": "9876501236",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            # 4. Unknown category -> INVALID_CATEGORY
            {
                "COMP_NO": "KJ9004",
                "REG_DT": "10-01-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "STREETLIGHT",
                "ZONE": "ZONE 2",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": "Private Name 4",
                "MOBILE": "9876501237",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            # 5. Invalid status -> INVALID_STATUS
            {
                "COMP_NO": "KJ9005",
                "REG_DT": "10-01-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "SEWER OVERFLOW",
                "ZONE": "ZONE 2",
                "STATUS": "CANCELLED",
                "SOURCE": "APP",
                "CONSUMER": "Private Name 5",
                "MOBILE": "9876501238",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            # 6. Billing -> EXCLUDED_BILLING
            {
                "COMP_NO": "KJ9006",
                "REG_DT": "10-01-2026 10:00",
                "CLOSE_DT": "10-01-2026 11:00",
                "COMP_TYPE": "BILLING",
                "ZONE": "ZONE 2",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Private Name 6",
                "MOBILE": "9876501239",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
        ]
    )

    val_df, rej_df, summary_df = validate_monthly_dataframe(
        raw_df, reporting_month="2026-01", source_file="test.csv", settings=cfg
    )
    assert len(val_df) + len(rej_df) == len(raw_df)
    assert len(val_df) == 1
    assert val_df.iloc[0]["zone_name"] == "UNALLOCATED"
    assert "consumer" not in val_df.columns and "CONSUMER" not in val_df.columns
    assert "mobile" not in val_df.columns and "MOBILE" not in val_df.columns

    codes = set(rej_df["reason_code"].tolist())
    assert codes == {
        "INVALID_DATE",
        "CLOSE_BEFORE_OPEN",
        "INVALID_CATEGORY",
        "INVALID_STATUS",
        "EXCLUDED_BILLING",
    }
    assert int(summary_df["row_count"].sum()) == len(rej_df)


@pytest.mark.unit
def test_september_utc_offset_normalization(tmp_path: Path) -> None:
    """Verify September 2026 UTC-05:30 timestamps shift by +05:30 without modifying source."""
    cfg = _testing_settings(tmp_path)
    raw_df = pd.DataFrame(
        [
            {
                "COMP_NO": "KJ9501",
                "REG_DT": "01-09-2026 03:30",
                "CLOSE_DT": "01-09-2026 06:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Anon",
                "MOBILE": "9000000001",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            }
        ]
    )
    val_df, rej_df, _ = validate_monthly_dataframe(
        raw_df, reporting_month="2026-09", source_file="sept.csv", settings=cfg
    )
    assert rej_df.empty
    assert bool(val_df.iloc[0]["is_tz_adjusted"]) is True
    assert val_df.iloc[0]["tz_adjustment_note"] == "UTC_TO_IST_PLUS_0530"
    assert val_df.iloc[0]["reg_dt"] == pd.Timestamp("2026-09-01 09:00:00")
    assert val_df.iloc[0]["close_dt"] == pd.Timestamp("2026-09-01 11:30:00")
