"""Tests for TEST-twin ordering and multi-channel duplicate handling."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from src.utils.config import Settings
from src.validation.validate_data import validate_monthly_dataframe


@pytest.mark.unit
def test_test_twin_rejected_before_deduplication_and_multichannel_preserved(tmp_path: Path) -> None:
    """Verify a TEST row sharing COMP_NO never drops the genuine complaint, and channels merge."""
    cfg = Settings(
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

    raw_df = pd.DataFrame(
        [
            # TEST row appears FIRST with same COMP_NO as genuine complaint
            {
                "COMP_NO": "KJ7777",
                "REG_DT": "05-04-2026 09:00",
                "CLOSE_DT": "05-04-2026 10:00",
                "COMP_TYPE": "TEST",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Test User",
                "MOBILE": "9990000001",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            # Genuine complaint via APP
            {
                "COMP_NO": "KJ7777",
                "REG_DT": "05-04-2026 10:15",
                "CLOSE_DT": "05-04-2026 14:15",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Real Consumer",
                "MOBILE": "9990000002",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            # Duplicate channel entry via CM HELPLINE
            {
                "COMP_NO": "KJ7777",
                "REG_DT": "05-04-2026 10:15",
                "CLOSE_DT": "05-04-2026 14:15",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "CM HELPLINE",
                "CONSUMER": "Real Consumer",
                "MOBILE": "9990000002",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
        ]
    )

    val_df, rej_df, _ = validate_monthly_dataframe(
        raw_df,
        reporting_month="2026-04",
        source_file="test_dup.csv",
        settings=cfg,
        existing_comp_nos={"KJ8888"},
    )
    assert len(val_df) == 1
    assert val_df.iloc[0]["comp_no"] == "KJ7777"
    assert val_df.iloc[0]["category"] == "LEAKAGE"
    assert val_df.iloc[0]["channel_count"] == 2
    assert val_df.iloc[0]["all_sources"] == "APP | CM HELPLINE"

    assert rej_df["reason_code"].tolist() == ["TEST_RECORD", "DUPLICATE_RECORD"]
    assert len(val_df) + len(rej_df) == len(raw_df)
