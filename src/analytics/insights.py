"""Deeper operational insights derived from cleaned per-CSV data and DuckDB warehouse.

All metrics are computed strictly from observed records in `fact_complaints`,
`fact_incidents`, `fact_tanker_requests`, and `data/validated/cleaning_manifest.csv`
without inventing operational causes or exposing PII.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from src.analytics.complaint_metrics import build_complaint_where_clause
from src.analytics.measures import (
    median_time_to_close_sql,
    open_backlog_sql,
    p90_time_to_close_sql,
    volume_sql,
    within_time_allowed_pct_sql,
)
from src.database.connection import duckdb_connection
from src.utils.config import get_settings


def get_zone_category_hotspots(
    limit: int = 15,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return top `zone x category` pairs ranked by late SLA misses and overdue backlog."""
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
                {zone_col} AS zone,
                category,
                {volume_sql(cast_int=True)} AS total_complaints,
                COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_complaints,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
                {open_backlog_sql(cast_int=True)} AS pending_complaints,
                COUNT(*) FILTER (WHERE is_overdue)::INTEGER AS overdue_complaints,
                {within_time_allowed_pct_sql()} AS sla_compliance_pct,
                {median_time_to_close_sql()} AS median_resolution_hours,
                {p90_time_to_close_sql()} AS p90_resolution_hours
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY {zone_col}, category
            ORDER BY late_complaints DESC, overdue_complaints DESC, total_complaints DESC
            LIMIT ?
            """,
            [*params, limit],
        ).df()


def get_locality_hotspots(
    limit: int = 15,
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Return localities ranked by SLA misses, burst incidents, and pending backlog."""
    where_sql, params = build_complaint_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        table_alias="c",
        use_zone_group=use_zone_group,
    )
    inc_where_sql, inc_params = build_complaint_where_clause(
        start_date,
        end_date,
        categories,
        zones,
        reporting_months,
        table_alias="fc",
        use_zone_group=use_zone_group,
    )
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            WITH inc_by_loc AS (
                SELECT
                    fi.locality,
                    COUNT(DISTINCT fi.incident_id) FILTER (WHERE fi.complaint_count > 1)::INTEGER
                        AS burst_incidents
                FROM fact_incidents AS fi
                WHERE fi.incident_id IN (
                    SELECT DISTINCT fc.incident_id
                    FROM fact_complaints AS fc
                    WHERE {inc_where_sql}
                )
                GROUP BY fi.locality
            )
            SELECT
                c.locality,
                COUNT(*)::INTEGER AS total_complaints,
                COUNT(*) FILTER (WHERE c.is_late IS TRUE)::INTEGER AS late_complaints,
                {open_backlog_sql("c", cast_int=True)} AS pending_complaints,
                COUNT(*) FILTER (WHERE c.is_overdue)::INTEGER AS overdue_complaints,
                COALESCE(MAX(ibl.burst_incidents), 0)::INTEGER AS burst_incidents,
                {within_time_allowed_pct_sql("c")} AS sla_compliance_pct
            FROM fact_complaints AS c
            LEFT JOIN inc_by_loc AS ibl ON ibl.locality = c.locality
            WHERE {where_sql}
            GROUP BY c.locality
            ORDER BY late_complaints DESC, burst_incidents DESC, total_complaints DESC
            LIMIT ?
            """,
            [*inc_params, *params, limit],
        ).df()


def get_time_window_insights(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Compare working-hour vs off-hour and weekday vs Sunday intake & SLA metrics."""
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
        window_df = conn.execute(
            f"""
            SELECT
                CASE
                    WHEN EXTRACT(HOUR FROM reg_dt) BETWEEN 10 AND 17 THEN 'Working Hours (10:00-17:59)'
                    ELSE 'Off-Hours (18:00-09:59)'
                END AS registration_window,
                {volume_sql(cast_int=True)} AS total_complaints,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
                {within_time_allowed_pct_sql()} AS sla_compliance_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY 1
            ORDER BY total_complaints DESC
            """,
            params,
        ).df()

        dow_df = conn.execute(
            f"""
            SELECT
                EXTRACT(ISODOW FROM reg_dt)::INTEGER AS iso_dow,
                STRFTIME(reg_dt, '%A') AS day_of_week,
                {volume_sql(cast_int=True)} AS total_complaints,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
                {within_time_allowed_pct_sql()} AS sla_compliance_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY 1, 2
            ORDER BY iso_dow
            """,
            params,
        ).df()

    return {
        "registration_windows": window_df.to_dict(orient="records"),
        "day_of_week_breakdown": dow_df.to_dict(orient="records"),
    }


def get_channel_efficiency_insights(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> pd.DataFrame:
    """Compare intake channels by volume, multi-channel follow-ups, pending rate, and SLA %."""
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
                COUNT(*)::INTEGER AS total_complaints,
                COUNT(*) FILTER (WHERE channel_count > 1)::INTEGER AS multi_channel_complaints,
                ROUND(
                    100.0 * COUNT(*) FILTER (WHERE channel_count > 1) / NULLIF(COUNT(*), 0),
                    1
                ) AS multi_channel_pct,
                {open_backlog_sql(cast_int=True)} AS pending_complaints,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
                {within_time_allowed_pct_sql()} AS sla_compliance_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY primary_source
            ORDER BY total_complaints DESC, source
            """,
            params,
        ).df()


def get_policy_and_seasonal_insights(
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Compare Pre-April (`48h` Leakage) vs April+ (`24h` Leakage) and Monsoon vs Non-Monsoon."""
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
        regime_df = conn.execute(
            f"""
            SELECT
                CASE
                    WHEN reg_dt < TIMESTAMP '2026-04-01 00:00:00'
                        THEN 'Pre-Apr 2026 (48h Leakage SLA)'
                    ELSE 'Apr 2026+ (24h Leakage SLA)'
                END AS sla_regime,
                COUNT(*)::INTEGER AS total_complaints,
                COUNT(*) FILTER (WHERE category = 'LEAKAGE')::INTEGER AS leakage_complaints,
                COUNT(*) FILTER (WHERE category = 'LEAKAGE' AND is_late IS TRUE)::INTEGER
                    AS leakage_late,
                {within_time_allowed_pct_sql(extra_filter="category = 'LEAKAGE'")}
                    AS leakage_sla_pct,
                {within_time_allowed_pct_sql()} AS overall_sla_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY 1
            ORDER BY 1 DESC
            """,
            params,
        ).df()

        season_df = conn.execute(
            f"""
            SELECT
                CASE
                    WHEN reporting_month IN ('2026-07', '2026-08', '2026-09')
                        THEN 'Monsoon Peak (Jul-Sep)'
                    ELSE 'Non-Monsoon'
                END AS season,
                {volume_sql(cast_int=True)} AS total_complaints,
                COUNT(DISTINCT reporting_month)::INTEGER AS months_count,
                ROUND(
                    COUNT(*)::DOUBLE / NULLIF(COUNT(DISTINCT reporting_month), 0),
                    1
                ) AS avg_monthly_complaints,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
                {within_time_allowed_pct_sql()} AS sla_compliance_pct
            FROM fact_complaints
            WHERE {where_sql}
            GROUP BY 1
            ORDER BY avg_monthly_complaints DESC
            """,
            params,
        ).df()

    return {
        "sla_regime_comparison": regime_df.to_dict(orient="records"),
        "seasonal_comparison": season_df.to_dict(orient="records"),
    }


def get_cleaning_manifest_summary(validated_dir: Path | None = None) -> dict[str, Any]:
    """Summarize per-CSV cleaning results from `data/validated/cleaning_manifest.csv`."""
    target_dir = validated_dir or get_settings().data_validated_dir
    manifest_path = target_dir / "cleaning_manifest.csv"
    if not manifest_path.is_file():
        return {"available": False, "files": [], "totals": {}}

    df = pd.read_csv(manifest_path)
    monthly = df[df["file_kind"] == "monthly_complaints"] if not df.empty else df
    totals = {
        "files_cleaned": int(len(df)),
        "monthly_files_cleaned": int(len(monthly)),
        "raw_rows": int(monthly["raw_rows"].sum()) if not monthly.empty else 0,
        "cleaned_rows": int(monthly["cleaned_rows"].sum()) if not monthly.empty else 0,
        "rejected_rows": int(monthly["rejected_rows"].sum()) if not monthly.empty else 0,
        "tanker_rows": int(monthly["tanker_rows"].sum()) if not monthly.empty else 0,
        "category_variants_normalized": (
            int(monthly["category_variants_normalized"].sum()) if not monthly.empty else 0
        ),
        "zone_variants_normalized": (
            int(monthly["zone_variants_normalized"].sum()) if not monthly.empty else 0
        ),
        "locality_variants_normalized": (
            int(monthly["locality_variants_normalized"].sum()) if not monthly.empty else 0
        ),
        "status_variants_normalized": (
            int(monthly["status_variants_normalized"].sum()) if not monthly.empty else 0
        ),
        "tz_adjusted_rows": int(monthly["tz_adjusted_rows"].sum()) if not monthly.empty else 0,
    }
    return {
        "available": True,
        "manifest_path": str(manifest_path),
        "totals": totals,
        "files": df.to_dict(orient="records"),
    }


def generate_executive_insights(
    db_path: Path | None = None,
    validated_dir: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Assemble quantitative operational insights across cleaned CSVs and DuckDB."""
    filter_kwargs: dict[str, Any] = {
        "db_path": db_path,
        "start_date": start_date,
        "end_date": end_date,
        "categories": categories,
        "zones": zones,
        "reporting_months": reporting_months,
        "use_zone_group": use_zone_group,
    }

    hotspots_df = get_zone_category_hotspots(limit=10, **filter_kwargs)
    localities_df = get_locality_hotspots(limit=10, **filter_kwargs)
    time_windows = get_time_window_insights(**filter_kwargs)
    channels_df = get_channel_efficiency_insights(**filter_kwargs)
    policy_season = get_policy_and_seasonal_insights(**filter_kwargs)
    cleaning_summary = get_cleaning_manifest_summary(validated_dir=validated_dir)

    highlights: list[str] = []
    if not hotspots_df.empty:
        top_spot = hotspots_df.iloc[0]
        highlights.append(
            f"Top SLA miss hotspot: {top_spot['zone']} / {top_spot['category']} with "
            f"{int(top_spot['late_complaints'])} late complaints ({top_spot['sla_compliance_pct']}% SLA)."
        )
    if not localities_df.empty:
        top_loc = localities_df.iloc[0]
        highlights.append(
            f"Top locality hotspot: {top_loc['locality']} with "
            f"{int(top_loc['late_complaints'])} late complaints and "
            f"{int(top_loc['burst_incidents'])} burst clusters."
        )
    seasons = policy_season.get("seasonal_comparison", [])
    if len(seasons) == 2:
        monsoon = next((s for s in seasons if "Monsoon" in str(s["season"])), None)
        non_monsoon = next((s for s in seasons if s["season"] == "Non-Monsoon"), None)
        if monsoon and non_monsoon and non_monsoon["avg_monthly_complaints"]:
            surge = round(
                (
                    (monsoon["avg_monthly_complaints"] - non_monsoon["avg_monthly_complaints"])
                    / non_monsoon["avg_monthly_complaints"]
                )
                * 100.0,
                1,
            )
            highlights.append(
                f"Monsoon peak (Jul-Sep) averages {monsoon['avg_monthly_complaints']} complaints/month "
                f"({surge:+.1f}% vs {non_monsoon['avg_monthly_complaints']} in non-monsoon months)."
            )
    if cleaning_summary.get("available"):
        t = cleaning_summary["totals"]
        highlights.append(
            f"Per-CSV cleaning normalized {t['category_variants_normalized']:,} category, "
            f"{t['zone_variants_normalized']:,} zone, {t['locality_variants_normalized']:,} locality, "
            f"and {t['status_variants_normalized']:,} status variants across "
            f"{t['monthly_files_cleaned']} monthly CSVs."
        )

    return {
        "highlights": highlights,
        "zone_category_hotspots": hotspots_df.to_dict(orient="records"),
        "locality_hotspots": localities_df.to_dict(orient="records"),
        "time_windows": time_windows,
        "channel_efficiency": channels_df.to_dict(orient="records"),
        "policy_and_seasonal": policy_season,
        "cleaning_manifest_totals": cleaning_summary.get("totals", {}),
    }
