"""Tests for monthly CSV ingestion, out-of-order loading, idempotency, and reconciliation."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from src.ingestion.load_data import (
    discover_monthly_files,
    extract_reporting_month,
    ingest_all_months,
    ingest_month,
)
from src.ingestion.run_logger import fetch_ingestion_history
from src.utils.config import Settings


def _make_settings(tmp_path: Path) -> Settings:
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\n"
        "LEAKAGE,24,WORKING\n"
        "NO WATER,12,24X7\n"
        "SEWER OVERFLOW,8,24X7\n",
        encoding="utf-8",
    )
    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "test.duckdb",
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
    )
    cfg.ensure_directories()
    return cfg


def _write_month_csv(raw_dir: Path, year_month: str, rows: list[dict[str, str]]) -> Path:
    ym_file = year_month.replace("-", "_")
    path = raw_dir / f"KJSL_complaints_{ym_file}.csv"
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


@pytest.mark.unit
def test_month_identification_and_discovery(tmp_path: Path) -> None:
    """Verify reporting months are identified cleanly from filenames."""
    cfg = _make_settings(tmp_path)
    p1 = _write_month_csv(
        cfg.data_raw_dir,
        "2026-02",
        [
            {
                "COMP_NO": "KJ2001",
                "REG_DT": "01-02-2026 10:00",
                "CLOSE_DT": "01-02-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Ravi S.",
                "MOBILE": "9999999999",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            }
        ],
    )
    p2 = _write_month_csv(
        cfg.data_raw_dir,
        "2025-11",
        [
            {
                "COMP_NO": "KJ1001",
                "REG_DT": "05-11-2025 10:00",
                "CLOSE_DT": "05-11-2025 11:00",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 2",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": "Meena P.",
                "MOBILE": "9888888888",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            }
        ],
    )
    assert extract_reporting_month(p1) == "2026-02"
    assert extract_reporting_month(p2) == "2025-11"
    discovered = discover_monthly_files(cfg.data_raw_dir)
    assert list(discovered.keys()) == ["2025-11", "2026-02"]


@pytest.mark.unit
def test_out_of_order_loading_idempotency_and_reconciliation(tmp_path: Path) -> None:
    """Verify out-of-order loads, reconciliation invariant, and zero mutation on reload."""
    cfg = _make_settings(tmp_path)
    _write_month_csv(
        cfg.data_raw_dir,
        "2026-03",
        [
            {
                "COMP_NO": "KJ3001",
                "REG_DT": "10-03-2026 10:30",
                "CLOSE_DT": "10-03-2026 15:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 3",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Asha K.",
                "MOBILE": "9111111111",
                "LOCALITY": "Dewas Road",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ3002",
                "REG_DT": "11-03-2026 10:30",
                "CLOSE_DT": "11-03-2026 11:30",
                "COMP_TYPE": "BILLING",
                "ZONE": "ZONE 3",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Mohan L.",
                "MOBILE": "9222222222",
                "LOCALITY": "Dewas Road",
                "RESOLVED_DT": "",
            },
        ],
    )
    _write_month_csv(
        cfg.data_raw_dir,
        "2025-12",
        [
            {
                "COMP_NO": "KJ1201",
                "REG_DT": "02-12-2025 11:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 1",
                "STATUS": "OPEN",
                "SOURCE": "HELPLINE",
                "CONSUMER": "Sita V.",
                "MOBILE": "9333333333",
                "LOCALITY": "Rishi Nagar",
                "RESOLVED_DT": "",
            }
        ],
    )

    # Load 2026-03 first, then 2025-12 (out of chronological order)
    run_mar = ingest_month("2026-03", settings=cfg)
    assert run_mar.status == "SUCCESS"
    assert run_mar.rows_read == 2
    assert run_mar.rows_loaded == 1
    assert run_mar.rows_rejected == 1
    assert run_mar.rows_read == run_mar.rows_loaded + run_mar.rows_rejected

    run_dec = ingest_month("2025-12", settings=cfg)
    assert run_dec.status == "SUCCESS"
    assert run_dec.rows_read == run_dec.rows_loaded + run_dec.rows_rejected

    # Snapshot consolidated parquet bytes before second load
    val_path = cfg.data_processed_dir / "validated_complaints.parquet"
    before_df = pd.read_parquet(val_path)

    # Reload 2026-03 again -> must skip and change nothing
    run_mar_again = ingest_month("2026-03", settings=cfg)
    assert run_mar_again.status == "SKIPPED_ALREADY_LOADED"
    after_df = pd.read_parquet(val_path)
    pd.testing.assert_frame_equal(before_df, after_df)

    # Forced reprocess works cleanly
    runs_forced = ingest_all_months(settings=cfg, force_reprocess=True)
    assert len(runs_forced) == 2
    assert all(r.status == "REPROCESSED" for r in runs_forced)

    history = fetch_ingestion_history(db_path=cfg.duckdb_path)
    assert len(history) == 5
