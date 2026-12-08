"""Central SQL-backed complaint volume and distribution metrics for CivicPulse.

All complaint-level KPIs (Total, Registered, Resolved, Open/Pending) are computed
through parameterized DuckDB SQL queries over `fact_complaints` so every dashboard
card, chart, and report shares a single authoritative definition.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from src.database.connection import duckdb_connection
from src.utils.config import get_settings


def build_complaint_where_clause(
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    table_alias: str = "",
) -> tuple[str, list[Any]]:
    """Build a parameterized SQL WHERE clause for `fact_complaints`."""
    prefix = f"{table_alias}." if table_alias else ""
    clauses: list[str] = ["1 = 1"]
    params: list[Any] = []

    if start_date:
        clauses.append(f"{prefix}reg_date >= CAST(? AS DATE)")
        params.append(start_date)
    if end_date:
        clauses.append(f"{prefix}reg_date <= CAST(? AS DATE)")
        params.append(end_date)
    if categories:
        placeholders = ", ".join(["?"] * len(categories))
        clauses.append(f"{prefix}category IN ({placeholders})")
        params.extend(categories)
    if zones:
        placeholders = ", ".join(["?"] * len(zones))
        clauses.append(f"{prefix}zone_name IN ({placeholders})")
        params.extend(zones)
    if reporting_months:
        placeholders = ", ".join(["?"] * len(reporting_months))
        clauses.append(f"{prefix}reporting_month IN ({placeholders})")
        params.extend(reporting_months)

    return " AND ".join(clauses), params


def get_filter_options(db_path: Path | None = None) -> dict[str, Any]:
    """Return available date bounds, categories, zones, and months from DuckDB."""
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        bounds = conn.execute("SELECT MIN(reg_date), MAX(reg_date) FROM fact_complaints").fetchone()
        cats = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT category FROM fact_complaints ORDER BY category"
            ).fetchall()
        ]
        zones = [
            r[0]
            for r in conn.execute(
                """
                SELECT DISTINCT zone_name
                FROM fact_complaints
                ORDER BY CASE WHEN zone_name = 'UNALLOCATED' THEN 999 ELSE 0 END, zone_name
                """
            ).fetchall()
        ]
        months = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT reporting_month FROM fact_complaints ORDER BY reporting_month"
            ).fetchall()
        ]

    return {
        "min_date": bounds[0] if bounds else None,
        "max_date": bounds[1] if bounds else None,
        "categories": cats,
        "zones": zones,
        "reporting_months": months,
    }


def get_complaint_kpis(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> dict[str, int]:
    """Compute central complaint count KPIs (A–D: Total, Registered, Resolved, Open)."""
    where_sql, params = build_complaint_where_clause(
        start_date, end_date, categories, zones, reporting_months
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*) AS total_complaints,
                COUNT(*) AS registered_complaints,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved_complaints,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS open_complaints,
                COUNT(*) FILTER (WHERE status = 'IN PROGRESS') AS in_progress_complaints,
                COUNT(*) FILTER (WHERE channel_count > 1) AS multi_channel_complaints
            FROM fact_complaints
            WHERE {where_sql}
            """,
            params,
        ).fetchone()

    return {
        "total_complaints": int(row[0] or 0),
        "registered_complaints": int(row[1] or 0),
        "resolved_complaints": int(row[2] or 0),
        "open_complaints": int(row[3] or 0),
        "in_progress_complaints": int(row[4] or 0),
        "multi_channel_complaints": int(row[5] or 0),
    }


def get_monthly_complaint_trend(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return monthly registered, resolved, pending, and overdue counts."""
    where_sql, params = build_complaint_where_clause(
        start_date, end_date, categories, zones, reporting_months
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                reporting_month,
                COUNT(*) AS registered,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending,
                COUNT(*) FILTER (WHERE is_overdue) AS overdue
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY reporting_month
            ORDER BY reporting_month
            """,
            params,
        ).df()


def get_category_distribution(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return complaint volume, resolved, pending, and share (%) by category."""
    where_sql, params = build_complaint_where_clause(
        start_date, end_date, categories, zones, reporting_months
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                category,
                COUNT(*) AS total_complaints,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved_complaints,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_complaints,
                ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 1) AS share_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY category
            ORDER BY total_complaints DESC, category
            """,
            params,
        ).df()


def get_source_distribution(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return complaint volume by intake channel (`primary_source`)."""
    where_sql, params = build_complaint_where_clause(
        start_date, end_date, categories, zones, reporting_months
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                primary_source AS source,
                COUNT(*) AS total_complaints,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved_complaints,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_complaints,
                ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 1) AS share_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY primary_source
            ORDER BY total_complaints DESC, primary_source
            """,
            params,
        ).df()


def get_status_distribution(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return complaint counts by normalized register status (`OPEN`, `IN PROGRESS`, etc.)."""
    where_sql, params = build_complaint_where_clause(
        start_date, end_date, categories, zones, reporting_months
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                status,
                COUNT(*) AS total_complaints,
                ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 1) AS share_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY status
            ORDER BY total_complaints DESC, status
            """,
            params,
        ).df()
