"""Unit tests for the single-definition core measures module (`src.analytics.measures`)."""

from __future__ import annotations

import re
from pathlib import Path

import duckdb
import pytest
from src.analytics.backlog_metrics import get_backlog_kpis
from src.analytics.complaint_metrics import get_complaint_kpis
from src.analytics.incident_metrics import get_incident_summary
from src.analytics.measures import (
    CORE_MEASURES,
    get_core_measures,
    median_time_to_close_sql,
    open_backlog_sql,
    p90_time_to_close_sql,
    volume_sql,
    within_time_allowed_pct_sql,
)
from src.analytics.sla_metrics import get_sla_kpis
from src.utils.config import PROJECT_ROOT, get_settings


@pytest.mark.unit
def test_core_measures_registry_contains_five_definitions() -> None:
    """Verify all five required measures are registered exactly once."""
    assert set(CORE_MEASURES.keys()) == {
        "volume",
        "median_time_to_close",
        "p90_time_to_close",
        "open_backlog",
        "within_time_allowed_pct",
    }
    assert volume_sql() == "COUNT(*)"
    assert "MEDIAN(sla_resolution_hours)" in median_time_to_close_sql(level="complaint")
    assert "QUANTILE_CONT(duration_hours, 0.90)" in p90_time_to_close_sql(level="incident")
    assert "NOT is_resolved" in open_backlog_sql(level="complaint")
    assert "incident_status = 'OPEN'" in open_backlog_sql(level="incident")
    assert "is_within_sla IS TRUE" in within_time_allowed_pct_sql(level="complaint")
    assert "is_late IS TRUE" in within_time_allowed_pct_sql(level="complaint", late_instead=True)


@pytest.mark.unit
def test_core_measures_hand_calculated_rows(tmp_path: Path) -> None:
    """Check all five measures against a small hand-made dataset with exact known answers.

    Hand-made complaint rows (6 total):
      - C1: resolved, 10.0 hrs, within SLA (True)
      - C2: resolved, 20.0 hrs, within SLA (True)
      - C3: resolved, 30.0 hrs, late (False)
      - C4: resolved, 40.0 hrs, late (False)
      - C5: resolved, 50.0 hrs, within SLA (True)
      - C6: open (unresolved), NULL hrs, NULL SLA

    Known answers:
      - volume                  = 6
      - median_time_to_close    = 30.0  (middle of [10, 20, 30, 40, 50])
      - p90_time_to_close       = 46.0  (linear interp at index 0.9*(5-1)=3.6: 40 + 0.6*10)
      - open_backlog            = 1     (C6 only)
      - within_time_allowed_pct = 60.0  (3 / 5 resolved within SLA)
      - cohort regulator %      = 50    (3 / 6 registered, rounded whole integer)
    """
    db_path = tmp_path / "hand_made.duckdb"
    with duckdb.connect(str(db_path)) as conn:
        conn.execute(
            """
            CREATE TABLE fact_complaints AS
            SELECT * FROM (VALUES
                ('C1', DATE '2026-10-01', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', TRUE,  10.0, TRUE,  FALSE),
                ('C2', DATE '2026-10-02', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', TRUE,  20.0, TRUE,  FALSE),
                ('C3', DATE '2026-10-03', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', TRUE,  30.0, FALSE, TRUE),
                ('C4', DATE '2026-10-04', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', TRUE,  40.0, FALSE, TRUE),
                ('C5', DATE '2026-10-05', '2026-10', 'METER FAULT', 'ZONE 1', 'ZONE 1', TRUE, 50.0, TRUE, FALSE),
                ('C6', DATE '2026-10-06', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', FALSE, NULL, NULL,  NULL)
            ) AS t(comp_no, reg_date, reporting_month, category, zone_name, zone_group,
                   is_resolved, sla_resolution_hours, is_within_sla, is_late);
            """
        )
        cohort_pct = conn.execute(
            f"""
            SELECT {within_time_allowed_pct_sql(cohort_resolved_col='is_resolved', decimals=0)}
            FROM fact_complaints
            """
        ).fetchone()[0]
        assert int(cohort_pct) == 50

        conn.execute(
            """
            CREATE TABLE fact_incidents AS
            SELECT * FROM (VALUES
                ('I1', TIMESTAMP '2026-10-01 10:00:00', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', 'RESOLVED', 10.0, TRUE,  FALSE),
                ('I2', TIMESTAMP '2026-10-02 10:00:00', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', 'RESOLVED', 20.0, TRUE,  FALSE),
                ('I3', TIMESTAMP '2026-10-03 10:00:00', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', 'RESOLVED', 30.0, FALSE, TRUE),
                ('I4', TIMESTAMP '2026-10-04 10:00:00', '2026-10', 'LEAKAGE', 'ZONE 1', 'ZONE 1', 'OPEN',     NULL, NULL,  NULL)
            ) AS t(incident_id, first_reg_dt, reporting_month, category, zone_name, zone_group,
                   incident_status, duration_hours, is_within_sla, is_late);
            """
        )

    comp = get_core_measures(level="complaint", db_path=db_path)
    assert comp["volume"] == 6
    assert comp["median_time_to_close_hours"] == pytest.approx(30.0)
    assert comp["p90_time_to_close_hours"] == pytest.approx(46.0)
    assert comp["open_backlog"] == 1
    assert comp["within_time_allowed_pct"] == pytest.approx(60.0)

    # Filtered check: LEAKAGE only -> [10, 20, 30, 40], open=1, within=2/4=50.0%
    leak = get_core_measures(level="complaint", db_path=db_path, categories=["LEAKAGE"])
    assert leak["volume"] == 5
    assert leak["median_time_to_close_hours"] == pytest.approx(25.0)
    assert leak["p90_time_to_close_hours"] == pytest.approx(37.0)
    assert leak["open_backlog"] == 1
    assert leak["within_time_allowed_pct"] == pytest.approx(50.0)

    # Incident level: [10, 20, 30], median=20.0, p90=28.0 (0.9*(3-1)=1.8 -> 20+0.8*10), open=1, within=2/3=66.7%
    inc = get_core_measures(level="incident", db_path=db_path)
    assert inc["volume"] == 4
    assert inc["median_time_to_close_hours"] == pytest.approx(20.0)
    assert inc["p90_time_to_close_hours"] == pytest.approx(28.0)
    assert inc["open_backlog"] == 1
    assert inc["within_time_allowed_pct"] == pytest.approx(66.7)


@pytest.mark.unit
def test_per_table_sql_files_exist_with_grain_comments() -> None:
    """Verify one documented SQL file exists for every fact, dimension, and daily table."""
    expected_sql_files = [
        PROJECT_ROOT / "sql" / "facts" / "fact_complaints.sql",
        PROJECT_ROOT / "sql" / "facts" / "fact_incidents.sql",
        PROJECT_ROOT / "sql" / "facts" / "fact_tanker_requests.sql",
        PROJECT_ROOT / "sql" / "dimensions" / "dim_category.sql",
        PROJECT_ROOT / "sql" / "dimensions" / "dim_zone.sql",
        PROJECT_ROOT / "sql" / "dimensions" / "dim_calendar.sql",
        PROJECT_ROOT / "sql" / "daily" / "daily_service_metrics.sql",
    ]
    for path in expected_sql_files:
        assert path.is_file(), f"Missing per-table SQL file: {path}"
        header = "\n".join(path.read_text(encoding="utf-8").splitlines()[:12])
        assert "-- Table:" in header, f"Missing '-- Table:' header comment in {path}"
        assert "-- Holds:" in header, f"Missing '-- Holds:' description comment in {path}"
        assert "-- Grain:" in header, f"Missing '-- Grain:' comment in {path}"


@pytest.mark.unit
def test_no_duplicate_core_measure_sql_outside_measures_module() -> None:
    """Ensure analytics, reporting, and dashboard code reuse `measures.py` exclusively."""
    scan_dirs = [
        PROJECT_ROOT / "src" / "analytics",
        PROJECT_ROOT / "src" / "reporting",
        PROJECT_ROOT / "dashboard",
    ]
    forbidden = re.compile(
        r"QUANTILE_CONT\(|"
        r"MEDIAN\((?:sla_resolution_hours|duration_hours)\)|"
        r"100\.0 \* COUNT\(\*\) FILTER \(WHERE.*is_within_sla|"
        r"COUNT\(\*\) FILTER \(WHERE NOT (?:is_resolved|resolved_by_month_end)\)"
    )
    offenders: list[str] = []
    for folder in scan_dirs:
        for py_file in sorted(folder.rglob("*.py")):
            if py_file.name == "measures.py":
                continue
            for lineno, line in enumerate(py_file.read_text(encoding="utf-8").splitlines(), start=1):
                if forbidden.search(line):
                    rel = py_file.relative_to(PROJECT_ROOT).as_posix()
                    offenders.append(f"{rel}:{lineno}: {line.strip()}")
    assert not offenders, "Duplicate core KPI SQL found outside measures.py:\n" + "\n".join(
        offenders
    )


@pytest.mark.unit
def test_core_measures_match_live_warehouse_consumers() -> None:
    """Verify `get_core_measures` agrees with complaint, SLA, backlog, and incident consumers."""
    db_path = get_settings().duckdb_path
    if not db_path.is_file():
        pytest.skip("Live DuckDB warehouse not present.")

    comp_core = get_core_measures(level="complaint", db_path=db_path)
    comp_kpis = get_complaint_kpis(db_path=db_path)
    sla_kpis = get_sla_kpis(db_path=db_path)
    backlog_kpis = get_backlog_kpis(db_path=db_path)

    assert comp_core["volume"] == comp_kpis["total_complaints"] == 26634
    assert comp_core["open_backlog"] == backlog_kpis["open_backlog"] == 2652
    assert comp_core["within_time_allowed_pct"] == pytest.approx(sla_kpis["sla_compliance_pct"])
    assert comp_core["median_time_to_close_hours"] == pytest.approx(
        sla_kpis["median_resolution_hours"]
    )
    assert comp_core["p90_time_to_close_hours"] == pytest.approx(sla_kpis["p90_resolution_hours"])

    # Filtered check (ZONE 4 LEAKAGE)
    z4_leak = get_core_measures(
        level="complaint",
        db_path=db_path,
        categories=["LEAKAGE"],
        zones=["ZONE 4"],
    )
    z4_sla = get_sla_kpis(db_path=db_path, categories=["LEAKAGE"], zones=["ZONE 4"])
    assert z4_leak["volume"] == 1061
    assert z4_leak["within_time_allowed_pct"] == pytest.approx(z4_sla["sla_compliance_pct"]) == 95.0

    inc_core = get_core_measures(level="incident", db_path=db_path)
    inc_kpis = get_incident_summary(db_path=db_path)
    assert inc_core["volume"] == inc_kpis["total_incidents"] == 25024
    assert inc_core["open_backlog"] == inc_kpis["open_incidents"] == 2637
    assert inc_core["within_time_allowed_pct"] == pytest.approx(
        inc_kpis["incident_sla_compliance_pct"]
    )
    assert inc_core["median_time_to_close_hours"] == pytest.approx(
        inc_kpis["median_resolution_hours"]
    )
    assert inc_core["p90_time_to_close_hours"] == pytest.approx(inc_kpis["p90_resolution_hours"])
