"""Tests for working-hours/24x7 SLA calculations, holidays, daily backlog, and SQL KPIs."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest
from src.analytics.backlog_metrics import get_backlog_kpis, get_daily_backlog_trend
from src.analytics.complaint_metrics import get_complaint_kpis
from src.analytics.sla_metrics import get_sla_kpis
from src.database.connection import duckdb_connection
from src.database.create_tables import build_warehouse
from src.ingestion.load_data import ingest_all_months
from src.transformation.transform import (
    calculate_working_hours,
    compute_sla_due_timestamp,
    transform_complaints,
)
from src.utils.config import Settings


@pytest.mark.unit
def test_working_hours_and_holiday_exclusion() -> None:
    """Verify Mon-Sat 10:00-17:30 clock skips Sundays, off-hours, and public holidays."""
    # Saturday 2026-01-10 15:30 -> Monday 2026-01-12 12:00 (Sunday 2026-01-11 skipped)
    # Sat: 15:30->17:30 = 2.0h; Mon: 10:00->12:00 = 2.0h => 4.0h total
    start = datetime(2026, 1, 10, 15, 30)
    end = datetime(2026, 1, 12, 12, 0)
    assert calculate_working_hours(start, end) == pytest.approx(4.0)

    # Mark Monday 2026-01-12 as public holiday -> only Saturday 2.0h counts
    holidays = frozenset({date(2026, 1, 12)})
    assert calculate_working_hours(start, end, holidays=holidays) == pytest.approx(2.0)

    # 24h WORKING target starting Saturday 10:00 (7.5h/day) -> Sat 7.5 + Mon 7.5 + Tue 7.5 + Wed 1.5
    due_working = compute_sla_due_timestamp(datetime(2026, 1, 10, 10, 0), 24.0, "WORKING")
    assert due_working == datetime(2026, 1, 14, 11, 30)

    # 12h 24X7 target adds straight 12 hours
    due_24x7 = compute_sla_due_timestamp(datetime(2026, 1, 10, 20, 0), 12.0, "24X7")
    assert due_24x7 == datetime(2026, 1, 11, 8, 0)


@pytest.mark.unit
def test_sla_configurable_clock_stop_and_sql_kpi_reproducibility(tmp_path: Path) -> None:
    """Verify targets CSV drives SLA rules, daily backlog builds, and KPIs match SQL."""
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )

    pd.DataFrame(
        [
            # Closed in 4 working hours (within 24h)
            {
                "COMP_NO": "KJ5001",
                "REG_DT": "02-02-2026 10:00",
                "CLOSE_DT": "02-02-2026 14:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Anon 1",
                "MOBILE": "9000000011",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "02-02-2026 11:00",
            },
            # 24x7 NO WATER closed in 15h (late for 12h target)
            {
                "COMP_NO": "KJ5002",
                "REG_DT": "02-02-2026 08:00",
                "CLOSE_DT": "02-02-2026 23:00",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Anon 2",
                "MOBILE": "9000000012",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            # Open overdue NO WATER complaint
            {
                "COMP_NO": "KJ5003",
                "REG_DT": "01-02-2026 08:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 2",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "Anon 3",
                "MOBILE": "9000000013",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_02.csv", index=False)

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "sla.duckdb",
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
        snapshots_dir=tmp_path / "reports" / "snapshots",
        as_of_timestamp="2026-03-01 00:00:00",
        sla_clock_stop="close_dt",
    )
    ingest_all_months(settings=cfg)
    fact_c, _ = transform_complaints(settings=cfg)
    counts = build_warehouse(settings=cfg)
    assert counts["fact_complaints"] == 3
    assert counts["daily_service_metrics"] > 0

    # Verify KPI functions reproduce direct DuckDB SQL exactly
    comp_kpis = get_complaint_kpis(db_path=cfg.duckdb_path)
    sla_kpis = get_sla_kpis(db_path=cfg.duckdb_path)
    backlog_kpis = get_backlog_kpis(db_path=cfg.duckdb_path)
    daily_df = get_daily_backlog_trend(db_path=cfg.duckdb_path)

    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        sql_row = conn.execute(
            """
            SELECT
                COUNT(*),
                COUNT(*) FILTER (WHERE is_resolved),
                COUNT(*) FILTER (WHERE NOT is_resolved),
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE),
                COUNT(*) FILTER (WHERE is_late IS TRUE),
                COUNT(*) FILTER (WHERE is_overdue)
            FROM fact_complaints
            """
        ).fetchone()

    assert comp_kpis["total_complaints"] == int(sql_row[0])
    assert comp_kpis["resolved_complaints"] == int(sql_row[1])
    assert comp_kpis["open_complaints"] == int(sql_row[2])
    assert sla_kpis["within_sla_count"] == int(sql_row[3])
    assert sla_kpis["late_resolved_count"] == int(sql_row[4])
    assert sla_kpis["sla_compliance_pct"] == pytest.approx(50.0)
    assert backlog_kpis["overdue_complaints"] == int(sql_row[5])
    assert not daily_df.empty
    assert int(daily_df["complaints_opened"].sum()) == 3
