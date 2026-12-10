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
    use_zone_group: bool = False,
) -> tuple[str, list[Any]]:
    """Build a parameterized SQL WHERE clause for `fact_complaints`."""
    prefix = f"{table_alias}." if table_alias else ""
    zone_col = "zone_group" if use_zone_group else "zone_name"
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
        clauses.append(f"{prefix}{zone_col} IN ({placeholders})")
        params.extend(zones)
    if reporting_months:
        placeholders = ", ".join(["?"] * len(reporting_months))
        clauses.append(f"{prefix}reporting_month IN ({placeholders})")
        params.extend(reporting_months)

    return " AND ".join(clauses), params


def get_filter_options(
    db_path: Path | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Return available date bounds, categories, zones, and months from DuckDB."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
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
                f"""
                SELECT DISTINCT {zone_col}
                FROM fact_complaints
                ORDER BY CASE WHEN {zone_col} = 'UNALLOCATED' THEN 999 ELSE 0 END, {zone_col}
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
    use_zone_group: bool = False,
) -> dict[str, int]:
    """Compute central complaint count KPIs (A–D: Total, Registered, Resolved, Open)."""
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
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return monthly registered, resolved, pending, and overdue counts."""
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
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return complaint volume, resolved, pending, and share (%) by category."""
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
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return complaint volume by intake channel (`primary_source`)."""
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
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return complaint counts by normalized register status (`OPEN`, `IN PROGRESS`, etc.)."""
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


def get_top_localities(
    limit: int = 15,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return top localities by complaint volume and pending/SLA metrics (zero PII)."""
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
                locality,
                {zone_col} AS zone,
                COUNT(*) AS total_complaints,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved_complaints,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_complaints,
                COUNT(*) FILTER (WHERE is_overdue) AS overdue_complaints,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS sla_compliance_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY locality, {zone_col}
            ORDER BY total_complaints DESC, overdue_complaints DESC, locality
            LIMIT ?
            """,
            [*params, limit],
        ).df()


def get_hourly_registration_pattern(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return complaint counts by hour of day (0-23 IST) from `reg_dt`."""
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
                EXTRACT(HOUR FROM reg_dt)::INTEGER AS reg_hour,
                COUNT(*) AS total_complaints
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY reg_hour
            ORDER BY reg_hour
            """,
            params,
        ).df()


def _build_tanker_where_clause(
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> tuple[str, list[Any]]:
    """Build parameterized SQL WHERE clause for `fact_tanker_requests` queries."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    clauses: list[str] = ["1 = 1"]
    params: list[Any] = []
    if zones:
        placeholders = ", ".join(["?"] * len(zones))
        clauses.append(f"{zone_col} IN ({placeholders})")
        params.extend(zones)
    if reporting_months:
        placeholders = ", ".join(["?"] * len(reporting_months))
        clauses.append(f"reporting_month IN ({placeholders})")
        params.extend(reporting_months)
    return " AND ".join(clauses), params


def get_tanker_requests_by_zone(
    db_path: Path | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return Mr. Parmar's separate count of non-complaint tanker requests by zone."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = _build_tanker_where_clause(
        zones=zones,
        reporting_months=reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                {zone_col} AS zone,
                COUNT(*)::INTEGER AS tanker_requests,
                COUNT(DISTINCT reporting_month)::INTEGER AS months_reported,
                ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 1) AS share_pct
            FROM fact_tanker_requests
            WHERE {where_sql}
            GROUP BY {zone_col}
            ORDER BY tanker_requests DESC, zone
            """,
            params,
        ).df()


def get_tanker_request_summary(
    db_path: Path | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, int]:
    """Return overall summary counts of excluded non-complaint tanker requests."""
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = _build_tanker_where_clause(
        zones=zones,
        reporting_months=reporting_months,
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        row = conn.execute(
            f"""
            SELECT
                COUNT(*)::INTEGER AS total_tanker_requests,
                COUNT(DISTINCT {zone_col})::INTEGER AS zones_with_tankers,
                COUNT(*) FILTER (WHERE zone_name = 'UNALLOCATED')::INTEGER
                    AS unallocated_tanker_requests,
                COUNT(DISTINCT reporting_month)::INTEGER AS months_with_tankers
            FROM fact_tanker_requests
            WHERE {where_sql}
            """,
            params,
        ).fetchone()
    return {
        "total_tanker_requests": int(row[0] or 0),
        "zones_with_tankers": int(row[1] or 0),
        "unallocated_tanker_requests": int(row[2] or 0),
        "months_with_tankers": int(row[3] or 0),
    }
