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
                "CLOSE_DT": "10-08-2026 13:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "C1",
                "MOBILE": "9000000101",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "INC_2",
                "REG_DT": "10-08-2026 12:30",
                "CLOSE_DT": "10-08-2026 15:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": "C2",
                "MOBILE": "9000000102",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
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
