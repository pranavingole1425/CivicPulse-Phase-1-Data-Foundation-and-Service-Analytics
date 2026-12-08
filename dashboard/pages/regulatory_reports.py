"""Page 7: Regulatory Reports & Weekly Status Exports."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import streamlit as st
from src.analytics.quality_metrics import get_available_weekly_dates
from src.reporting.monthly_return import (
    compute_monthly_zone_breakdown,
    export_monthly_return_bundle,
    get_monthly_snapshot,
    list_filed_months,
)
from src.reporting.weekly_report import export_weekly_report_bundle, generate_weekly_report
from src.utils.config import Settings

from dashboard.components import DashboardFilters, render_info_banner, render_kpi_cards


def render(db_path: Path, settings: Settings, filters: DashboardFilters) -> None:
    """Render immutable monthly regulatory returns, zone-wise breakdown, and weekly reports."""
    del (
        filters
    )  # Regulatory snapshots are intentionally immutable and unaffected by sidebar filters
    st.subheader("Regulatory Reports & Weekly Status")

    render_info_banner(
        "Immutable Snapshot Guarantee (BRD R23): Filed monthly regulatory returns shown below are "
        "read from `monthly_regulatory_snapshots` and are NEVER altered by sidebar filters or "
        "subsequent monthly data loads."
    )

    filed_summary = list_filed_months(db_path=db_path)
    if filed_summary.empty:
        st.warning(
            "No filed regulatory snapshots found in DuckDB. Run `python run_pipeline.py --all`."
        )
        return

    render_kpi_cards(
        [
            {"label": "Filed Months", "value": f"{len(filed_summary)}"},
            {
                "label": "Total Filed Registered",
                "value": f"{int(filed_summary['total_registered'].sum()):,}",
            },
            {
                "label": "Total Within Time",
                "value": f"{int(filed_summary['total_within_time'].sum()):,}",
            },
            {
                "label": "Total Late",
                "value": f"{int(filed_summary['total_late'].sum()):,}",
            },
        ]
    )

    tab_reg, tab_weekly, tab_history = st.tabs(
        ["Monthly Regulatory Return", "Weekly Complaint Status", "Historical Filed Returns"]
    )

    with tab_reg:
        months = filed_summary["reporting_month"].tolist()
        selected_month = st.selectbox(
            "Select Filed Reporting Month",
            options=months,
            index=len(months) - 1,
        )
        snap_df = get_monthly_snapshot(selected_month, db_path=db_path)
        zone_df = compute_monthly_zone_breakdown(selected_month, db_path=db_path)

        st.markdown(f"##### Official Monthly Return – {selected_month} (Immutable Snapshot)")
        st.dataframe(snap_df, width="stretch", hide_index=True)

        bundle = export_monthly_return_bundle(selected_month, settings=settings)
        dl1, dl2, dl3, dl4 = st.columns(4)
        with dl1:
            st.download_button(
                "Download Return CSV",
                data=bundle["csv"].read_bytes(),
                file_name=bundle["csv"].name,
                mime="text/csv",
            )
        with dl2:
            st.download_button(
                "Download Return Excel",
                data=bundle["xlsx"].read_bytes(),
                file_name=bundle["xlsx"].name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with dl3:
            st.download_button(
                "Download Return PDF",
                data=bundle["pdf"].read_bytes(),
                file_name=bundle["pdf"].name,
                mime="application/pdf",
            )
        with dl4:
            st.download_button(
                "Download Zone Breakdown CSV",
                data=bundle["zone_csv"].read_bytes(),
                file_name=bundle["zone_csv"].name,
                mime="text/csv",
            )

        st.markdown(f"##### Zone-Wise Internal Breakdown – {selected_month}")
        st.dataframe(zone_df, width="stretch", hide_index=True)

    with tab_weekly:
        bounds = get_available_weekly_dates(db_path=db_path)
        min_d = bounds["min_date"]
        max_d = bounds["max_date"]
        if hasattr(min_d, "date"):
            min_d = min_d.date()
        if hasattr(max_d, "date"):
            max_d = max_d.date()
        default_end = max_d if isinstance(max_d, date) else date(2026, 10, 31)
        min_allowed = min_d if isinstance(min_d, date) else date(2025, 11, 1)

        week_ending = st.date_input(
            "Week Ending Date (7-day window)",
            value=default_end,
            min_value=min_allowed,
            max_value=default_end,
        )
        weekly_df = generate_weekly_report(week_ending, db_path=db_path)
        st.markdown(f"##### Weekly Complaint Status – Week Ending {week_ending.isoformat()}")
        st.dataframe(weekly_df, width="stretch", hide_index=True)

        w_bundle = export_weekly_report_bundle(week_ending, settings=settings)
        w1, w2, w3 = st.columns(3)
        with w1:
            st.download_button(
                "Download Weekly CSV",
                data=w_bundle["csv"].read_bytes(),
                file_name=w_bundle["csv"].name,
                mime="text/csv",
            )
        with w2:
            st.download_button(
                "Download Weekly Excel",
                data=w_bundle["xlsx"].read_bytes(),
                file_name=w_bundle["xlsx"].name,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with w3:
            st.download_button(
                "Download Weekly PDF",
                data=w_bundle["pdf"].read_bytes(),
                file_name=w_bundle["pdf"].name,
                mime="application/pdf",
            )

    with tab_history:
        st.markdown("##### All Historical Filed Monthly Snapshots")
        st.dataframe(filed_summary, width="stretch", hide_index=True)
