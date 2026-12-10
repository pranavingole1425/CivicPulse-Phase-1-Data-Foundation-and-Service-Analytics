"""Tests for the 8-page Streamlit dashboard, interactive filters, and Mobile View."""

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


def _build_dashboard_test_warehouse(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> Path:
    """Create a multi-zone, multi-month DuckDB warehouse for dashboard AppTest suites."""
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
                "RESOLVED_DT": "10-10-2026 14:00",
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
            {
                "COMP_NO": "KJ_DASH_3",
                "REG_DT": "12-10-2026 11:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 7A",
                "STATUS": "IN PROGRESS",
                "SOURCE": "WEB",
                "CONSUMER": "Hidden Citizen 3",
                "MOBILE": "9999999993",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_DASH_4",
                "REG_DT": "12-10-2026 12:00",
                "CLOSE_DT": "12-10-2026 16:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 7B",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Hidden Citizen 4",
                "MOBILE": "9999999994",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "12-10-2026 16:00",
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
    return db_path


@pytest.mark.unit
def test_dashboard_renders_all_pages_without_exception(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify all 8 dashboard pages and Mobile Zone Engineer View render cleanly."""
    _build_dashboard_test_warehouse(monkeypatch, tmp_path)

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


@pytest.mark.unit
def test_dashboard_interactive_filters_zone7_rollup_and_mobile_scope(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify sidebar Zone 7A/7B rollup, category/zone filters, and mobile view work end-to-end."""
    _build_dashboard_test_warehouse(monkeypatch, tmp_path)

    app_file = PROJECT_ROOT / "dashboard" / "app.py"
    at = AppTest.from_file(str(app_file), default_timeout=30)
    at.run()
    assert not at.exception, at.exception

    # Toggle Zone 7A & 7B rollup ON and verify ZONE 7 appears in zone multiselect options
    at.sidebar.checkbox(key="cp_zone_rollup").check().run()
    assert not at.exception, at.exception
    zone_options = at.sidebar.multiselect(key="cp_zones").options
    assert "ZONE 7" in zone_options
    assert "ZONE 7A" not in zone_options
    assert "ZONE 7B" not in zone_options

    # Filter to ZONE 7 + LEAKAGE across Executive Overview and Backlog Management
    at.sidebar.multiselect(key="cp_zones").select("ZONE 7").run()
    at.sidebar.multiselect(key="cp_categories").select("LEAKAGE").run()
    assert not at.exception, at.exception

    at.sidebar.radio[0].set_value("5. Backlog Management").run()
    assert not at.exception, at.exception
    assert len(at.dataframe) >= 1
    assert set(at.dataframe[0].value["zone_name"].unique()) == {"ZONE 7"}

    # Reset filters button restores defaults cleanly
    at.sidebar.button(key="cp_reset_filters").click().run()
    assert not at.exception, at.exception
    assert at.sidebar.checkbox(key="cp_zone_rollup").value is False
    assert at.sidebar.multiselect(key="cp_zones").value == []

    # Mobile Zone Engineer View scopes overdue complaints strictly to the chosen zone
    at.sidebar.radio[0].set_value("Mobile Zone Engineer View").run()
    assert not at.exception, at.exception
    at.selectbox(key="cp_mobile_zone").select("ZONE 4").run()
    assert not at.exception, at.exception
    assert len(at.dataframe) >= 1
    assert set(at.dataframe[0].value["comp_no"].tolist()) == {"KJ_DASH_2"}

    clear_settings_cache()


@pytest.mark.unit
def test_dashboard_theme_switching_adapts_text_and_plotly_colors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """Verify Light/Dark theme switching updates Streamlit UI and Plotly text contrast."""
    import plotly.graph_objects as go
    import streamlit as st
    from dashboard.components.styles import apply_blue_theme, get_theme_palette

    _build_dashboard_test_warehouse(monkeypatch, tmp_path)

    app_file = PROJECT_ROOT / "dashboard" / "app.py"
    at = AppTest.from_file(str(app_file), default_timeout=30)
    at.run()
    assert not at.exception, at.exception

    # Switch via sidebar appearance control between Dark and Light
    at.sidebar.selectbox(key="cp_theme_mode").select("Dark").run()
    assert not at.exception, at.exception
    at.sidebar.selectbox(key="cp_theme_mode").select("Light").run()
    assert not at.exception, at.exception

    # Verify Plotly theme helper produces high-contrast text colors for both modes
    st.session_state["cp_theme_mode"] = "Dark"
    dark_pal = get_theme_palette()
    assert dark_pal["is_dark"] is True
    fig_dark = apply_blue_theme(go.Figure(go.Bar(x=["Z1"], y=[10])), "Dark Title")
    assert fig_dark.layout.font.color == "#F1F5F9"
    assert fig_dark.layout.title.font.color == "#E0F2FE"
    assert fig_dark.data[0].outsidetextfont.color == "#F1F5F9"

    st.session_state["cp_theme_mode"] = "Light"
    light_pal = get_theme_palette()
    assert light_pal["is_dark"] is False
    fig_light = apply_blue_theme(go.Figure(go.Bar(x=["Z1"], y=[10])), "Light Title")
    assert fig_light.layout.font.color == "#0F172A"
    assert fig_light.layout.title.font.color == "#0B4F8A"
    assert fig_light.data[0].outsidetextfont.color == "#0F172A"

    clear_settings_cache()
