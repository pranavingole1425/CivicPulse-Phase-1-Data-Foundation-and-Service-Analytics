"""DuckDB warehouse builder executing documented SQL scripts over Parquet."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.database.connection import duckdb_connection
from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _render_sql(sql_path: Path, replacements: dict[str, str]) -> str:
    """Read a documented SQL script and inject normalized Parquet/CSV paths."""
    if not sql_path.is_file():
        raise FileNotFoundError(f"SQL script not found: '{sql_path}'.")
    sql_text = sql_path.read_text(encoding="utf-8")
    for placeholder, value in replacements.items():
        sql_text = sql_text.replace(placeholder, value)
    return sql_text


def _ensure_tanker_parquet(path: Path) -> None:
    """Create an empty typed `fact_tanker_requests.parquet` if missing."""
    if path.is_file():
        return
    empty_df = pd.DataFrame(
        columns=[
            "comp_no",
            "reporting_month",
            "zone_name",
            "zone_group",
            "raw_zone",
            "locality",
            "raw_status",
            "raw_source",
        ]
    )
    empty_df.to_parquet(path, index=False)


def build_warehouse(settings: Settings | None = None) -> dict[str, int]:
    """Execute documented SQL DDL/ELT scripts to build all DuckDB warehouse tables and views."""
    cfg = settings or get_settings()
    cfg.ensure_directories()

    fact_complaints_pq = cfg.data_processed_dir / "fact_complaints.parquet"
    fact_incidents_pq = cfg.data_processed_dir / "fact_incidents.parquet"
    fact_tanker_pq = cfg.data_processed_dir / "fact_tanker_requests.parquet"
    if not fact_complaints_pq.is_file() or not fact_incidents_pq.is_file():
        raise FileNotFoundError(
            "Processed fact Parquet files are missing. Run transformation before building warehouse."
        )
    if not cfg.targets_file.is_file():
        raise FileNotFoundError(f"Targets file not found: '{cfg.targets_file}'.")

    _ensure_tanker_parquet(fact_tanker_pq)

    sql_dir = cfg.project_root / "sql"
    replacements = {
        "{fact_complaints_parquet}": fact_complaints_pq.as_posix(),
        "{fact_incidents_parquet}": fact_incidents_pq.as_posix(),
        "{fact_tanker_requests_parquet}": fact_tanker_pq.as_posix(),
        "{targets_csv}": cfg.targets_file.as_posix(),
    }

    scripts = (
        sql_dir / "schema.sql",
        sql_dir / "facts" / "fact_complaints.sql",
        sql_dir / "facts" / "fact_incidents.sql",
        sql_dir / "facts" / "fact_tanker_requests.sql",
        sql_dir / "dimensions" / "dim_category.sql",
        sql_dir / "dimensions" / "dim_zone.sql",
        sql_dir / "dimensions" / "dim_calendar.sql",
        sql_dir / "daily" / "daily_service_metrics.sql",
        sql_dir / "views.sql",
    )

    with duckdb_connection(db_path=cfg.duckdb_path, read_only=False) as conn:
        for script_path in scripts:
            sql_body = _render_sql(script_path, replacements)
            conn.execute(sql_body)
            logger.info("Executed warehouse SQL script: %s", script_path.name)

        counts = {
            "fact_complaints": int(
                conn.execute("SELECT COUNT(*) FROM fact_complaints").fetchone()[0]
            ),
            "fact_incidents": int(
                conn.execute("SELECT COUNT(*) FROM fact_incidents").fetchone()[0]
            ),
            "fact_tanker_requests": int(
                conn.execute("SELECT COUNT(*) FROM fact_tanker_requests").fetchone()[0]
            ),
            "dim_category": int(conn.execute("SELECT COUNT(*) FROM dim_category").fetchone()[0]),
            "dim_zone": int(conn.execute("SELECT COUNT(*) FROM dim_zone").fetchone()[0]),
            "dim_calendar": int(conn.execute("SELECT COUNT(*) FROM dim_calendar").fetchone()[0]),
            "daily_service_metrics": int(
                conn.execute("SELECT COUNT(*) FROM daily_service_metrics").fetchone()[0]
            ),
        }

    logger.info("DuckDB warehouse build complete: %s", counts)
    return counts
