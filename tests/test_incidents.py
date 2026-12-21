"""Tests for 6-hour incident grouping and independent complaint vs incident counts."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pandas as pd
import pytest
from src.analytics.incident_metrics import assign_incidents


def _sample_complaints() -> pd.DataFrame:
    return pd.DataFrame(
        [
            # Group 1: Two LEAKAGE complaints in ZONE 1 / Freeganj within 2 hours
            {
                "comp_no": "KJ101",
                "reporting_month": "2026-04",
                "category": "LEAKAGE",
                "zone_name": "ZONE 1",
                "zone_group": "ZONE 1",
                "locality": "Freeganj",
                "reg_dt": datetime(2026, 4, 10, 9, 0),
                "sla_stop_dt": datetime(2026, 4, 10, 12, 0),
                "time_allowed_hrs": 24,
                "clock_type": "WORKING",
                "sla_resolution_hours": 2.0,
                "is_resolved": True,
                "is_within_sla": True,
                "is_overdue": False,
            },
            {
                "comp_no": "KJ102",
                "reporting_month": "2026-04",
                "category": "LEAKAGE",
                "zone_name": "ZONE 1",
                "zone_group": "ZONE 1",
                "locality": "Freeganj",
                "reg_dt": datetime(2026, 4, 10, 11, 0),
                "sla_stop_dt": None,
                "time_allowed_hrs": 24,
                "clock_type": "WORKING",
                "sla_resolution_hours": None,
                "is_resolved": False,
                "is_within_sla": None,
                "is_overdue": True,
            },
            # Group 2: Same key, 8 hours after first (> 6h window) -> separate incident
            {
                "comp_no": "KJ103",
                "reporting_month": "2026-04",
                "category": "LEAKAGE",
                "zone_name": "ZONE 1",
                "zone_group": "ZONE 1",
                "locality": "Freeganj",
                "reg_dt": datetime(2026, 4, 10, 17, 0),
                "sla_stop_dt": datetime(2026, 4, 11, 11, 0),
                "time_allowed_hrs": 24,
                "clock_type": "WORKING",
                "sla_resolution_hours": 2.0,
                "is_resolved": True,
                "is_within_sla": True,
                "is_overdue": False,
            },
        ]
    )


@pytest.mark.unit
def test_six_hour_incident_grouping_and_resolution_rules() -> None:
    """Verify 6-hour clustering, independent counts, and last_resolved vs first_resolved."""
    df_in = _sample_complaints()

    # Default rule: last_resolved -> mixed cluster (1 resolved, 1 open) stays OPEN
    comp_last, inc_last = assign_incidents(df_in, window_hours=6.0, resolution_rule="last_resolved")
    assert len(comp_last) == 3
    assert len(inc_last) == 2
    assert int(inc_last["complaint_count"].sum()) == 3

    burst_inc = inc_last[inc_last["complaint_count"] == 2].iloc[0]
    assert bool(burst_inc["is_burst_main"]) is True
    assert burst_inc["incident_status"] == "OPEN"
    assert bool(burst_inc["is_overdue"]) is True

    # Alternate Open Point 2 rule: first_resolved -> mixed cluster counts as RESOLVED
    _, inc_first = assign_incidents(df_in, window_hours=6.0, resolution_rule="first_resolved")
    burst_first = inc_first[inc_first["complaint_count"] == 2].iloc[0]
    assert burst_first["incident_status"] == "RESOLVED"


@pytest.mark.unit
def test_incident_sql_measures_and_breakdowns(tmp_path: Path) -> None:
    """Verify SQL-backed incident KPIs, zone/category breakdowns, and burst lists."""
    from src.analytics.incident_metrics import (
        get_incident_breakdown,
        get_incident_summary,
        get_multi_complaint_incidents,
    )
    from src.database.create_tables import build_warehouse
    from src.ingestion.load_data import ingest_all_months
    from src.transformation.transform import transform_complaints
    from src.utils.config import Settings

    raw_dir = Path(tmp_path) / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )

    # 3 complaints -> 2 incidents (1 burst cluster of 2 in ZONE 4, 1 single in ZONE 1)
    pd.DataFrame(
        [
            {
                "COMP_NO": "INC_1",
                "REG_DT": "10-08-2026 10:00",
                "CLOSE_DT": "13-08-2026 13:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "C1",
                "MOBILE": "9000000101",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "10-08-2026 13:00",
            },
            {
                "COMP_NO": "INC_2",
                "REG_DT": "10-08-2026 12:30",
                "CLOSE_DT": "13-08-2026 15:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": "C2",
                "MOBILE": "9000000102",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "10-08-2026 15:00",
            },
            {
                "COMP_NO": "INC_3",
                "REG_DT": "11-08-2026 09:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 1",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": "C3",
                "MOBILE": "9000000103",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_08.csv", index=False)

    cfg = Settings(
        app_env="testing",
        duckdb_path=Path(tmp_path) / "warehouse" / "inc.duckdb",
        data_raw_dir=raw_dir,
        data_staging_dir=Path(tmp_path) / "data" / "staging",
        data_validated_dir=Path(tmp_path) / "data" / "validated",
        data_rejected_dir=Path(tmp_path) / "data" / "rejected",
        data_processed_dir=Path(tmp_path) / "data" / "processed",
        parquet_dir=Path(tmp_path) / "data" / "processed",
        targets_file=targets,
        log_dir=Path(tmp_path) / "logs",
        app_log_file=Path(tmp_path) / "logs" / "app.log",
        ingestion_log_dir=Path(tmp_path) / "logs" / "ingestion",
        reports_dir=Path(tmp_path) / "reports",
        snapshots_dir=Path(tmp_path) / "reports" / "snapshots",
        as_of_timestamp="2026-09-01 00:00:00",
    )
    ingest_all_months(settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    summary = get_incident_summary(db_path=cfg.duckdb_path)
    assert summary["total_incidents"] == 2
    assert summary["total_associated_complaints"] == 3
    assert summary["multi_complaint_incidents"] == 1
    assert summary["complaints_in_multi_incidents"] == 2
    assert summary["resolved_incidents"] == 1
    assert summary["open_incidents"] == 1
    assert summary["incident_sla_compliance_pct"] == pytest.approx(100.0)

    by_zone = get_incident_breakdown(group_by="zone_name", db_path=cfg.duckdb_path)
    assert len(by_zone) == 2
    by_cat = get_incident_breakdown(group_by="category", db_path=cfg.duckdb_path)
    assert len(by_cat) == 2
    bursts = get_multi_complaint_incidents(db_path=cfg.duckdb_path)
    assert len(bursts) == 1
    assert int(bursts.iloc[0]["complaint_count"]) == 2


@pytest.mark.unit
def test_incident_90_percent_resolution_threshold_and_sla() -> None:
    """Verify 90% ceiling threshold across 10 and 11 complaint incidents plus SLA calculation."""
    from datetime import timedelta

    def _make_cluster(total: int, resolved: int) -> pd.DataFrame:
        base = datetime(2026, 4, 6, 10, 0)  # Monday 10:00 AM
        rows = []
        for idx in range(total):
            is_res = idx < resolved
            # Resolve sequentially: 1st at +1h, ..., 9th at +9h (within 24h), 10th at +40h (would be late)
            stop_dt = (
                base + timedelta(hours=35 if idx == total - 1 else idx + 1) if is_res else None
            )
            rows.append(
                {
                    "comp_no": f"C_{total}_{idx}",
                    "reporting_month": "2026-04",
                    "category": "LEAKAGE",
                    "zone_name": "ZONE 4",
                    "zone_group": "ZONE 4",
                    "locality": "Mahakal",
                    "reg_dt": base + timedelta(minutes=idx * 5),
                    "sla_stop_dt": stop_dt,
                    "time_allowed_hrs": 24,
                    "clock_type": "WORKING",
                    "sla_resolution_hours": 1.0 if is_res else None,
                    "is_resolved": is_res,
                    "is_within_sla": True if is_res else None,
                    "is_overdue": not is_res,
                }
            )
        return pd.DataFrame(rows)

    # 8/10 = 80% -> OPEN
    _, inc_8_10 = assign_incidents(_make_cluster(10, 8), resolution_rule="threshold_90_pct")
    assert inc_8_10.iloc[0]["incident_status"] == "OPEN"
    assert int(inc_8_10.iloc[0]["required_resolved_count"]) == 9
    assert pd.isna(inc_8_10.iloc[0]["incident_stop_dt"])

    # 9/10 = 90% -> RESOLVED at 9th complaint resolution timestamp (+9h from Mon 10:00 = Mon 19:00 -> 7.5 working hrs <= 24h)
    _, inc_9_10 = assign_incidents(_make_cluster(10, 9), resolution_rule="threshold_90_pct")
    assert inc_9_10.iloc[0]["incident_status"] == "RESOLVED"
    assert pd.Timestamp(inc_9_10.iloc[0]["incident_stop_dt"]).to_pydatetime() == datetime(
        2026, 4, 6, 19, 0
    )
    assert bool(inc_9_10.iloc[0]["is_within_sla"]) is True

    # 10/10 = 100% -> remains RESOLVED using the 9th (threshold-crossing) timestamp, not the 10th
    _, inc_10_10 = assign_incidents(_make_cluster(10, 10), resolution_rule="threshold_90_pct")
    assert inc_10_10.iloc[0]["incident_status"] == "RESOLVED"
    assert pd.Timestamp(inc_10_10.iloc[0]["incident_stop_dt"]).to_pydatetime() == datetime(
        2026, 4, 6, 19, 0
    )

    # 9/11 -> ceil(0.9 * 11) = 10 -> OPEN
    _, inc_9_11 = assign_incidents(_make_cluster(11, 9), resolution_rule="threshold_90_pct")
    assert int(inc_9_11.iloc[0]["required_resolved_count"]) == 10
    assert inc_9_11.iloc[0]["incident_status"] == "OPEN"

    # 10/11 -> RESOLVED at 10th resolution timestamp
    _, inc_10_11 = assign_incidents(_make_cluster(11, 10), resolution_rule="threshold_90_pct")
    assert inc_10_11.iloc[0]["incident_status"] == "RESOLVED"
    assert pd.Timestamp(inc_10_11.iloc[0]["incident_stop_dt"]).to_pydatetime() == datetime(
        2026, 4, 6, 20, 0
    )


@pytest.mark.unit
def test_incident_parity_sla_zone_and_backlog_measures(tmp_path: Path) -> None:
    """Verify incident-level SLA by category, zone ranking, ageing, and overdue queries."""
    from src.analytics.incident_metrics import (
        get_incident_ageing_breakdown,
        get_incident_backlog_kpis,
        get_incident_breakdown,
        get_incident_sla_by_category,
        get_incident_zone_pending_summary,
        get_incident_zone_ranking,
        get_leakage_incident_monthly_trend,
        get_overdue_incidents,
    )
    from src.database.create_tables import build_warehouse
    from src.ingestion.load_data import ingest_all_months
    from src.transformation.transform import transform_complaints
    from src.utils.config import Settings

    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )

    pd.DataFrame(
        [
            {
                "COMP_NO": "IP_1",
                "REG_DT": "10-08-2026 10:00",
                "CLOSE_DT": "13-08-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "C1",
                "MOBILE": "9000000201",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "10-08-2026 12:00",
            },
            {
                "COMP_NO": "IP_2",
                "REG_DT": "10-08-2026 11:00",
                "CLOSE_DT": "13-08-2026 14:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": "C2",
                "MOBILE": "9000000202",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "10-08-2026 14:00",
            },
            {
                "COMP_NO": "IP_3",
                "REG_DT": "11-08-2026 09:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 1",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": "C3",
                "MOBILE": "9000000203",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_08.csv", index=False)

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "inc_parity.duckdb",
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
        as_of_timestamp="2026-09-01 00:00:00",
    )
    ingest_all_months(settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    bd = get_incident_breakdown(group_by="reporting_month", db_path=cfg.duckdb_path)
    assert {"within_sla_incidents", "late_incidents", "median_resolution_hours"} <= set(bd.columns)

    cat_df = get_incident_sla_by_category(db_path=cfg.duckdb_path)
    assert set(cat_df["category"]) == {"LEAKAGE", "NO WATER"}
    assert int(cat_df["associated_complaints"].sum()) == 3

    zone_df = get_incident_zone_ranking(db_path=cfg.duckdb_path)
    assert set(zone_df["zone"]) == {"ZONE 1", "ZONE 4"}

    leak_trend = get_leakage_incident_monthly_trend(db_path=cfg.duckdb_path)
    assert len(leak_trend) == 1

    inc_backlog = get_incident_backlog_kpis(db_path=cfg.duckdb_path)
    assert inc_backlog["open_incidents"] == 1
    assert inc_backlog["overdue_incidents"] == 1

    age_df = get_incident_ageing_breakdown(db_path=cfg.duckdb_path)
    assert int(age_df["open_incidents"].sum()) == 1

    overdue_df = get_overdue_incidents(db_path=cfg.duckdb_path)
    assert len(overdue_df) == 1
    assert overdue_df.iloc[0]["zone_name"] == "ZONE 1"

    zone_pend = get_incident_zone_pending_summary(db_path=cfg.duckdb_path)
    assert int(zone_pend["overdue_incidents"].sum()) == 1
