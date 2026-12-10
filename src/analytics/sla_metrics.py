"""Central SQL-backed SLA, resolution time, and zone leakage analytics for CivicPulse.

Implements KPIs E–H (Median resolution time, P90 resolution time, SLA compliance %,
and Late resolved complaints) and the analytical tables answering KJSL's core question:
"Which zones miss the leak repair target most often, and is it getting better or worse
over the twelve months?"
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from src.analytics.complaint_metrics import build_complaint_where_clause
from src.database.connection import duckdb_connection
from src.utils.config import get_settings


def get_sla_kpis(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Compute central SLA KPIs (E–H) over resolved complaints with valid targets."""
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
                COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL)
                    AS sla_evaluated_count,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla_count,
                COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_resolved_count,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS sla_compliance_pct,
                ROUND(
                    MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL),
                    2
                ) AS median_resolution_hours,
                ROUND(
                    QUANTILE_CONT(sla_resolution_hours, 0.90)
                        FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL),
                    2
                ) AS p90_resolution_hours,
                MAX(sla_clock_stop_rule) AS sla_clock_stop_rule
            FROM fact_complaints
            WHERE {where_sql}
            """,
            params,
        ).fetchone()

    return {
        "sla_evaluated_count": int(row[0] or 0),
        "within_sla_count": int(row[1] or 0),
        "late_resolved_count": int(row[2] or 0),
        "sla_compliance_pct": float(row[3] or 0.0),
        "median_resolution_hours": float(row[4] or 0.0),
        "p90_resolution_hours": float(row[5] or 0.0),
        "sla_clock_stop_rule": str(row[6] or "resolved_dt_client"),
        "is_provisional": False,
    }


def get_sla_by_category(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return SLA performance, median, and P90 resolution hours by category."""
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
                MAX(time_allowed_hrs) AS time_allowed_hrs,
                MAX(clock_type) AS clock_type,
                COUNT(*) AS registered,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla,
                COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_resolved,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS sla_compliance_pct,
                ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2)
                    AS median_resolution_hours,
                ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2)
                    AS p90_resolution_hours
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY category
            ORDER BY sla_compliance_pct ASC, late_resolved DESC
            """,
            params,
        ).df()


def get_sla_by_zone(
    use_zone_group: bool = False,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return ranked zone performance across all complaints and leakage repairs."""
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
                ROW_NUMBER() OVER (
                    ORDER BY
                        ROUND(
                            100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                            / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                            1
                        ) ASC,
                        COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
                        {zone_col}
                ) AS rank_worst_first,
                {zone_col} AS zone,
                COUNT(*) AS total_complaints,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved_complaints,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_complaints,
                COUNT(*) FILTER (WHERE is_overdue) AS overdue_complaints,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla,
                COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_resolved,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS sla_compliance_pct,
                COUNT(*) FILTER (WHERE category = 'LEAKAGE') AS total_leakage,
                COUNT(*) FILTER (WHERE category = 'LEAKAGE' AND is_late IS TRUE)
                    AS late_leakage_repairs,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE category = 'LEAKAGE' AND is_within_sla IS TRUE)
                    / NULLIF(
                        COUNT(*) FILTER (
                            WHERE category = 'LEAKAGE' AND is_resolved AND is_within_sla IS NOT NULL
                        ),
                        0
                    ),
                    1
                ) AS leakage_sla_pct,
                ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2)
                    AS median_resolution_hours,
                ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2)
                    AS p90_resolution_hours
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY {zone_col}
            ORDER BY sla_compliance_pct ASC, late_resolved DESC, zone
            """,
            params,
        ).df()


def get_monthly_sla_trend(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return monthly SLA compliance %, late count, median, and P90 resolution time."""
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
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla,
                COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_resolved,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS sla_compliance_pct,
                ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2)
                    AS median_resolution_hours,
                ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2)
                    AS p90_resolution_hours
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY reporting_month
            ORDER BY reporting_month
            """,
            params,
        ).df()


def get_resolution_time_samples(
    limit: int = 10000,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return resolved complaint durations for histogram/boxplot visualizations."""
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
                zone_name,
                sla_resolution_hours,
                time_allowed_hrs,
                is_within_sla
            FROM fact_complaints
            WHERE {where_sql}
              AND is_resolved
              AND sla_resolution_hours IS NOT NULL
            LIMIT ?
            """,
            [*params, limit],
        ).df()


def get_leakage_zone_ranking(
    use_zone_group: bool = False,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Answer client question part 1: zone ranking on leakage repair SLA misses."""
    del categories  # Leakage ranking is always scoped to LEAKAGE
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = build_complaint_where_clause(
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
                        ROUND(
                            100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                            / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                            1
                        ) ASC
                ) AS miss_rank,
                {zone_col} AS zone,
                COUNT(*) AS total_leakage,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved_leakage,
                COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla,
                COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_repairs,
                COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_leakage,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS leakage_sla_pct,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_late IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS miss_rate_pct,
                ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2)
                    AS median_working_hrs,
                ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2)
                    AS p90_working_hrs
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY {zone_col}
            ORDER BY late_repairs DESC, leakage_sla_pct ASC
            """,
            params,
        ).df()


def get_leakage_monthly_zone_trend(
    use_zone_group: bool = False,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Answer client question part 2: 12-month leakage trend across zones."""
    del categories  # Leakage trend is always scoped to LEAKAGE
    zone_col = "zone_group" if use_zone_group else "zone_name"
    where_sql, params = build_complaint_where_clause(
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
                COUNT(*) AS total_leakage,
                COUNT(*) FILTER (WHERE is_resolved) AS resolved_leakage,
                COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_repairs,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                    / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                    1
                ) AS leakage_sla_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY reporting_month, {zone_col}
            ORDER BY reporting_month, zone
            """,
            params,
        ).df()
