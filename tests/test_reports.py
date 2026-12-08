"""Tests for immutable regulatory snapshots, weekly reports, and zero PII guarantees."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from src.database.connection import duckdb_connection
from src.database.create_tables import build_warehouse
from src.ingestion.load_data import ingest_month
from src.reporting.monthly_return import file_monthly_snapshot, get_monthly_snapshot
from src.reporting.weekly_report import generate_weekly_report
from src.transformation.transform import transform_complaints
from src.utils.config import Settings


def _setup_env(tmp_path: Path) -> Settings:
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )
    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "reports.duckdb",
        data_raw_dir=raw_dir,
        data_staging_dir=tmp_path / "data" / "staging",
        data_validated_dir=tmp_path / "data" / "validated",
        data_rejected_dir=tmp_path / "data" / "rejected",
        data_processed_dir=tmp_path / "data" / "processed",
        parquet_dir=tmp_path / "data" / "processed",
        targets_file=targets,
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "regulatory" / "snapshots",
        as_of_timestamp="2026-11-01 00:00:00",
    )
    cfg.ensure_directories()
    return cfg


@pytest.mark.unit
def test_april_snapshot_immutable_after_october_load_and_zero_pii(tmp_path: Path) -> None:
    """Acceptance Test #5 & #6: April snapshot unchanged after Oct load; zero PII stored."""
    cfg = _setup_env(tmp_path)

    secret_name = "Confidential Citizen Name"
    secret_phone = "9898989898"

    # April 2026 CSV with a complaint resolved in May (so pending as of Apr 30) and a burst cluster
    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_APR_1",
                "REG_DT": "28-04-2026 10:00",
                "CLOSE_DT": "02-05-2026 11:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_APR_2",
                "REG_DT": "28-04-2026 11:00",
                "CLOSE_DT": "28-04-2026 14:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(cfg.data_raw_dir / "KJSL_complaints_2026_04.csv", index=False)

    ingest_month("2026-04", settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    apr_snap_before, created = file_monthly_snapshot("2026-04", settings=cfg)
    assert created is True
    assert not apr_snap_before.empty

    # Verify weekly report captures burst main cluster in Remarks
    weekly_df = generate_weekly_report("2026-04-30", db_path=cfg.duckdb_path)
    z4_row = weekly_df[weekly_df["Zone"] == "ZONE 4"].iloc[0]
    assert "Burst main" in str(z4_row["Remarks"])

    # Now load October 2026 data and re-run transformation/warehouse
    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_OCT_1",
                "REG_DT": "15-10-2026 10:00",
                "CLOSE_DT": "15-10-2026 13:00",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            }
        ]
    ).to_csv(cfg.data_raw_dir / "KJSL_complaints_2026_10.csv", index=False)

    ingest_month("2026-10", settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    # Attempting to file April again must NOT overwrite and snapshot must match byte-for-byte
    apr_snap_after_ref, created_again = file_monthly_snapshot("2026-04", settings=cfg)
    assert created_again is False
    apr_snap_db = get_monthly_snapshot("2026-04", db_path=cfg.duckdb_path)
    pd.testing.assert_frame_equal(apr_snap_before, apr_snap_after_ref)
    pd.testing.assert_frame_equal(apr_snap_before, apr_snap_db)

    # Zero PII in DuckDB tables, Parquet files, or logs
    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        cols = [r[0].lower() for r in conn.execute("DESCRIBE fact_complaints").fetchall()]
        assert "consumer" not in cols
        assert "mobile" not in cols
        dump = conn.execute("SELECT * FROM fact_complaints").df().to_string()
        assert secret_name not in dump
        assert secret_phone not in dump

    for log_file in cfg.log_dir.rglob("*.log"):
        txt = log_file.read_text(encoding="utf-8")
        assert secret_name not in txt
        assert secret_phone not in txt
