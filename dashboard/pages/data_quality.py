"""Page 8: Data Quality & Ingestion Audit."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import streamlit as st
from src.analytics.complaint_metrics import get_filter_options
from src.analytics.quality_metrics import (
    get_data_quality_kpis,
    get_monthly_loading_history,
    get_rejection_breakdown,
)

from dashboard.components import (
    DashboardFilters,
    apply_blue_theme,
    get_theme_palette,
    render_info_banner,
    render_kpi_cards,
    run_cached_query,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render ingestion reconciliation, rejection reason codes, anomalies, and run history."""
    st.subheader("Data Quality & Ingestion Audit")
    pal = get_theme_palette()

    available_months = run_cached_query(get_filter_options, db_path=db_path)["reporting_months"]
    default_months = [m for m in (filters.reporting_months or []) if m in available_months]
    selected_months = st.multiselect(
        "Filter Audit by Reporting Month(s)",
        options=available_months,
        default=default_months,
        placeholder="All loaded months",
        key="cp_dq_months",
    )
    active_months = selected_months or None

    dq = run_cached_query(get_data_quality_kpis, db_path=db_path, reporting_months=active_months)
    rej_df = run_cached_query(
        get_rejection_breakdown, db_path=db_path, reporting_months=active_months
    )
    hist_df = run_cached_query(
        get_monthly_loading_history, db_path=db_path, reporting_months=active_months
    )

    reconciled = dq["total_rows_read"] == (dq["total_rows_loaded"] + dq["total_rows_rejected"])
    render_info_banner(
        f"Mandatory Reconciliation Check (`rows_read == rows_loaded + rows_rejected`): "
        f"{dq['total_rows_read']:,} == {dq['total_rows_loaded']:,} + {dq['total_rows_rejected']:,} "
        f"({'PASS' if reconciled else 'MISMATCH'})."
    )

    render_kpi_cards(
        [
            {
                "label": "Total Rows Processed",
                "value": f"{dq['total_rows_read']:,}",
                "sub": f"{dq['months_loaded']} monthly files",
            },
            {
                "label": "Rows Accepted",
                "value": f"{dq['total_rows_loaded']:,}",
                "sub": f"{dq['acceptance_rate_pct']:.1f}% acceptance",
            },
            {
                "label": "Rows Rejected",
                "value": f"{dq['total_rows_rejected']:,}",
                "tone": "warn" if dq["total_rows_rejected"] > 0 else "",
            },
            {
                "label": "Duplicate Records",
                "value": f"{dq['duplicate_rows_rejected']:,}",
                "sub": f"{dq['multi_channel_retained']:,} multi-channel kept once",
            },
            {
                "label": "Missing / Unallocated Zone",
                "value": f"{dq['unallocated_zone_complaints']:,}",
                "sub": "Retained under UNALLOCATED",
            },
            {
                "label": "Sept TZ Adjusted",
                "value": f"{dq['tz_adjusted_complaints']:,}",
                "sub": "UTC->IST +05:30 (DEC-06)",
            },
        ]
    )

    col1, col2 = st.columns(2)
    with col1:
        if not rej_df.empty:
            fig_rej = px.bar(
                rej_df,
                x="rejected_rows",
                y="reason_code",
                orientation="h",
                text="rejected_rows",
                color="reason_code",
                color_discrete_sequence=pal["palette"],
                labels={"rejected_rows": "Rejected Rows", "reason_code": "Reason Code"},
            )
            fig_rej.update_traces(texttemplate="%{text:,}", textposition="outside")
            fig_rej.update_layout(yaxis=dict(categoryorder="total ascending"))
            apply_blue_theme(
                fig_rej, "Validation Failures & Exclusions by Reason Code", show_legend=False
            )
            st.plotly_chart(fig_rej, width="stretch", theme=None)

    with col2:
        st.markdown("##### Rejection Summary by Reason Code")
        if rej_df.empty:
            st.info("No rejected records logged.")
        else:
            st.dataframe(
                rej_df,
                width="stretch",
                hide_index=True,
                column_config={
                    "reason_code": "Reason Code",
                    "rejected_rows": st.column_config.NumberColumn("Rejected Rows", format="%d"),
                    "months_affected": st.column_config.NumberColumn("Months", format="%d"),
                    "share_of_rejections_pct": st.column_config.NumberColumn(
                        "Share %", format="%.1f%%"
                    ),
                },
            )

        st.markdown("##### Observed Dataset Anomalies & Pending Sign-Offs")
        st.write(
            f"- **RESOLVED_DT < REG_DT anomalies:** {dq['resolved_before_reg_anomalies']:,} "
            "rows under confirmed `CLOSE_DT - 3d` / `RESOLVED_DT` rule.\n"
            "- **September 2026 UTC-offset shift (Confirmed):** "
            f"{dq['tz_adjusted_complaints']:,} rows normalized (`+05:30` IST).\n"
            f"- **Blank ZONE retained as UNALLOCATED:** {dq['unallocated_zone_complaints']:,} "
            "rows (BRD Rule 5; **Pending Sunita Joshi**).\n"
            "- **Remaining Pending Items (Sunita Joshi):** Holiday list, "
            "`CONTAMINATED WATER` clock, and written duplicates/exclusions sign-off."
        )

    st.markdown("#### Monthly Loading & Ingestion Run History")
    if hist_df.empty:
        st.info("No ingestion runs recorded yet.")
    else:
        st.dataframe(
            hist_df,
            width="stretch",
            hide_index=True,
            column_config={
                "reporting_month": "Month",
                "file_name": "Source File",
                "status": "Status",
                "rows_read": st.column_config.NumberColumn("Read", format="%d"),
                "rows_loaded": st.column_config.NumberColumn("Loaded", format="%d"),
                "rows_rejected": st.column_config.NumberColumn("Rejected", format="%d"),
                "duration_seconds": st.column_config.NumberColumn("Duration (s)", format="%.3f"),
                "started_at": "Started At",
                "notes": "Audit Notes",
            },
        )
