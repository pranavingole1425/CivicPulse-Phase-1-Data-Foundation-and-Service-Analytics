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


@pytest.mark.integration
def test_complete_twelve_month_real_dataset_ingestion_reconciliation_and_idempotency(
    tmp_path: Path,
) -> None:
    """Verify full 12-month real CSV ingestion, 31,845 reconciliation, reason codes & idempotency."""
    from src.database.connection import duckdb_connection
    from src.utils.config import PROJECT_ROOT
    from src.validation.schemas import REASON_CODE_DESCRIPTIONS

    real_raw = PROJECT_ROOT / "data" / "raw"
    discovered = discover_monthly_files(real_raw)
    if len(discovered) < 12:
        pytest.skip("12 monthly KJSL raw CSV files not present in data/raw.")

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "full_12m.duckdb",
        data_raw_dir=real_raw,
        data_staging_dir=tmp_path / "data" / "staging",
        data_validated_dir=tmp_path / "data" / "validated",
        data_rejected_dir=tmp_path / "data" / "rejected",
        data_processed_dir=tmp_path / "data" / "processed",
        parquet_dir=tmp_path / "data" / "processed",
        targets_file=real_raw / "KJSL_complaints_targets.csv",
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "regulatory" / "snapshots",
    )
    cfg.ensure_directories()

    runs_first = ingest_all_months(settings=cfg)
    assert len(runs_first) == 12
    assert all(r.status == "SUCCESS" for r in runs_first)
    for rec in runs_first:
        assert rec.rows_read == rec.rows_loaded + rec.rows_rejected

    total_read = sum(r.rows_read for r in runs_first)
    total_loaded = sum(r.rows_loaded for r in runs_first)
    total_rejected = sum(r.rows_rejected for r in runs_first)
    assert total_read == 31845
    assert total_loaded == 26634
    assert total_rejected == 5211
    assert total_read == total_loaded + total_rejected

    val_df = pd.read_parquet(cfg.data_processed_dir / "validated_complaints.parquet")
    rej_df = pd.read_parquet(cfg.data_rejected_dir / "rejected_records.parquet")
    assert len(val_df) == total_loaded
    assert len(rej_df) == total_rejected
    assert set(rej_df["reason_code"]).issubset(set(REASON_CODE_DESCRIPTIONS.keys()))
    assert {
        "EXCLUDED_BILLING",
        "EXCLUDED_TANKER_REQUEST",
        "DUPLICATE_RECORD",
        "CLOSE_BEFORE_OPEN",
        "TEST_RECORD",
    }.issubset(set(rej_df["reason_code"]))

    # Zero PII in validated or rejected outputs
    for col in ("consumer", "mobile", "CONSUMER", "MOBILE"):
        assert col not in val_df.columns
        assert col not in rej_df.columns

    # Data quality summary files generated and reconciled
    dq_csv = cfg.reports_dir / "data_quality" / "data_quality_summary.csv"
    dq_md = cfg.reports_dir / "data_quality" / "data_quality_note.md"
    assert dq_csv.is_file()
    assert dq_md.is_file()
    assert int(pd.read_csv(dq_csv)["row_count"].sum()) == total_rejected

    # DuckDB ingestion_log and data_quality_log reconciled
    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        log_totals = conn.execute(
            "SELECT SUM(rows_read), SUM(rows_loaded), SUM(rows_rejected) FROM ingestion_log"
        ).fetchone()
        dq_total = conn.execute("SELECT SUM(row_count) FROM data_quality_log").fetchone()
    assert tuple(int(x) for x in log_totals) == (31845, 26634, 5211)
    assert int(dq_total[0]) == 5211

    # Second run must be 100% idempotent (skip all 12 months, zero changes)
    runs_second = ingest_all_months(settings=cfg)
    assert len(runs_second) == 12
    assert all(r.status == "SKIPPED_ALREADY_LOADED" for r in runs_second)
    assert sum(r.rows_loaded for r in runs_second) == 0
    assert sum(r.rows_rejected for r in runs_second) == 0
    val_after = pd.read_parquet(cfg.data_processed_dir / "validated_complaints.parquet")
    pd.testing.assert_frame_equal(val_df, val_after)


@pytest.mark.integration
def test_out_of_order_real_month_september_tz_adjustment(tmp_path: Path) -> None:
    """Verify loading 2026-09 directly out of order applies +05:30 IST normalization cleanly."""
    from src.utils.config import PROJECT_ROOT

    real_raw = PROJECT_ROOT / "data" / "raw"
    if "2026-09" not in discover_monthly_files(real_raw):
        pytest.skip("KJSL_complaints_2026_09.csv not present in data/raw.")

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "sept.duckdb",
        data_raw_dir=real_raw,
        data_staging_dir=tmp_path / "data" / "staging",
        data_validated_dir=tmp_path / "data" / "validated",
        data_rejected_dir=tmp_path / "data" / "rejected",
        data_processed_dir=tmp_path / "data" / "processed",
        parquet_dir=tmp_path / "data" / "processed",
        targets_file=real_raw / "KJSL_complaints_targets.csv",
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "regulatory" / "snapshots",
    )
    cfg.ensure_directories()

    rec = ingest_month("2026-09", settings=cfg)
    assert rec.status == "SUCCESS"
    assert rec.rows_read == 3484
    assert rec.rows_read == rec.rows_loaded + rec.rows_rejected

    sept_df = pd.read_parquet(cfg.data_processed_dir / "validated_2026-09.parquet")
    assert len(sept_df) == rec.rows_loaded
    assert bool(sept_df["is_tz_adjusted"].all())
    assert (sept_df["tz_adjustment_note"] == "UTC_TO_IST_PLUS_0530").all()


@pytest.mark.unit
def test_repeat_load_and_arbitrary_order_cross_month_dedup_unit(tmp_path: Path) -> None:
    """Verify synthetic out-of-order cross-month dedup and repeat-load warehouse count parity."""
    from src.database.connection import duckdb_connection
    from src.database.create_tables import build_warehouse
    from src.ingestion.load_data import _consolidate_monthly_parquets
    from src.transformation.transform import transform_complaints

    cfg = _make_settings(tmp_path)
    _write_month_csv(
        cfg.data_raw_dir,
        "2026-01",
        [
            {
                "COMP_NO": "KJ_SHARED",
                "REG_DT": "10-01-2026 10:00",
                "CLOSE_DT": "10-01-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "User A",
                "MOBILE": "9999999901",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_JAN_ONLY",
                "REG_DT": "11-01-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 2",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "User B",
                "MOBILE": "9999999902",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
        ],
    )
    _write_month_csv(
        cfg.data_raw_dir,
        "2026-02",
        [
            {
                "COMP_NO": "KJ_SHARED",
                "REG_DT": "02-02-2026 10:00",
                "CLOSE_DT": "02-02-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "User A",
                "MOBILE": "9999999901",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_FEB_ONLY",
                "REG_DT": "03-02-2026 10:00",
                "CLOSE_DT": "03-02-2026 13:00",
                "COMP_TYPE": "BILLING",
                "ZONE": "ZONE 3",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "User C",
                "MOBILE": "9999999903",
                "LOCALITY": "Dewas Road",
                "RESOLVED_DT": "",
            },
        ],
    )

    # Load 2026-02 first, then 2026-01 (out of order)
    rec_feb = ingest_month("2026-02", settings=cfg, consolidate=False)
    rec_jan = ingest_month("2026-01", settings=cfg, consolidate=False)
    _consolidate_monthly_parquets(cfg)
    transform_complaints(settings=cfg)
    counts_first = build_warehouse(settings=cfg)

    assert rec_feb.status == "SUCCESS"
    assert (rec_feb.rows_read, rec_feb.rows_loaded, rec_feb.rows_rejected) == (2, 1, 1)
    assert rec_jan.status == "SUCCESS"
    assert (rec_jan.rows_read, rec_jan.rows_loaded, rec_jan.rows_rejected) == (2, 1, 1)

    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        tot, uniq = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT comp_no) FROM fact_complaints"
        ).fetchone()
    assert (int(tot), int(uniq)) == (2, 2)

    # Repeat-load 2026-02 and rebuild warehouse: all row counts must remain unchanged
    rec_feb_repeat = ingest_month("2026-02", settings=cfg)
    assert rec_feb_repeat.status == "SKIPPED_ALREADY_LOADED"
    assert (rec_feb_repeat.rows_loaded, rec_feb_repeat.rows_rejected) == (0, 0)
    transform_complaints(settings=cfg)
    counts_second = build_warehouse(settings=cfg)
    assert counts_second == counts_first


@pytest.mark.integration
def test_single_month_end_to_end_and_repeat_load_preserves_row_counts(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify single-month CLI load end-to-end with run log and repeat-load count invariance."""
    from src.database.connection import duckdb_connection
    from src.utils.config import PROJECT_ROOT, clear_settings_cache

    import run_pipeline as pipeline_mod

    real_raw = PROJECT_ROOT / "data" / "raw"
    if "2025-11" not in discover_monthly_files(real_raw):
        pytest.skip("KJSL_complaints_2025_11.csv not present in data/raw.")

    db_path = tmp_path / "warehouse" / "single_month.duckdb"
    log_dir = tmp_path / "logs"
    ingestion_log_dir = log_dir / "ingestion"

    clear_settings_cache()
    monkeypatch.setenv("APP_ENV", "testing")
    monkeypatch.setenv("DUCKDB_PATH", str(db_path))
    monkeypatch.setenv("DATA_RAW_DIR", str(real_raw))
    monkeypatch.setenv("DATA_STAGING_DIR", str(tmp_path / "data" / "staging"))
    monkeypatch.setenv("DATA_VALIDATED_DIR", str(tmp_path / "data" / "validated"))
    monkeypatch.setenv("DATA_REJECTED_DIR", str(tmp_path / "data" / "rejected"))
    monkeypatch.setenv("DATA_PROCESSED_DIR", str(tmp_path / "data" / "processed"))
    monkeypatch.setenv("PARQUET_DIR", str(tmp_path / "data" / "processed"))
    monkeypatch.setenv("TARGETS_FILE", str(real_raw / "KJSL_complaints_targets.csv"))
    monkeypatch.setenv("LOG_DIR", str(log_dir))
    monkeypatch.setenv("APP_LOG_FILE", str(log_dir / "app.log"))
    monkeypatch.setenv("INGESTION_LOG_DIR", str(ingestion_log_dir))
    monkeypatch.setenv("REPORTS_DIR", str(tmp_path / "reports"))
    monkeypatch.setenv("SNAPSHOTS_DIR", str(tmp_path / "reports" / "regulatory" / "snapshots"))

    try:
        rc1 = pipeline_mod.main(["--month", "2025-11"])
        assert rc1 == 0

        tables = (
            "fact_complaints",
            "fact_incidents",
            "fact_tanker_requests",
            "daily_service_metrics",
            "monthly_regulatory_snapshots",
            "data_quality_log",
        )
        with duckdb_connection(db_path=db_path, read_only=True) as conn:
            counts_after_first = {
                tbl: int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
                for tbl in tables
            }
            log_rows_1 = conn.execute(
                """
                SELECT reporting_month, rows_read, rows_loaded, rows_rejected, status
                FROM ingestion_log
                ORDER BY started_at ASC
                """
            ).fetchall()

        assert len(log_rows_1) == 1
        assert log_rows_1[0] == ("2025-11", 2101, 1751, 350, "SUCCESS")
        assert counts_after_first["fact_complaints"] == 1751

        ingestion_log_files = list(ingestion_log_dir.glob("ingestion_2025_11_*.log"))
        assert len(ingestion_log_files) == 1
        assert "read=2101 | loaded=1751 | rejected=350" in ingestion_log_files[0].read_text(
            encoding="utf-8"
        )

        val_before = pd.read_parquet(
            tmp_path / "data" / "processed" / "validated_complaints.parquet"
        )
        rej_before = pd.read_parquet(tmp_path / "data" / "rejected" / "rejected_records.parquet")
        assert len(val_before) == 1751
        assert len(rej_before) == 350

        # Repeat-load the same month end-to-end: row counts must remain unchanged
        rc2 = pipeline_mod.main(["--month", "2025-11"])
        assert rc2 == 0

        with duckdb_connection(db_path=db_path, read_only=True) as conn:
            counts_after_second = {
                tbl: int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
                for tbl in tables
            }
            log_rows_2 = conn.execute(
                """
                SELECT reporting_month, rows_read, rows_loaded, rows_rejected, status
                FROM ingestion_log
                ORDER BY started_at ASC
                """
            ).fetchall()

        assert counts_after_second == counts_after_first
        assert len(log_rows_2) == 2
        assert log_rows_2[1] == ("2025-11", 2101, 0, 0, "SKIPPED_ALREADY_LOADED")

        val_after = pd.read_parquet(
            tmp_path / "data" / "processed" / "validated_complaints.parquet"
        )
        rej_after = pd.read_parquet(tmp_path / "data" / "rejected" / "rejected_records.parquet")
        pd.testing.assert_frame_equal(val_before, val_after)
        pd.testing.assert_frame_equal(rej_before, rej_after)
    finally:
        import logging

        clear_settings_cache()
        pipeline_logger = logging.getLogger("civicpulse.pipeline")
        for handler in list(pipeline_logger.handlers):
            if isinstance(handler, logging.FileHandler):
                handler.flush()
                handler.close()
        pipeline_logger.handlers.clear()
        pipeline_logger.propagate = True


@pytest.mark.integration
def test_load_all_twelve_months_in_arbitrary_order_no_duplicates(tmp_path: Path) -> None:
    """Verify loading all 12 real CSVs in non-chronological order yields zero duplicate rows."""
    from src.database.connection import duckdb_connection
    from src.database.create_tables import build_warehouse
    from src.ingestion.load_data import _consolidate_monthly_parquets
    from src.transformation.transform import transform_complaints
    from src.utils.config import PROJECT_ROOT

    real_raw = PROJECT_ROOT / "data" / "raw"
    discovered = discover_monthly_files(real_raw)
    if len(discovered) < 12:
        pytest.skip("12 monthly KJSL raw CSV files not present in data/raw.")

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "arbitrary_12m.duckdb",
        data_raw_dir=real_raw,
        data_staging_dir=tmp_path / "data" / "staging",
        data_validated_dir=tmp_path / "data" / "validated",
        data_rejected_dir=tmp_path / "data" / "rejected",
        data_processed_dir=tmp_path / "data" / "processed",
        parquet_dir=tmp_path / "data" / "processed",
        targets_file=real_raw / "KJSL_complaints_targets.csv",
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "regulatory" / "snapshots",
    )
    cfg.ensure_directories()

    arbitrary_order = [
        "2026-09",
        "2025-12",
        "2026-04",
        "2025-11",
        "2026-10",
        "2026-02",
        "2026-07",
        "2026-01",
        "2026-06",
        "2026-03",
        "2026-08",
        "2026-05",
    ]
    assert set(arbitrary_order) == set(discovered.keys())

    runs = [ingest_month(m, settings=cfg, consolidate=False) for m in arbitrary_order]
    assert len(runs) == 12
    assert all(r.status == "SUCCESS" for r in runs)
    assert sum(r.rows_read for r in runs) == 31845
    assert sum(r.rows_loaded for r in runs) == 26634
    assert sum(r.rows_rejected for r in runs) == 5211

    _consolidate_monthly_parquets(cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    val_df = pd.read_parquet(cfg.data_processed_dir / "validated_complaints.parquet")
    assert len(val_df) == 26634
    assert val_df["comp_no"].is_unique

    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        fc_tot, fc_uniq = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT comp_no) FROM fact_complaints"
        ).fetchone()
        fi_tot, fi_uniq = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT incident_id) FROM fact_incidents"
        ).fetchone()
    assert (int(fc_tot), int(fc_uniq)) == (26634, 26634)
    assert (int(fi_tot), int(fi_uniq)) == (25024, 25024)
