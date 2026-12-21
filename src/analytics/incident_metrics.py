"""Incident grouping and SQL-backed incident analytics for CivicPulse.

Implements the client incident rule (BRD R15 / R16 / R17):
- Complaints of the same canonical category, zone, and locality registered within
  `incident_window_hours` (default 6 hours) of the incident's first complaint are
  grouped into one incident.
- Incident resolution status follows configurable `incident_resolution_rule`
  (`last_resolved` default vs `first_resolved`, BRD Open Point 2).
"""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from src.analytics.measures import (
    median_time_to_close_sql,
    open_backlog_sql,
    p90_time_to_close_sql,
    volume_sql,
    within_time_allowed_pct_sql,
)
from src.database.connection import duckdb_connection
from src.transformation.sla_calculator import evaluate_sla_outcome
from src.utils.config import Settings, get_settings


def assign_incidents(
    complaints_df: pd.DataFrame,
    window_hours: float = 6.0,
    resolution_rule: str = "threshold_90_pct",
    as_of_ts: datetime | None = None,
    resolution_threshold: float = 0.90,
    work_start: time = time(10, 0),
    work_end: time = time(17, 30),
    holidays: frozenset[date] = frozenset(),
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Assign `incident_id` to complaints and construct `fact_incidents` DataFrame.

    Args:
        complaints_df: Transformed complaint DataFrame containing `comp_no`, `category`,
            `zone_name`, `zone_group`, `locality`, `reg_dt`, `sla_stop_dt`,
            `time_allowed_hrs`, `clock_type`, `sla_resolution_hours`, `is_resolved`,
            and `is_within_sla`.
        window_hours: Maximum elapsed hours from the first complaint in a group.
        resolution_rule: `"threshold_90_pct"` (default), `"last_resolved"`, or `"first_resolved"`.
        as_of_ts: Reference timestamp for unresolved incident duration/overdue flags.
        resolution_threshold: Resolution fraction for `threshold_90_pct` (default `0.90`).
        work_start: Working clock daily start time (`10:00`).
        work_end: Working clock daily end time (`17:30`).
        holidays: Public holiday dates excluded from working hours.

    Returns:
        `(complaints_with_incidents_df, fact_incidents_df)`
    """
    if complaints_df.empty:
        empty_inc = pd.DataFrame(
            columns=[
                "incident_id",
                "reporting_month",
                "category",
                "zone_name",
                "zone_group",
                "locality",
                "first_reg_dt",
                "last_reg_dt",
                "complaint_count",
                "required_resolved_count",
                "resolved_complaint_count",
                "pending_complaint_count",
                "resolved_pct",
                "is_burst_main",
                "incident_status",
                "incident_stop_dt",
                "duration_hours",
                "raw_elapsed_hours",
                "time_allowed_hrs",
                "clock_type",
                "is_within_sla",
                "is_late",
                "is_overdue",
                "resolution_rule_applied",
            ]
        )
        out = complaints_df.copy()
        out["incident_id"] = pd.Series(dtype="object")
        return out, empty_inc

    ref_ts = as_of_ts or datetime(2026, 11, 1, 0, 0, 0)
    window_delta = timedelta(hours=window_hours)

    df = complaints_df.sort_values(
        ["category", "zone_name", "locality", "reg_dt", "comp_no"]
    ).reset_index(drop=True)

    # Single-pass O(N) grouping over plain Python tuples (avoids 26k+ DataFrame .loc slices)
    clusters: list[tuple[datetime, list[Any]]] = []
    current_key: tuple[str, str, str] | None = None
    cluster_start: datetime | None = None
    cluster_rows: list[Any] = []

    for row in df.itertuples(index=True):
        key = (str(row.category), str(row.zone_name), str(row.locality))
        reg_dt = pd.Timestamp(row.reg_dt).to_pydatetime()

        if current_key != key or cluster_start is None or (reg_dt - cluster_start) > window_delta:
            if cluster_rows and cluster_start is not None:
                clusters.append((cluster_start, cluster_rows))
            current_key = key
            cluster_start = reg_dt
            cluster_rows = [row]
        else:
            cluster_rows.append(row)

    if cluster_rows and cluster_start is not None:
        clusters.append((cluster_start, cluster_rows))

    # Sort clusters chronologically for deterministic incident IDs
    clusters.sort(key=lambda item: (item[0], str(item[1][0].comp_no)))

    incident_ids: list[str] = [""] * len(df)
    incident_rows: list[dict[str, Any]] = []
    month_counters: dict[str, int] = {}

    for cluster_start_dt, rows_in_cluster in clusters:
        month_tag = cluster_start_dt.strftime("%Y%m")
        seq = month_counters.get(month_tag, 0) + 1
        month_counters[month_tag] = seq
        incident_id = f"INC-{month_tag}-{seq:05d}"

        for r in rows_in_cluster:
            incident_ids[int(r.Index)] = incident_id

        first_row = rows_in_cluster[0]
        reg_times = [pd.Timestamp(r.reg_dt).to_pydatetime() for r in rows_in_cluster]
        first_reg = min(reg_times)
        last_reg = max(reg_times)

        total_count = len(rows_in_cluster)
        resolved_rows = [r for r in rows_in_cluster if bool(r.is_resolved)]
        resolved_count = len(resolved_rows)
        pending_count = total_count - resolved_count
        resolved_pct = round((resolved_count / total_count) * 100.0, 1) if total_count > 0 else 0.0

        stop_candidates = sorted(
            pd.Timestamp(r.sla_stop_dt).to_pydatetime()
            for r in resolved_rows
            if pd.notna(r.sla_stop_dt)
        )

        if resolution_rule == "first_resolved":
            required_resolved_count = 1
        elif resolution_rule == "last_resolved":
            required_resolved_count = total_count
        elif resolution_rule == "threshold_90_pct":
            required_resolved_count = max(1, math.ceil(resolution_threshold * total_count))
        else:
            raise ValueError(f"Unsupported incident resolution_rule: {resolution_rule!r}")

        is_inc_resolved = (
            resolved_count >= required_resolved_count
            and len(stop_candidates) >= required_resolved_count
        )
        inc_stop_dt = stop_candidates[required_resolved_count - 1] if is_inc_resolved else None

        target_hrs = (
            float(first_row.time_allowed_hrs) if pd.notna(first_row.time_allowed_hrs) else None
        )
        clock_type = str(first_row.clock_type) if pd.notna(first_row.clock_type) else "NONE"

        if is_inc_resolved and inc_stop_dt is not None:
            sla_hrs_opt, raw_hrs_opt, is_within, is_late = evaluate_sla_outcome(
                start_dt=first_reg,
                stop_dt=inc_stop_dt,
                time_allowed_hrs=target_hrs,
                clock_type=clock_type,
                work_start=work_start,
                work_end=work_end,
                holidays=holidays,
            )
            duration_hrs = float(raw_hrs_opt if raw_hrs_opt is not None else 0.0)
            sla_hrs = float(sla_hrs_opt if sla_hrs_opt is not None else max(0.0, duration_hrs))
            inc_status = "RESOLVED"
            is_overdue = False
        else:
            duration_hrs = max(0.0, (ref_ts - first_reg).total_seconds() / 3600.0)
            sla_hrs = duration_hrs
            inc_status = "OPEN"
            is_within = None
            is_late = None
            is_overdue = any(bool(r.is_overdue) for r in rows_in_cluster)

        incident_rows.append(
            {
                "incident_id": incident_id,
                "reporting_month": first_reg.strftime("%Y-%m"),
                "category": str(first_row.category),
                "zone_name": str(first_row.zone_name),
                "zone_group": str(first_row.zone_group),
                "locality": str(first_row.locality),
                "first_reg_dt": first_reg,
                "last_reg_dt": last_reg,
                "complaint_count": total_count,
                "required_resolved_count": required_resolved_count,
                "resolved_complaint_count": resolved_count,
                "pending_complaint_count": pending_count,
                "resolved_pct": resolved_pct,
                "is_burst_main": total_count >= 2,
                "incident_status": inc_status,
                "incident_stop_dt": inc_stop_dt,
                "duration_hours": round(sla_hrs, 2),
                "raw_elapsed_hours": round(duration_hrs, 2),
                "time_allowed_hrs": target_hrs,
                "clock_type": clock_type,
                "is_within_sla": is_within,
                "is_late": is_late,
                "is_overdue": is_overdue,
                "resolution_rule_applied": resolution_rule,
            }
        )

    df["incident_id"] = incident_ids
    df = df.sort_values(["reg_dt", "comp_no"]).reset_index(drop=True)
    incidents_df = pd.DataFrame(incident_rows)
    return df, incidents_df


def _build_incident_where_clause(
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> tuple[str, list[Any]]:
    """Build parameterized SQL WHERE clause for `fact_incidents` queries."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    clauses: list[str] = ["1 = 1"]
    params: list[Any] = []
    if start_date:
        clauses.append("CAST(first_reg_dt AS DATE) >= CAST(? AS DATE)")
        params.append(start_date)
    if end_date:
        clauses.append("CAST(first_reg_dt AS DATE) <= CAST(? AS DATE)")
        params.append(end_date)
    if categories:
        placeholders = ", ".join(["?"] * len(categories))
        clauses.append(f"category IN ({placeholders})")
        params.extend(categories)
    if zones:
        placeholders = ", ".join(["?"] * len(zones))
        clauses.append(f"{zone_col} IN ({placeholders})")
        params.extend(zones)
    if reporting_months:
        placeholders = ", ".join(["?"] * len(reporting_months))
        clauses.append(f"reporting_month IN ({placeholders})")
        params.extend(reporting_months)
    return " AND ".join(clauses), params


def get_incident_summary(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Query central SQL incident KPIs from `fact_incidents`."""
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        row = conn.execute(
            f"""
            SELECT
                {volume_sql()} AS total_incidents,
                COALESCE(SUM(complaint_count), 0) AS total_associated_complaints,
                COUNT(*) FILTER (WHERE complaint_count > 1) AS multi_complaint_incidents,
                COALESCE(SUM(complaint_count) FILTER (WHERE complaint_count > 1), 0)
                    AS complaints_in_multi_incidents,
                COUNT(*) FILTER (WHERE incident_status = 'RESOLVED') AS resolved_incidents,
                {open_backlog_sql(level="incident")} AS open_incidents,
                COUNT(*) FILTER (WHERE is_overdue) AS overdue_incidents,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla_incidents,
                COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_incidents,
                {median_time_to_close_sql(level="incident")} AS median_resolution_hours,
                {p90_time_to_close_sql(level="incident")} AS p90_resolution_hours
            FROM fact_incidents
            WHERE {where_sql}
            """,
            params,
        ).fetchone()

    total_inc = int(row[0] or 0)
    within = int(row[7] or 0)
    late = int(row[8] or 0)
    evaluated = within + late
    sla_pct = round((within / evaluated) * 100.0, 1) if evaluated > 0 else 0.0

    return {
        "total_incidents": total_inc,
        "total_associated_complaints": int(row[1] or 0),
        "multi_complaint_incidents": int(row[2] or 0),
        "complaints_in_multi_incidents": int(row[3] or 0),
        "resolved_incidents": int(row[4] or 0),
        "open_incidents": int(row[5] or 0),
        "overdue_incidents": int(row[6] or 0),
        "within_sla_incidents": within,
        "late_incidents": late,
        "incident_sla_compliance_pct": sla_pct,
        "median_resolution_hours": float(row[9] or 0.0),
        "p90_resolution_hours": float(row[10] or 0.0),
    }


def get_incident_breakdown(
    group_by: str = "zone_name",
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return incident metrics grouped by `reporting_month`, `zone_name`, or `category`."""
    allowed_groups = {"reporting_month", "zone_name", "zone_group", "category"}
    if group_by not in allowed_groups:
        raise ValueError(f"group_by must be one of {sorted(allowed_groups)}, got {group_by!r}.")

    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    order_col = group_by if group_by == "reporting_month" else "total_incidents DESC"
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                {group_by} AS group_key,
                {volume_sql()} AS total_incidents,
                COALESCE(SUM(complaint_count), 0) AS associated_complaints,
                COUNT(*) FILTER (WHERE complaint_count > 1) AS multi_complaint_incidents,
                COUNT(*) FILTER (WHERE incident_status = 'RESOLVED') AS resolved_incidents,
                {open_backlog_sql(level="incident")} AS open_incidents,
                {within_time_allowed_pct_sql(level="incident")} AS sla_compliance_pct,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
                COUNT(*) FILTER (WHERE is_overdue)::INTEGER AS overdue_incidents,
                {median_time_to_close_sql(level="incident")} AS median_resolution_hours,
                {p90_time_to_close_sql(level="incident")} AS p90_resolution_hours
            FROM fact_incidents
            WHERE {where_sql}
            GROUP BY {group_by}
            ORDER BY {order_col}
            """,
            params,
        ).df()


def get_multi_complaint_incidents(
    limit: int = 50,
    db_path: Path | None = None,
    settings: Settings | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
    min_complaints: int = 2,
    incident_status: str | None = None,
) -> pd.DataFrame:
    """Return multi-complaint (burst) incidents ordered by complaint count descending."""
    cfg = settings or get_settings()
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    zone_col = "zone_group" if use_zone_group else "zone_name"
    extra_clauses = ["complaint_count >= ?"]
    extra_params: list[Any] = [int(min_complaints)]
    if incident_status and incident_status != "ALL":
        extra_clauses.append("incident_status = ?")
        extra_params.append(incident_status)
    extra_sql = " AND ".join(extra_clauses)

    target = db_path or cfg.duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                incident_id,
                reporting_month,
                category,
                {zone_col} AS zone_name,
                locality,
                first_reg_dt,
                last_reg_dt,
                complaint_count,
                required_resolved_count,
                resolved_complaint_count,
                pending_complaint_count,
                resolved_pct,
                incident_status,
                incident_stop_dt,
                duration_hours,
                time_allowed_hrs,
                is_within_sla
            FROM fact_incidents
            WHERE {where_sql}
              AND {extra_sql}
            ORDER BY complaint_count DESC, first_reg_dt DESC
            LIMIT ?
            """,
            [*params, *extra_params, limit],
        ).df()


def get_leakage_incident_ranking(
    use_zone_group: bool = False,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return zone-wise incident-level leakage SLA ranking (90% resolution threshold)."""
    del categories  # Scoped strictly to LEAKAGE incidents
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        ["LEAKAGE"],
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                ROW_NUMBER() OVER (
                    ORDER BY
                        COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
                        {within_time_allowed_pct_sql(level="incident")} ASC,
                        {zone_col}
                )::INTEGER AS miss_rank,
                {zone_col} AS zone,
                {volume_sql(cast_int=True)} AS total_leakage_incidents,
                COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER
                    AS resolved_incidents,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER
                    AS within_sla_incidents,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_leakage_incidents,
                {open_backlog_sql(level="incident", cast_int=True)} AS open_incidents,
                {within_time_allowed_pct_sql(level="incident")} AS incident_leakage_sla_pct,
                {median_time_to_close_sql(level="incident")} AS median_working_hrs,
                {p90_time_to_close_sql(level="incident")} AS p90_working_hrs
            FROM fact_incidents
            WHERE {where_sql}
            GROUP BY {zone_col}
            ORDER BY late_leakage_incidents DESC, incident_leakage_sla_pct ASC, zone
            """,
            params,
        ).df()


_INCIDENT_AGE_BUCKET_SQL = """
CASE
    WHEN raw_elapsed_hours <= 24.0 THEN '0-24h'
    WHEN raw_elapsed_hours <= 48.0 THEN '24-48h'
    WHEN raw_elapsed_hours <= 72.0 THEN '48-72h'
    WHEN raw_elapsed_hours <= 168.0 THEN '3-7d'
    ELSE '>7d'
END
"""


def get_incident_sla_by_category(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return incident-level SLA compliance, counts, median, and P90 hours by category."""
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                category,
                MAX(time_allowed_hrs) AS time_allowed_hrs,
                MAX(clock_type) AS clock_type,
                {volume_sql(cast_int=True)} AS total_incidents,
                COALESCE(SUM(complaint_count), 0)::INTEGER AS associated_complaints,
                COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER
                    AS resolved_incidents,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
                {open_backlog_sql(level="incident", cast_int=True)} AS open_incidents,
                {within_time_allowed_pct_sql(level="incident")} AS sla_compliance_pct,
                {median_time_to_close_sql(level="incident")} AS median_resolution_hours,
                {p90_time_to_close_sql(level="incident")} AS p90_resolution_hours
            FROM fact_incidents
            WHERE {where_sql}
            GROUP BY category
            ORDER BY sla_compliance_pct ASC, late_incidents DESC, category
            """,
            params,
        ).df()


def get_incident_zone_ranking(
    use_zone_group: bool = False,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return ranked zone performance across all incidents and leakage incidents."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                ROW_NUMBER() OVER (
                    ORDER BY
                        {within_time_allowed_pct_sql(level="incident")} ASC,
                        COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
                        {zone_col}
                )::INTEGER AS rank_worst_first,
                {zone_col} AS zone,
                {volume_sql(cast_int=True)} AS total_incidents,
                COALESCE(SUM(complaint_count), 0)::INTEGER AS associated_complaints,
                COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER
                    AS resolved_incidents,
                {open_backlog_sql(level="incident", cast_int=True)} AS open_incidents,
                COUNT(*) FILTER (WHERE is_overdue)::INTEGER AS overdue_incidents,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
                {within_time_allowed_pct_sql(level="incident")} AS sla_compliance_pct,
                COUNT(*) FILTER (WHERE category = 'LEAKAGE')::INTEGER AS total_leakage_incidents,
                COUNT(*) FILTER (WHERE category = 'LEAKAGE' AND is_late IS TRUE)::INTEGER
                    AS late_leakage_incidents,
                {within_time_allowed_pct_sql(level="incident", extra_filter="category = 'LEAKAGE'")}
                    AS leakage_sla_pct,
                {median_time_to_close_sql(level="incident")} AS median_resolution_hours,
                {p90_time_to_close_sql(level="incident")} AS p90_resolution_hours
            FROM fact_incidents
            WHERE {where_sql}
            GROUP BY {zone_col}
            ORDER BY sla_compliance_pct ASC, late_incidents DESC, zone
            """,
            params,
        ).df()


def get_incident_resolution_time_samples(
    limit: int = 10000,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return resolved incident durations for distribution plots."""
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                category,
                zone_name,
                duration_hours,
                time_allowed_hrs,
                is_within_sla
            FROM fact_incidents
            WHERE {where_sql}
              AND incident_status = 'RESOLVED'
              AND duration_hours IS NOT NULL
            LIMIT ?
            """,
            [*params, limit],
        ).df()


def get_leakage_incident_monthly_trend(
    use_zone_group: bool = False,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return 12-month incident-level leakage SLA trend across zones."""
    del categories  # Scoped strictly to LEAKAGE incidents
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        ["LEAKAGE"],
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                reporting_month,
                {zone_col} AS zone,
                {volume_sql(cast_int=True)} AS total_leakage_incidents,
                COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER
                    AS resolved_incidents,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
                {within_time_allowed_pct_sql(level="incident")} AS incident_leakage_sla_pct
            FROM fact_incidents
            WHERE {where_sql}
            GROUP BY reporting_month, {zone_col}
            ORDER BY reporting_month, zone
            """,
            params,
        ).df()


def get_incident_backlog_kpis(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Compute incident-level open backlog, overdue count, and age KPIs."""
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) FILTER (WHERE incident_status = 'OPEN')::INTEGER AS open_incidents,
                COUNT(*) FILTER (WHERE incident_status = 'OPEN' AND is_overdue)::INTEGER
                    AS overdue_incidents,
                ROUND(
                    MEDIAN(raw_elapsed_hours) FILTER (WHERE incident_status = 'OPEN'),
                    1
                ) AS median_open_age_hours,
                ROUND(
                    MAX(raw_elapsed_hours) FILTER (WHERE incident_status = 'OPEN'),
                    1
                ) AS max_open_age_hours
            FROM fact_incidents
            WHERE {where_sql}
            """,
            params,
        ).fetchone()

    open_inc = int(row[0] or 0)
    overdue_inc = int(row[1] or 0)
    overdue_share = round((overdue_inc / open_inc) * 100.0, 1) if open_inc > 0 else 0.0
    return {
        "open_incidents": open_inc,
        "overdue_incidents": overdue_inc,
        "overdue_share_pct": overdue_share,
        "median_open_age_hours": float(row[2] or 0.0),
        "max_open_age_hours": float(row[3] or 0.0),
    }


def get_incident_ageing_breakdown(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return open incident counts by ageing bucket (`0-24h` through `>7d`)."""
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            WITH bucketed AS (
                SELECT
                    {_INCIDENT_AGE_BUCKET_SQL} AS ageing_bucket,
                    is_overdue
                FROM fact_incidents
                WHERE {where_sql}
                  AND incident_status = 'OPEN'
            )
            SELECT
                ageing_bucket,
                COUNT(*)::INTEGER AS open_incidents,
                COUNT(*) FILTER (WHERE is_overdue)::INTEGER AS overdue_incidents
            FROM bucketed
            GROUP BY ageing_bucket
            ORDER BY
                CASE ageing_bucket
                    WHEN '0-24h' THEN 1
                    WHEN '24-48h' THEN 2
                    WHEN '48-72h' THEN 3
                    WHEN '3-7d' THEN 4
                    ELSE 5
                END
            """,
            params,
        ).df()


def get_overdue_incidents(
    limit: int = 200,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
    ageing_buckets: list[str] | None = None,
    search_text: str | None = None,
) -> pd.DataFrame:
    """Return open overdue incidents ordered oldest first (`first_reg_dt ASC`)."""
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    extra_clauses: list[str] = []
    extra_params: list[Any] = []
    if ageing_buckets:
        placeholders = ", ".join(["?"] * len(ageing_buckets))
        extra_clauses.append(f"ageing_bucket IN ({placeholders})")
        extra_params.extend(ageing_buckets)
    if search_text and search_text.strip():
        pattern = f"%{search_text.strip().lower()}%"
        extra_clauses.append(
            "(LOWER(incident_id) LIKE ? OR LOWER(locality) LIKE ? OR LOWER(category) LIKE ?)"
        )
        extra_params.extend([pattern, pattern, pattern])

    extra_sql = ("WHERE " + " AND ".join(extra_clauses)) if extra_clauses else ""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            WITH overdue_base AS (
                SELECT
                    incident_id,
                    {zone_col} AS zone_name,
                    locality,
                    category,
                    complaint_count,
                    resolved_complaint_count,
                    pending_complaint_count,
                    first_reg_dt,
                    time_allowed_hrs,
                    clock_type,
                    ROUND(raw_elapsed_hours, 1) AS age_hours,
                    {_INCIDENT_AGE_BUCKET_SQL} AS ageing_bucket
                FROM fact_incidents
                WHERE {where_sql}
                  AND incident_status = 'OPEN'
                  AND is_overdue
            )
            SELECT *
            FROM overdue_base
            {extra_sql}
            ORDER BY first_reg_dt ASC, incident_id ASC
            LIMIT ?
            """,
            [*params, *extra_params, limit],
        ).df()


def get_incident_zone_pending_summary(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return open and overdue incident counts and open age summary by zone."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = _build_incident_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                {zone_col} AS zone_name,
                COUNT(*) FILTER (WHERE incident_status = 'OPEN')::INTEGER AS open_incidents,
                COUNT(*) FILTER (WHERE incident_status = 'OPEN' AND is_overdue)::INTEGER
                    AS overdue_incidents,
                ROUND(
                    MEDIAN(raw_elapsed_hours) FILTER (WHERE incident_status = 'OPEN'),
                    1
                ) AS median_open_age_hours,
                ROUND(
                    MAX(raw_elapsed_hours) FILTER (WHERE incident_status = 'OPEN'),
                    1
                ) AS max_open_age_hours
            FROM fact_incidents
            WHERE {where_sql}
            GROUP BY {zone_col}
            ORDER BY overdue_incidents DESC, open_incidents DESC, zone_name
            """,
            params,
        ).df()
