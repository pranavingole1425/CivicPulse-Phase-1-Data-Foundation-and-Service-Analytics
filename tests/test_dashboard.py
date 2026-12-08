"""Smoke tests for the 8-page Streamlit dashboard and Mobile Zone Engineer View."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from src.database.create_tables import build_warehouse
from src.ingestion.load_data import ingest_all_months
from src.reporting.monthly_return import file_all_available_snapshots
from src.transformation.transform import transform_complaints
from src.utils.config import PROJECT_ROOT, Settings, clear_settings_cache
from streamlit.testing.v1 import AppTest


@pytest.mark.unit
def test_dashboard_renders_all_pages_without_exception(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify all 8 dashboard pages and Mobile Zone Engineer View render cleanly."""
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_DASH_1",
                "REG_DT": "10-10-2026 10:00",
                "CLOSE_DT": "10-10-2026 14:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Hidden Citizen",
                "MOBILE": "9999999991",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_DASH_2",
                "REG_DT": "11-10-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "Hidden Citizen 2",
                "MOBILE": "9999999992",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_10.csv", index=False)

    db_path = tmp_path / "warehouse" / "dash.duckdb"
    cfg = Settings(
        app_env="testing",
        duckdb_path=db_path,
        data_raw_dir=raw_dir,
        data_staging_dir=tmp_path / "data" / "staging",
        data_validated_dir=tmp_path / "data" / "validated",
        data_rejected_dir=tmp_path / "data" / "rejected",
        data_processed_dir=tmp_path / "data" / "processed",
        parquet_dir=tmp_path / "data" / "processed",
        targets_file=targets,
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "regulatory" / "snapshots",
        as_of_timestamp="2026-11-01 00:00:00",
    )
    ingest_all_months(settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)
    file_all_available_snapshots(settings=cfg)

    clear_settings_cache()
    monkeypatch.setenv("DUCKDB_PATH", str(db_path))
    monkeypatch.setenv("REPORTS_DIR", str(cfg.reports_dir))
    monkeypatch.setenv("SNAPSHOTS_DIR", str(cfg.snapshots_dir))

    app_file = PROJECT_ROOT / "dashboard" / "app.py"
    at = AppTest.from_file(str(app_file), default_timeout=30)
    at.run()
    assert not at.exception, at.exception

    for page_label in (
        "1. Executive Overview",
        "2. Zone Performance",
        "3. Complaint Analysis",
        "4. SLA Performance",
        "5. Backlog Management",
        "6. Incident Analysis",
        "7. Regulatory Reports",
        "8. Data Quality",
        "Mobile Zone Engineer View",
    ):
        at.sidebar.radio[0].set_value(page_label).run()
        assert not at.exception, f"Exception on {page_label}: {at.exception}"

    clear_settings_cache()
