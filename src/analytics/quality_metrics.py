"""Central SQL-backed data quality and ingestion audit metrics for CivicPulse."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from src.database.connection import duckdb_connection
from src.utils.config import get_settings


def get_data_quality_kpis(db_path: Path | None = None) -> dict[str, Any]:
    """Return pipeline-wide ingestion, rejection, duplicate, and anomaly metrics."""
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        ing_row = conn.execute(
            """
            SELECT
                COALESCE(SUM(rows_read), 0)::INTEGER AS total_rows_read,
                COALESCE(SUM(rows_loaded), 0)::INTEGER AS total_rows_loaded,
                COALESCE(SUM(rows_rejected), 0)::INTEGER AS total_rows_rejected,
                COUNT(DISTINCT reporting_month)::INTEGER AS months_loaded
            FROM ingestion_log
            WHERE status IN ('SUCCESS', 'REPROCESSED')
            """
        ).fetchone()

        dup_row = conn.execute(
            """
            SELECT COALESCE(SUM(row_count), 0)::INTEGER
            FROM data_quality_log
            WHERE reason_code = 'DUPLICATE_RECORD'
            """
        ).fetchone()

        fact_row = conn.execute(
            """
            SELECT
                COUNT(*) FILTER (WHERE zone_name = 'UNALLOCATED')::INTEGER AS unallocated_zones,
                COUNT(*) FILTER (WHERE is_tz_adjusted)::INTEGER AS tz_adjusted_rows,
                COUNT(*) FILTER (WHERE has_resolved_before_reg_anomaly)::INTEGER
                    AS resolved_before_reg_rows,
                COUNT(*) FILTER (WHERE channel_count > 1)::INTEGER AS multi_channel_retained
            FROM fact_complaints
            """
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


def get_rejection_breakdown(db_path: Path | None = None) -> pd.DataFrame:
    """Return rejected row counts aggregated by reason code from `data_quality_log`."""
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            """
            SELECT
                reason_code,
                SUM(row_count)::INTEGER AS rejected_rows,
                COUNT(DISTINCT reporting_month)::INTEGER AS months_affected,
                ROUND(
                    100.0 * SUM(row_count) / NULLIF(SUM(SUM(row_count)) OVER (), 0),
                    1
                ) AS share_of_rejections_pct
            FROM data_quality_log
            GROUP BY reason_code
            ORDER BY rejected_rows DESC, reason_code
            """
        ).df()


def get_monthly_loading_history(db_path: Path | None = None) -> pd.DataFrame:
    """Return monthly ingestion run log ordered newest-first (read-only)."""
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            """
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
            ORDER BY started_at DESC, reporting_month ASC
            """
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
