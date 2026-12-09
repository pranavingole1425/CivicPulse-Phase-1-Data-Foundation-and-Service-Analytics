"""Central SQL-backed data quality and ingestion audit metrics for CivicPulse."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from src.database.connection import duckdb_connection
from src.utils.config import get_settings


def _month_filter_sql(reporting_months: list[str] | None) -> tuple[str, list[Any]]:
    """Build parameterized reporting_month filter clause."""
    if not reporting_months:
        return "1 = 1", []
    placeholders = ", ".join(["?"] * len(reporting_months))
    return f"reporting_month IN ({placeholders})", list(reporting_months)


def get_data_quality_kpis(
    db_path: Path | None = None,
    reporting_months: list[str] | None = None,
) -> dict[str, Any]:
    """Return latest-run ingestion, rejection, duplicate, and anomaly metrics.

    Deduplicates `ingestion_log` to the latest `SUCCESS` or `REPROCESSED` run per
    `reporting_month` so `--force-reprocess` runs never double-count rows.
    """
    month_sql, month_params = _month_filter_sql(reporting_months)
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        ing_row = conn.execute(
            f"""
            WITH latest_runs AS (
                SELECT
                    run_id,
                    reporting_month,
                    rows_read,
                    rows_loaded,
                    rows_rejected,
                    ROW_NUMBER() OVER (
                        PARTITION BY reporting_month
                        ORDER BY started_at DESC, completed_at DESC
                    ) AS rn
                FROM ingestion_log
                WHERE status IN ('SUCCESS', 'REPROCESSED')
                  AND {month_sql}
            )
            SELECT
                COALESCE(SUM(rows_read), 0)::INTEGER AS total_rows_read,
                COALESCE(SUM(rows_loaded), 0)::INTEGER AS total_rows_loaded,
                COALESCE(SUM(rows_rejected), 0)::INTEGER AS total_rows_rejected,
                COUNT(DISTINCT reporting_month)::INTEGER AS months_loaded
            FROM latest_runs
            WHERE rn = 1
            """,
            month_params,
        ).fetchone()

        dup_row = conn.execute(
            f"""
            WITH latest_runs AS (
                SELECT
                    run_id,
                    ROW_NUMBER() OVER (
                        PARTITION BY reporting_month
                        ORDER BY started_at DESC, completed_at DESC
                    ) AS rn
                FROM ingestion_log
                WHERE status IN ('SUCCESS', 'REPROCESSED')
                  AND {month_sql}
            )
            SELECT COALESCE(SUM(dq.row_count), 0)::INTEGER
            FROM data_quality_log AS dq
            INNER JOIN latest_runs AS lr ON lr.run_id = dq.run_id
            WHERE lr.rn = 1
              AND dq.reason_code = 'DUPLICATE_RECORD'
            """,
            month_params,
        ).fetchone()

        fact_row = conn.execute(
            f"""
            SELECT
                COUNT(*) FILTER (WHERE zone_name = 'UNALLOCATED')::INTEGER AS unallocated_zones,
                COUNT(*) FILTER (WHERE is_tz_adjusted)::INTEGER AS tz_adjusted_rows,
                COUNT(*) FILTER (WHERE has_resolved_before_reg_anomaly)::INTEGER
                    AS resolved_before_reg_rows,
                COUNT(*) FILTER (WHERE channel_count > 1)::INTEGER AS multi_channel_retained
            FROM fact_complaints
            WHERE {month_sql}
            """,
            month_params,
        ).fetchone()

    rows_read = int(ing_row[0] or 0)
    rows_loaded = int(ing_row[1] or 0)
    rows_rejected = int(ing_row[2] or 0)
    acceptance_pct = round((rows_loaded / rows_read) * 100.0, 1) if rows_read > 0 else 0.0

    return {
        "total_rows_read": rows_read,
        "total_rows_loaded": rows_loaded,
        "total_rows_rejected": rows_rejected,
        "acceptance_rate_pct": acceptance_pct,
        "months_loaded": int(ing_row[3] or 0),
        "duplicate_rows_rejected": int(dup_row[0] or 0),
        "unallocated_zone_complaints": int(fact_row[0] or 0),
        "tz_adjusted_complaints": int(fact_row[1] or 0),
        "resolved_before_reg_anomalies": int(fact_row[2] or 0),
        "multi_channel_retained": int(fact_row[3] or 0),
    }


def get_rejection_breakdown(
    db_path: Path | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return latest-run rejected row counts aggregated by reason code."""
    month_sql, month_params = _month_filter_sql(reporting_months)
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            WITH latest_runs AS (
                SELECT
                    run_id,
                    ROW_NUMBER() OVER (
                        PARTITION BY reporting_month
                        ORDER BY started_at DESC, completed_at DESC
                    ) AS rn
                FROM ingestion_log
                WHERE status IN ('SUCCESS', 'REPROCESSED')
                  AND {month_sql}
            )
            SELECT
                dq.reason_code,
                SUM(dq.row_count)::INTEGER AS rejected_rows,
                COUNT(DISTINCT dq.reporting_month)::INTEGER AS months_affected,
                ROUND(
                    100.0 * SUM(dq.row_count) / NULLIF(SUM(SUM(dq.row_count)) OVER (), 0),
                    1
                ) AS share_of_rejections_pct
            FROM data_quality_log AS dq
            INNER JOIN latest_runs AS lr ON lr.run_id = dq.run_id
            WHERE lr.rn = 1
            GROUP BY dq.reason_code
            ORDER BY rejected_rows DESC, dq.reason_code
            """,
            month_params,
        ).df()


def get_monthly_loading_history(
    db_path: Path | None = None,
    reporting_months: list[str] | None = None,
) -> pd.DataFrame:
    """Return monthly ingestion run log ordered newest-first (read-only)."""
    month_sql, month_params = _month_filter_sql(reporting_months)
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            f"""
            SELECT
                reporting_month,
                file_name,
                status,
                rows_read,
                rows_loaded,
                rows_rejected,
                ROUND(duration_seconds, 3) AS duration_seconds,
                started_at,
                notes
            FROM ingestion_log
            WHERE {month_sql}
            ORDER BY started_at DESC, reporting_month ASC
            """,
            month_params,
        ).df()


def get_available_weekly_dates(db_path: Path | None = None) -> dict[str, Any]:
    """Return min/max `reg_date` bounds for weekly report date selection."""
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        row = conn.execute("SELECT MIN(reg_date), MAX(reg_date) FROM fact_complaints").fetchone()
    return {
        "min_date": row[0] if row else None,
        "max_date": row[1] if row else None,
    }
