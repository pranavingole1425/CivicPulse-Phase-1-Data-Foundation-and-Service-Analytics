"""Root Streamlit entrypoint for CivicPulse – Water & Sewer Service Analytics.

Run locally from the repository root:
    streamlit run app.py

Also serves as the default entrypoint for hosted deployments such as Streamlit
Community Cloud. When the gitignored DuckDB warehouse file does not yet exist
on a fresh host, this entrypoint builds it automatically from the tracked,
PII-free processed Parquet files under `data/processed/`.
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dashboard.app import main  # noqa: E402
from src.database.create_tables import build_warehouse  # noqa: E402
from src.reporting.monthly_return import file_all_available_snapshots  # noqa: E402
from src.utils.config import get_settings  # noqa: E402


def _bootstrap_warehouse_if_missing() -> None:
    """Build DuckDB tables and immutable monthly snapshots on a fresh deployment."""
    settings = get_settings()
    if settings.duckdb_path.is_file():
        return
    fact_complaints_pq = settings.data_processed_dir / "fact_complaints.parquet"
    fact_incidents_pq = settings.data_processed_dir / "fact_incidents.parquet"
    if not (
        fact_complaints_pq.is_file()
        and fact_incidents_pq.is_file()
        and settings.targets_file.is_file()
    ):
        return
    build_warehouse(settings=settings)
    file_all_available_snapshots(settings=settings)


if __name__ == "__main__":
    _bootstrap_warehouse_if_missing()
    main()
