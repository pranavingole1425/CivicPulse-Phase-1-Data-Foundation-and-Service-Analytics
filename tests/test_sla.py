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

    # Multi-week O(1) working-hours equivalence check with holidays
    from datetime import time, timedelta

    multi_holidays = frozenset({date(2026, 1, 14), date(2026, 1, 26)})
    multi_start = datetime(2026, 1, 5, 11, 15)
    multi_end = datetime(2026, 2, 2, 16, 45)
    ref_seconds = 0.0
    cur = multi_start.date()
    while cur <= multi_end.date():
        if cur.weekday() < 6 and cur not in multi_holidays:
            s = max(multi_start, datetime.combine(cur, time(10, 0)))
            e = min(multi_end, datetime.combine(cur, time(17, 30)))
            if e > s:
                ref_seconds += (e - s).total_seconds()
        cur += timedelta(days=1)
    assert calculate_working_hours(
        multi_start, multi_end, holidays=multi_holidays
    ) == pytest.approx(ref_seconds / 3600.0)
    due_multi = compute_sla_due_timestamp(datetime(2026, 1, 5, 11, 15), 96.0, "WORKING")
    assert calculate_working_hours(datetime(2026, 1, 5, 11, 15), due_multi) == pytest.approx(96.0)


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


@pytest.mark.unit
def test_all_sla_clock_stop_rules() -> None:
    """Verify Open Point 1 configurable clock stop rules (`close_dt`, `resolved_dt`, hybrid)."""
    from src.transformation.transform import _select_sla_stop_dt

    reg = datetime(2026, 6, 10, 10, 0)
    close = datetime(2026, 6, 13, 14, 0)
    valid_res = datetime(2026, 6, 10, 14, 0)
    invalid_res = datetime(2026, 6, 10, 9, 0)

    assert _select_sla_stop_dt(reg, close, valid_res, "close_dt") == close
    assert _select_sla_stop_dt(reg, close, valid_res, "resolved_dt") == valid_res
    assert (
        _select_sla_stop_dt(reg, close, valid_res, "resolved_dt_if_valid_else_close_dt")
        == valid_res
    )
    assert (
        _select_sla_stop_dt(reg, close, invalid_res, "resolved_dt_if_valid_else_close_dt") == close
    )


@pytest.mark.unit
def test_client_resolved_timestamp_and_april_boundary(tmp_path: Path) -> None:
    """Verify March CLOSE_DT-3d, April RESOLVED_DT, boundary, and no CLOSE_DT fallback."""
    from src.transformation.transform import (
        compute_resolved_timestamp,
        resolve_applicable_sla_target,
    )

    # 1. March 2026 complaint -> CLOSE_DT - 3 calendar days
    mar_reg = datetime(2026, 3, 15, 10, 0)
    mar_close = datetime(2026, 3, 19, 14, 30)
    assert compute_resolved_timestamp(mar_reg, mar_close, None) == datetime(2026, 3, 16, 14, 30)

    # 2. Boundary just before 2026-04-01 00:00:00 -> still uses CLOSE_DT - 3 days
    b_pre = datetime(2026, 3, 31, 23, 59, 59)
    b_pre_close = datetime(2026, 4, 4, 10, 0)
    assert compute_resolved_timestamp(b_pre, b_pre_close, None) == datetime(2026, 4, 1, 10, 0)

    # 3. Boundary at 2026-04-01 00:00:00 -> uses RESOLVED_DT
    b_apr = datetime(2026, 4, 1, 0, 0, 0)
    b_apr_close = datetime(2026, 4, 5, 10, 0)
    b_apr_res = datetime(2026, 4, 2, 11, 15)
    assert compute_resolved_timestamp(b_apr, b_apr_close, b_apr_res) == b_apr_res

    # 4. Missing RESOLVED_DT on/after 2026-04-01 -> stays None (never falls back to CLOSE_DT)
    assert compute_resolved_timestamp(b_apr, b_apr_close, None) is None

    # 5. Historical Leakage SLA selection by registration date (48h < Apr 1; 24h >= Apr 1)
    tmap = {"LEAKAGE": (24, "WORKING"), "NO WATER": (12, "24X7")}
    assert resolve_applicable_sla_target("LEAKAGE", b_pre, tmap) == (48, "WORKING")
    assert resolve_applicable_sla_target("LEAKAGE", b_apr, tmap) == (24, "WORKING")
    assert resolve_applicable_sla_target("NO WATER", b_pre, tmap) == (12, "24X7")

    # End-to-end transform verification across boundary and missing post-Apr RESOLVED_DT
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            # Pre-April Leakage: reg 2026-03-31 10:00, close 2026-04-07 10:00 -> resolved 2026-04-04 10:00
            # Elapsed working hours = 30.0h -> WITHIN 48h historical SLA!
            {
                "COMP_NO": "TS_MAR",
                "REG_DT": "31-03-2026 10:00",
                "CLOSE_DT": "07-04-2026 10:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "U1",
                "MOBILE": "9000000021",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            # Post-April Leakage: reg 2026-04-01 10:00, resolved 2026-04-06 10:00 -> 30.0h -> LATE for 24h!
            {
                "COMP_NO": "TS_APR",
                "REG_DT": "01-04-2026 10:00",
                "CLOSE_DT": "09-04-2026 10:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "U2",
                "MOBILE": "9000000022",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "06-04-2026 10:00",
            },
            # Post-April Leakage with missing RESOLVED_DT -> must NOT substitute CLOSE_DT
            {
                "COMP_NO": "TS_APR_MISS",
                "REG_DT": "02-04-2026 10:00",
                "CLOSE_DT": "05-04-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": "U3",
                "MOBILE": "9000000023",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_04.csv", index=False)

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "ts.duckdb",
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
        as_of_timestamp="2026-05-01 00:00:00",
    )
    ingest_all_months(settings=cfg)
    fact_c, _ = transform_complaints(settings=cfg)
    by_id = fact_c.set_index("comp_no")

    assert int(by_id.loc["TS_MAR", "time_allowed_hrs"]) == 48
    assert pd.Timestamp(by_id.loc["TS_MAR", "sla_stop_dt"]).to_pydatetime() == datetime(
        2026, 4, 4, 10, 0
    )
    assert bool(by_id.loc["TS_MAR", "is_resolved"]) is True
    assert bool(by_id.loc["TS_MAR", "is_within_sla"]) is True

    assert int(by_id.loc["TS_APR", "time_allowed_hrs"]) == 24
    assert pd.Timestamp(by_id.loc["TS_APR", "sla_stop_dt"]).to_pydatetime() == datetime(
        2026, 4, 6, 10, 0
    )
    assert bool(by_id.loc["TS_APR", "is_resolved"]) is True
    assert bool(by_id.loc["TS_APR", "is_within_sla"]) is False

    assert int(by_id.loc["TS_APR_MISS", "time_allowed_hrs"]) == 24
    assert pd.isna(by_id.loc["TS_APR_MISS", "sla_stop_dt"])
    assert bool(by_id.loc["TS_APR_MISS", "is_resolved"]) is False


@pytest.mark.unit
def test_backlog_ageing_buckets_oldest_first_and_daily_accounting(tmp_path: Path) -> None:
    """Verify all 5 ageing buckets, oldest-first overdue list, and daily backlog balance."""
    from src.analytics.backlog_metrics import (
        get_ageing_breakdown,
        get_overdue_complaints,
        get_zone_pending_summary,
    )

    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )

    # AS_OF = 2026-05-10 12:00:00 -> open complaints spanning all 5 ageing buckets + 1 closed
    pd.DataFrame(
        [
            {
                "COMP_NO": "AGE_GT7D",
                "REG_DT": "01-05-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": "A1",
                "MOBILE": "9000000001",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "AGE_3_7D",
                "REG_DT": "06-05-2026 12:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": "A2",
                "MOBILE": "9000000002",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "AGE_48_72H",
                "REG_DT": "08-05-2026 00:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 2",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "A3",
                "MOBILE": "9000000003",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "AGE_24_48H",
                "REG_DT": "09-05-2026 00:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 2",
                "STATUS": "IN PROGRESS",
                "SOURCE": "CALL",
                "CONSUMER": "A4",
                "MOBILE": "9000000004",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "AGE_0_24H",
                "REG_DT": "10-05-2026 06:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 1",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": "A5",
                "MOBILE": "9000000005",
                "LOCALITY": "Rishi Nagar",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "CLOSED_1",
                "REG_DT": "05-05-2026 10:00",
                "CLOSE_DT": "07-05-2026 10:00",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "A6",
                "MOBILE": "9000000006",
                "LOCALITY": "Rishi Nagar",
                "RESOLVED_DT": "06-05-2026 10:00",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_05.csv", index=False)

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "backlog.duckdb",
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
        as_of_timestamp="2026-05-10 12:00:00",
    )
    ingest_all_months(settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    age_df = get_ageing_breakdown(db_path=cfg.duckdb_path)
    assert age_df["ageing_bucket"].tolist() == ["0-24h", "24-48h", "48-72h", "3-7d", ">7d"]
    assert int(age_df["open_complaints"].sum()) == 5
    # 0-24h is 6h old (<12h 24X7 target), remaining 4 are overdue
    assert int(age_df["overdue_complaints"].sum()) == 4

    overdue_df = get_overdue_complaints(db_path=cfg.duckdb_path)
    assert overdue_df["comp_no"].tolist() == [
        "AGE_GT7D",
        "AGE_3_7D",
        "AGE_48_72H",
        "AGE_24_48H",
    ]
    zone_pend = get_zone_pending_summary(db_path=cfg.duckdb_path)
    assert int(zone_pend["pending_complaints"].sum()) == 5
    assert int(zone_pend["overdue_complaints"].sum()) == 4

    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        mismatches = conn.execute(
            """
            SELECT
                COUNT(*) FILTER (
                    WHERE opening_backlog + complaints_opened - complaints_resolved != closing_backlog
                ),
                COUNT(*) FILTER (WHERE overdue_complaints > closing_backlog)
            FROM daily_service_metrics
            """
        ).fetchone()
    assert mismatches == (0, 0)


@pytest.mark.integration
def test_live_warehouse_metrics_and_documented_sql_reproducibility() -> None:
    """Verify every KPI and documented SQL query reproduces against the 12-month warehouse."""
    from src.analytics.backlog_metrics import get_ageing_breakdown, get_overdue_complaints
    from src.analytics.incident_metrics import get_incident_summary
    from src.analytics.sla_metrics import get_leakage_zone_ranking, get_sla_by_category
    from src.utils.config import PROJECT_ROOT, get_settings

    settings = get_settings()
    if not settings.duckdb_path.is_file():
        pytest.skip("Warehouse civicpulse.duckdb not yet built.")

    sql_file = PROJECT_ROOT / "sql" / "analytics" / "kpi_verification.sql"
    assert sql_file.is_file()
    statements = [s.strip() for s in sql_file.read_text(encoding="utf-8").split(";") if s.strip()]
    assert len(statements) == 7

    with duckdb_connection(db_path=settings.duckdb_path, read_only=True) as conn:
        q_comp = conn.execute(statements[0]).fetchone()
        q_sla = conn.execute(statements[1]).fetchone()
        q_backlog = conn.execute(statements[2]).fetchone()
        q_ageing_df = conn.execute(statements[3]).df()
        q_inc = conn.execute(statements[4]).fetchone()
        q_leak_df = conn.execute(statements[5]).df()
        q_daily_inv = conn.execute(statements[6]).fetchone()

    comp_kpis = get_complaint_kpis(db_path=settings.duckdb_path)
    sla_kpis = get_sla_kpis(db_path=settings.duckdb_path)
    backlog_kpis = get_backlog_kpis(db_path=settings.duckdb_path)
    ageing_df = get_ageing_breakdown(db_path=settings.duckdb_path)
    inc_kpis = get_incident_summary(db_path=settings.duckdb_path)
    leak_rank_df = get_leakage_zone_ranking(use_zone_group=True, db_path=settings.duckdb_path)
    cat_df = get_sla_by_category(db_path=settings.duckdb_path)
    overdue_df = get_overdue_complaints(limit=50, db_path=settings.duckdb_path)

    assert comp_kpis["total_complaints"] == int(q_comp[0])
    assert comp_kpis["resolved_complaints"] == int(q_comp[2])
    assert comp_kpis["open_complaints"] == int(q_comp[3])
    assert sla_kpis["sla_evaluated_count"] == int(q_sla[0])
    assert sla_kpis["within_sla_count"] == int(q_sla[1])
    assert sla_kpis["late_resolved_count"] == int(q_sla[2])
    assert sla_kpis["sla_compliance_pct"] == pytest.approx(float(q_sla[3]))
    assert sla_kpis["median_resolution_hours"] == pytest.approx(float(q_sla[4]))
    assert sla_kpis["p90_resolution_hours"] == pytest.approx(float(q_sla[5]))
    assert backlog_kpis["open_backlog"] == int(q_backlog[1])
    assert backlog_kpis["overdue_complaints"] == int(q_backlog[2])
    pd.testing.assert_frame_equal(ageing_df, q_ageing_df)
    assert inc_kpis["total_incidents"] == int(q_inc[0])
    assert inc_kpis["total_associated_complaints"] == int(q_inc[1])
    assert inc_kpis["multi_complaint_incidents"] == int(q_inc[2])
    assert int(q_daily_inv[0]) == 0
    assert int(q_daily_inv[1]) == 0
    assert leak_rank_df["zone"].tolist() == q_leak_df["zone"].tolist()
    assert int(cat_df["registered"].sum()) == comp_kpis["total_complaints"]
    assert overdue_df["reg_dt"].is_monotonic_increasing
