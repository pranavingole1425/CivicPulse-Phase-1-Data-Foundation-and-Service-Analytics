"""Central SQL-backed open backlog, overdue, and complaint ageing metrics."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from src.analytics.complaint_metrics import build_complaint_where_clause
from src.database.connection import duckdb_connection
from src.utils.config import get_settings


def get_backlog_kpis(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Compute KPIs I–L: Pending, Open backlog, Overdue complaints, and Median/Max age."""
    where_sql, params = build_complaint_where_clause(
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
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_complaints,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS open_backlog,
                COUNT(*) FILTER (WHERE is_overdue) AS overdue_complaints,
                ROUND(MEDIAN(age_hours) FILTER (WHERE NOT is_resolved), 1) AS median_open_age_hours,
                ROUND(MAX(age_hours) FILTER (WHERE NOT is_resolved), 1) AS max_open_age_hours
            FROM fact_complaints
            WHERE {where_sql}
            """,
            params,
        ).fetchone()

    pending = int(row[0] or 0)
    overdue = int(row[2] or 0)
    overdue_share = round((overdue / pending) * 100.0, 1) if pending > 0 else 0.0

    return {
        "pending_complaints": pending,
        "open_backlog": int(row[1] or 0),
        "overdue_complaints": overdue,
        "overdue_share_pct": overdue_share,
        "median_open_age_hours": float(row[3] or 0.0),
        "max_open_age_hours": float(row[4] or 0.0),
    }


def get_ageing_breakdown(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return open complaint counts by ageing bucket (`0-24h`, `24-48h`, `48-72h`, `3-7d`, `>7d`)."""
    where_sql, params = build_complaint_where_clause(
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
                ageing_bucket,
                COUNT(*) AS open_complaints,
                COUNT(*) FILTER (WHERE is_overdue) AS overdue_complaints
            FROM fact_complaints
            WHERE {where_sql}
              AND NOT is_resolved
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


def get_overdue_complaints(
    zone_filter: str | None = None,
    limit: int = 200,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
    ageing_buckets: list[str] | None = None,
    statuses: list[str] | None = None,
    search_text: str | None = None,
) -> pd.DataFrame:
    """Return open overdue complaints ordered OLDEST FIRST (BRD R20).

    Note: Zero PII columns are ever returned.
    """
    effective_zones = [zone_filter] if zone_filter else zones
    where_sql, params = build_complaint_where_clause(
        start_date,
        end_date,
        categories,
        effective_zones,
        reporting_months,
        use_zone_group=use_zone_group,
    )
    extra_clauses: list[str] = []
    if ageing_buckets:
        placeholders = ", ".join(["?"] * len(ageing_buckets))
        extra_clauses.append(f"ageing_bucket IN ({placeholders})")
        params.extend(ageing_buckets)
    if statuses:
        placeholders = ", ".join(["?"] * len(statuses))
        extra_clauses.append(f"status IN ({placeholders})")
        params.extend(statuses)
    if search_text and search_text.strip():
        pattern = f"%{search_text.strip().lower()}%"
        extra_clauses.append(
            "(LOWER(comp_no) LIKE ? OR LOWER(locality) LIKE ? OR LOWER(category) LIKE ?)"
        )
        params.extend([pattern, pattern, pattern])

    extra_sql = (" AND " + " AND ".join(extra_clauses)) if extra_clauses else ""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                comp_no,
                incident_id,
                {zone_col} AS zone_name,
                locality,
                category,
                status,
                primary_source,
                reg_dt,
                sla_due_dt,
                time_allowed_hrs,
                clock_type,
                ROUND(age_hours, 1) AS age_hours,
                ageing_bucket
            FROM fact_complaints
            WHERE {where_sql}
              AND is_overdue
              {extra_sql}
            ORDER BY reg_dt ASC, comp_no ASC
            LIMIT ?
            """,
            [*params, limit],
        ).df()


def get_daily_backlog_trend(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Query `daily_service_metrics` for daily opened, resolved, closing backlog, and overdue."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    clauses = ["1 = 1"]
    params: list[Any] = []
    if start_date:
        clauses.append("metric_date >= CAST(? AS DATE)")
        params.append(start_date)
    if end_date:
        clauses.append("metric_date <= CAST(? AS DATE)")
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

    where_sql = " AND ".join(clauses)
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                metric_date,
                SUM(complaints_opened) AS complaints_opened,
                SUM(complaints_resolved) AS complaints_resolved,
                SUM(opening_backlog) AS opening_backlog,
                SUM(closing_backlog) AS closing_backlog,
                SUM(overdue_complaints) AS overdue_complaints
            FROM daily_service_metrics
            WHERE {where_sql}
            GROUP BY metric_date
            ORDER BY metric_date
            """,
            params,
        ).df()


def get_zone_pending_summary(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return pending and overdue complaint counts by zone."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = build_complaint_where_clause(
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
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_complaints,
                COUNT(*) FILTER (WHERE is_overdue) AS overdue_complaints,
                ROUND(MEDIAN(age_hours) FILTER (WHERE NOT is_resolved), 1) AS median_open_age_hours,
                ROUND(MAX(age_hours) FILTER (WHERE NOT is_resolved), 1) AS max_open_age_hours
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY {zone_col}
            ORDER BY overdue_complaints DESC, pending_complaints DESC, zone_name
            """,
            params,
        ).df()
