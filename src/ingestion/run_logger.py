"""Ingestion run logging and reconciliation tracking for CivicPulse.

Records every monthly CSV ingestion execution in both isolated file logs
(`logs/ingestion/`) and the DuckDB `ingestion_log` table, enforcing the
mandatory reconciliation invariant: `rows_read == rows_loaded + rows_rejected`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import duckdb
import pandas as pd

from src.database.connection import duckdb_connection
from src.utils.config import Settings, get_settings
from src.utils.logger import get_ingestion_logger

INGESTION_LOG_DDL = """
CREATE TABLE IF NOT EXISTS ingestion_log (
    run_id VARCHAR PRIMARY KEY,
    reporting_month VARCHAR NOT NULL,
    file_name VARCHAR NOT NULL,
    file_checksum VARCHAR NOT NULL,
    started_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP NOT NULL,
    duration_seconds DOUBLE NOT NULL,
    rows_read INTEGER NOT NULL,
    rows_loaded INTEGER NOT NULL,
    rows_rejected INTEGER NOT NULL,
    status VARCHAR NOT NULL,
    notes VARCHAR
)
"""

DATA_QUALITY_LOG_DDL = """
CREATE TABLE IF NOT EXISTS data_quality_log (
    run_id VARCHAR NOT NULL,
    reporting_month VARCHAR NOT NULL,
    reason_code VARCHAR NOT NULL,
    row_count INTEGER NOT NULL,
    sample_comp_nos VARCHAR,
    logged_at TIMESTAMP NOT NULL,
    PRIMARY KEY (run_id, reason_code)
)
"""


@dataclass(frozen=True)
class IngestionRunRecord:
    """Immutable audit record for a single monthly ingestion run."""

    run_id: str
    reporting_month: str
    file_name: str
    file_checksum: str
    started_at: datetime
    completed_at: datetime
    duration_seconds: float
    rows_read: int
    rows_loaded: int
    rows_rejected: int
    status: str
    notes: str = ""

    def validate_reconciliation(self) -> None:
        """Enforce `rows_read == rows_loaded + rows_rejected` for processed runs."""
        if self.status in {"SUCCESS", "REPROCESSED"}:
            if self.rows_read != self.rows_loaded + self.rows_rejected:
                raise ValueError(
                    f"Reconciliation failed for {self.file_name}: "
                    f"rows_read ({self.rows_read}) != rows_loaded ({self.rows_loaded}) "
                    f"+ rows_rejected ({self.rows_rejected})."
                )

    def to_dict(self) -> dict[str, Any]:
        """Convert record to a plain dictionary."""
        return asdict(self)


def ensure_ingestion_tables(conn: duckdb.DuckDBPyConnection) -> None:
    """Ensure ingestion and data quality audit tables exist in DuckDB."""
    conn.execute(INGESTION_LOG_DDL)
    conn.execute(DATA_QUALITY_LOG_DDL)


def has_successful_load(
    reporting_month: str,
    file_checksum: str,
    db_path: Path | None = None,
) -> bool:
    """Return True if `reporting_month` with `file_checksum` already succeeded."""
    target = db_path or get_settings().duckdb_path
    if not target.is_file():
        return False

    with duckdb_connection(db_path=target, read_only=False) as conn:
        ensure_ingestion_tables(conn)
        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM ingestion_log
            WHERE reporting_month = ?
              AND file_checksum = ?
              AND status IN ('SUCCESS', 'REPROCESSED')
            """,
            [reporting_month, file_checksum],
        ).fetchone()
        return bool(row and row[0] > 0)


def record_ingestion_run(
    record: IngestionRunRecord,
    quality_summary: pd.DataFrame | None = None,
    settings: Settings | None = None,
) -> None:
    """Persist an ingestion run record and optional data quality breakdown."""
    cfg = settings or get_settings()
    record.validate_reconciliation()

    run_logger = get_ingestion_logger(run_id=record.run_id, log_dir=cfg.ingestion_log_dir)
    run_logger.info(
        "file=%s | month=%s | status=%s | read=%d | loaded=%d | rejected=%d | duration=%.3fs | %s",
        record.file_name,
        record.reporting_month,
        record.status,
        record.rows_read,
        record.rows_loaded,
        record.rows_rejected,
        record.duration_seconds,
        record.notes,
    )

    with duckdb_connection(db_path=cfg.duckdb_path, read_only=False) as conn:
        ensure_ingestion_tables(conn)
        conn.execute(
            """
            INSERT INTO ingestion_log (
                run_id, reporting_month, file_name, file_checksum,
                started_at, completed_at, duration_seconds,
                rows_read, rows_loaded, rows_rejected, status, notes
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                record.run_id,
                record.reporting_month,
                record.file_name,
                record.file_checksum,
                record.started_at,
                record.completed_at,
                record.duration_seconds,
                record.rows_read,
                record.rows_loaded,
                record.rows_rejected,
                record.status,
                record.notes,
            ],
        )

        if quality_summary is not None and not quality_summary.empty:
            now_ts = datetime.now()
            for row in quality_summary.itertuples(index=False):
                conn.execute(
                    """
                    INSERT INTO data_quality_log (
                        run_id, reporting_month, reason_code, row_count, sample_comp_nos, logged_at
                    ) VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    [
                        record.run_id,
                        record.reporting_month,
                        str(row.reason_code),
                        int(row.row_count),
                        str(row.sample_comp_nos),
                        now_ts,
                    ],
                )


def fetch_ingestion_history(db_path: Path | None = None) -> pd.DataFrame:
    """Return all ingestion run records ordered most-recent first."""
    target = db_path or get_settings().duckdb_path
    if not target.is_file():
        return pd.DataFrame()
    with duckdb_connection(db_path=target, read_only=False) as conn:
        ensure_ingestion_tables(conn)
        return conn.execute(
            """
            SELECT
                run_id,
                reporting_month,
                file_name,
                file_checksum,
                started_at,
                completed_at,
                ROUND(duration_seconds, 3) AS duration_seconds,
                rows_read,
                rows_loaded,
                rows_rejected,
                status,
                notes
            FROM ingestion_log
            ORDER BY started_at DESC, reporting_month ASC
            """
        ).df()
