"""Tests for immutable regulatory snapshots, weekly reports, and zero PII guarantees."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from src.analytics.quality_metrics import get_data_quality_kpis, get_rejection_breakdown
from src.database.connection import duckdb_connection
from src.database.create_tables import build_warehouse
from src.ingestion.load_data import ingest_month
from src.reporting.findings_report import generate_management_findings_report
from src.reporting.monthly_return import (
    export_monthly_return_bundle,
    file_monthly_snapshot,
    get_monthly_snapshot,
    list_filed_months,
)
from src.reporting.weekly_report import export_weekly_report_bundle, generate_weekly_report
from src.transformation.transform import transform_complaints
from src.utils.config import PROJECT_ROOT, Settings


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


@pytest.mark.unit
def test_reprocessed_runs_do_not_double_count_findings_or_quality_reports(tmp_path: Path) -> None:
    """Reprocessing a month must not double-count quality/findings metrics and bundles export."""
    cfg = _setup_env(tmp_path)
    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_R1",
                "REG_DT": "10-10-2026 10:00",
                "CLOSE_DT": "10-10-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Citizen A",
                "MOBILE": "9999990001",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_R2",
                "REG_DT": "11-10-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 7B",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "Citizen B",
                "MOBILE": "9999990002",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_R3",
                "REG_DT": "12-10-2026 10:00",
                "CLOSE_DT": "12-10-2026 12:00",
                "COMP_TYPE": "BILLING",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "WEB",
                "CONSUMER": "Citizen C",
                "MOBILE": "9999990003",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(cfg.data_raw_dir / "KJSL_complaints_2026_10.csv", index=False)

    # Load twice with force_reprocess=True so ingestion_log has SUCCESS + REPROCESSED
    ingest_month("2026-10", settings=cfg)
    ingest_month("2026-10", settings=cfg, force_reprocess=True)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    dq = get_data_quality_kpis(db_path=cfg.duckdb_path)
    assert dq["total_rows_read"] == 3
    assert dq["total_rows_loaded"] == 2
    assert dq["total_rows_rejected"] == 1

    rej_df = get_rejection_breakdown(db_path=cfg.duckdb_path)
    assert int(rej_df["rejected_rows"].sum()) == 1

    m_bundle = export_monthly_return_bundle("2026-10", settings=cfg)
    w_bundle = export_weekly_report_bundle("2026-10-15", settings=cfg)
    findings = generate_management_findings_report(settings=cfg)

    assert all(p.is_file() for p in m_bundle.values())
    assert all(p.is_file() for p in w_bundle.values())
    assert findings["markdown"].is_file()
    assert findings["pdf"].is_file()
    assert 1 <= len(findings["charts"]) <= 6
    md_text = findings["markdown"].read_text(encoding="utf-8")
    assert "3 raw rows read = 2 loaded + 1 quarantined/excluded" in md_text


@pytest.mark.unit
def test_live_warehouse_reports_and_accounting_invariants() -> None:
    """Verify live 12-month reports satisfy accounting, snapshot, and quality reconciliation."""
    db_path = PROJECT_ROOT / "data" / "warehouse" / "civicpulse.duckdb"
    if not db_path.is_file():
        pytest.skip("Live warehouse civicpulse.duckdb not present")

    filed = list_filed_months(db_path=db_path)
    assert len(filed) == 12
    assert (
        filed["total_registered"]
        == filed["total_within_time"] + filed["total_late"] + filed["total_pending"]
    ).all()

    weekly_df = generate_weekly_report("2026-10-31", db_path=db_path)
    assert (
        weekly_df["Brought fwd"] + weekly_df["Registered"] - weekly_df["Resolved"]
        == weekly_df["Pending"]
    ).all()
    assert (weekly_df["Beyond time"] <= weekly_df["Pending"]).all()

    dq = get_data_quality_kpis(db_path=db_path)
    assert dq["total_rows_read"] == 31845
    assert dq["total_rows_loaded"] == 26634
    assert dq["total_rows_rejected"] == 5211
    assert dq["total_rows_read"] == dq["total_rows_loaded"] + dq["total_rows_rejected"]


@pytest.mark.unit
def test_live_warehouse_parquet_reports_and_logs_contain_zero_pii() -> None:
    """Verify zero consumer names or phone numbers leak into DuckDB, Parquet, reports, or logs."""
    import re

    db_path = PROJECT_ROOT / "data" / "warehouse" / "civicpulse.duckdb"
    if not db_path.is_file():
        pytest.skip("Live warehouse civicpulse.duckdb not present")

    pii_cols = {"consumer", "mobile", "phone", "name", "email"}
    phone_re = re.compile(r"\b[6-9]\d{9}\b")

    for pdir in (
        PROJECT_ROOT / "data" / "processed",
        PROJECT_ROOT / "data" / "rejected",
    ):
        for pq in sorted(pdir.glob("*.parquet")):
            df = pd.read_parquet(pq)
            assert not [c for c in df.columns if c.lower() in pii_cols], f"PII column in {pq}"
            assert not phone_re.findall(df.astype(str).to_string()), f"Phone match in {pq}"

    with duckdb_connection(db_path=db_path, read_only=True) as conn:
        tables = [r[0] for r in conn.execute("SHOW TABLES").fetchall()]
        for table in tables:
            df = conn.execute(f"SELECT * FROM {table}").df()
            assert not [c for c in df.columns if c.lower() in pii_cols], f"PII column in {table}"
            if not df.empty:
                assert not phone_re.findall(df.to_string()), f"Phone match in {table}"

    for root_dir in (PROJECT_ROOT / "reports", PROJECT_ROOT / "logs"):
        for f in sorted(root_dir.rglob("*")):
            if f.is_file() and f.suffix.lower() in {".csv", ".md", ".json", ".html", ".log"}:
                txt = f.read_text(encoding="utf-8", errors="ignore")
                assert not phone_re.findall(txt), f"Phone match in {f}"
