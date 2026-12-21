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
    get_monthly_zone_snapshot,
    list_filed_months,
)
from src.reporting.weekly_report import export_weekly_report_bundle, generate_weekly_report
from src.utils.config import Settings

from dashboard.components import (
    DashboardFilters,
    get_cached_bundle_bytes,
    render_info_banner,
    render_kpi_cards,
    run_cached_query,
)


def render(db_path: Path, settings: Settings, filters: DashboardFilters) -> None:
    """Render immutable monthly regulatory returns, zone-wise breakdown, and weekly reports."""
    del (
        filters
    )  # Regulatory snapshots are intentionally immutable and unaffected by sidebar filters
    st.subheader("Regulatory Reports & Weekly Status (Complaint Level)")

    render_info_banner(
        "Immutable Snapshot Guarantee (BRD R23): Filed monthly regulatory returns shown below are "
        "read from `monthly_regulatory_snapshots` and are NEVER altered by sidebar filters or "
        "subsequent monthly data loads. Regulator Lock Notice: Final sign-off on duplicates & "
        "exclusions, CONTAMINATED WATER clock, holidays, and blank zones is pending written "
        "confirmation from Sunita Joshi."
    )

    filed_summary = run_cached_query(list_filed_months, db_path=db_path)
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

    tab_reg, tab_weekly, tab_history, tab_findings = st.tabs(
        [
            "Monthly Regulatory Return",
            "Weekly Complaint Status",
            "Historical Filed Returns",
            "Management Findings Report",
        ]
    )

    with tab_reg:
        months = filed_summary["reporting_month"].tolist()
        selected_month = st.selectbox(
            "Select Filed Reporting Month",
            options=months,
            index=len(months) - 1,
            key="cp_reg_month",
        )
        snap_df = run_cached_query(
            get_monthly_snapshot, db_path=db_path, reporting_month=selected_month
        )
        zone_df = run_cached_query(
            get_monthly_zone_snapshot, db_path=db_path, reporting_month=selected_month
        )
        if zone_df.empty:
            zone_df = run_cached_query(
                compute_monthly_zone_breakdown, db_path=db_path, reporting_month=selected_month
            )

        st.markdown(f"##### Official Monthly Return – {selected_month} (Immutable Snapshot)")
        st.dataframe(
            snap_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Registered": st.column_config.NumberColumn("Registered", format="%d"),
                "Within time": st.column_config.NumberColumn("Within time", format="%d"),
                "Late": st.column_config.NumberColumn("Late", format="%d"),
                "Pending": st.column_config.NumberColumn("Pending", format="%d"),
                "% within time": st.column_config.NumberColumn("% within time", format="%d%%"),
            },
        )

        bundle = get_cached_bundle_bytes(
            "monthly_return",
            selected_month,
            db_path=db_path,
            reports_dir=settings.reports_dir,
            exporter=lambda: export_monthly_return_bundle(selected_month, settings=settings),
        )
        dl1, dl2, dl3, dl4 = st.columns(4)
        with dl1:
            st.download_button(
                "Download Return CSV",
                data=bundle["csv"][1],
                file_name=bundle["csv"][0],
                mime="text/csv",
            )
        with dl2:
            st.download_button(
                "Download Return Excel",
                data=bundle["xlsx"][1],
                file_name=bundle["xlsx"][0],
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with dl3:
            st.download_button(
                "Download Return PDF",
                data=bundle["pdf"][1],
                file_name=bundle["pdf"][0],
                mime="application/pdf",
            )
        with dl4:
            st.download_button(
                "Download Zone Breakdown CSV",
                data=bundle["zone_csv"][1],
                file_name=bundle["zone_csv"][0],
                mime="text/csv",
            )

        st.markdown(f"##### Zone-Wise Internal Breakdown – {selected_month}")
        st.dataframe(
            zone_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Registered": st.column_config.NumberColumn("Registered", format="%d"),
                "Within time": st.column_config.NumberColumn("Within time", format="%d"),
                "Late": st.column_config.NumberColumn("Late", format="%d"),
                "Pending": st.column_config.NumberColumn("Pending", format="%d"),
                "% within time": st.column_config.NumberColumn("% within time", format="%d%%"),
            },
        )

    with tab_weekly:
        bounds = run_cached_query(get_available_weekly_dates, db_path=db_path)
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
            key="cp_weekly_end",
        )
        weekly_df = run_cached_query(
            generate_weekly_report, db_path=db_path, week_ending=week_ending
        )
        st.markdown(f"##### Weekly Complaint Status – Week Ending {week_ending.isoformat()}")
        st.dataframe(
            weekly_df,
            width="stretch",
            hide_index=True,
            column_config={
                "Brought fwd": st.column_config.NumberColumn("Brought fwd", format="%d"),
                "Registered": st.column_config.NumberColumn("Registered", format="%d"),
                "Resolved": st.column_config.NumberColumn("Resolved", format="%d"),
                "Pending": st.column_config.NumberColumn("Pending", format="%d"),
                "Beyond time": st.column_config.NumberColumn("Beyond time", format="%d"),
            },
        )

        w_bundle = get_cached_bundle_bytes(
            "weekly_report",
            week_ending.isoformat(),
            db_path=db_path,
            reports_dir=settings.reports_dir,
            exporter=lambda: export_weekly_report_bundle(week_ending, settings=settings),
        )
        w1, w2, w3 = st.columns(3)
        with w1:
            st.download_button(
                "Download Weekly CSV",
                data=w_bundle["csv"][1],
                file_name=w_bundle["csv"][0],
                mime="text/csv",
            )
        with w2:
            st.download_button(
                "Download Weekly Excel",
                data=w_bundle["xlsx"][1],
                file_name=w_bundle["xlsx"][0],
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        with w3:
            st.download_button(
                "Download Weekly PDF",
                data=w_bundle["pdf"][1],
                file_name=w_bundle["pdf"][0],
                mime="application/pdf",
            )

    with tab_history:
        st.markdown("##### All Historical Filed Monthly Snapshots")
        st.dataframe(
            filed_summary,
            width="stretch",
            hide_index=True,
            column_config={
                "reporting_month": "Reporting Month",
                "total_registered": st.column_config.NumberColumn("Registered", format="%d"),
                "total_within_time": st.column_config.NumberColumn("Within Time", format="%d"),
                "total_late": st.column_config.NumberColumn("Late", format="%d"),
                "total_pending": st.column_config.NumberColumn("Pending", format="%d"),
            },
        )

    with tab_findings:
        md_path = settings.reports_dir / "management" / "KJSL_Management_Findings_Report.md"
        pdf_path = settings.reports_dir / "management" / "KJSL_Management_Findings_Report.pdf"
        if md_path.is_file():
            f1, f2 = st.columns(2)
            with f1:
                st.download_button(
                    "Download Findings Report (Markdown)",
                    data=md_path.read_bytes(),
                    file_name=md_path.name,
                    mime="text/markdown",
                )
            with f2:
                if pdf_path.is_file():
                    st.download_button(
                        "Download Findings Report (PDF)",
                        data=pdf_path.read_bytes(),
                        file_name=pdf_path.name,
                        mime="application/pdf",
                    )
            st.markdown(md_path.read_text(encoding="utf-8"))
        else:
            st.info(
                "Management Findings Report has not been generated yet. "
                "Run `python run_pipeline.py --all` to generate it."
            )
