"""Page 3: Complaint Analysis."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.complaint_metrics import (
    get_category_distribution,
    get_complaint_kpis,
    get_hourly_registration_pattern,
    get_monthly_complaint_trend,
    get_source_distribution,
    get_status_distribution,
    get_top_localities,
)
from src.analytics.sla_metrics import get_sla_by_zone

from dashboard.components import (
    BLUE_PALETTE,
    PRIMARY_BLUE,
    PRIMARY_NAVY,
    DashboardFilters,
    apply_blue_theme,
    render_active_filter_bar,
    render_kpi_cards,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render category, monthly, source/channel, zone, locality, and hourly distributions."""
    st.subheader("Complaint Analysis")
    render_active_filter_bar(filters)
    q = filters.as_query_kwargs()

    kpis = get_complaint_kpis(db_path=db_path, **q)
    render_kpi_cards(
        [
            {"label": "Total Complaints", "value": f"{kpis['total_complaints']:,}"},
            {"label": "Resolved", "value": f"{kpis['resolved_complaints']:,}"},
            {"label": "Pending / Open", "value": f"{kpis['open_complaints']:,}"},
            {"label": "In Progress", "value": f"{kpis['in_progress_complaints']:,}"},
            {
                "label": "Multi-Channel Deduped",
                "value": f"{kpis['multi_channel_complaints']:,}",
                "sub": "Retained once with all sources",
            },
        ]
    )

    if kpis["total_complaints"] == 0:
        st.info("No complaints match the current filter selection.")
        return

    cat_df = get_category_distribution(db_path=db_path, **q)
    monthly_df = get_monthly_complaint_trend(db_path=db_path, **q)
    source_df = get_source_distribution(db_path=db_path, **q)
    status_df = get_status_distribution(db_path=db_path, **q)
    zone_df = get_sla_by_zone(db_path=db_path, **q)
    hourly_df = get_hourly_registration_pattern(db_path=db_path, **q)
    localities_df = get_top_localities(limit=15, db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        fig_cat = go.Figure()
        fig_cat.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df["resolved_complaints"],
                name="Resolved",
                marker_color=PRIMARY_BLUE,
            )
        )
        fig_cat.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df["pending_complaints"],
                name="Pending",
                marker_color="#D97706",
            )
        )
        fig_cat.update_layout(barmode="stack")
        apply_blue_theme(fig_cat, "Complaint Type Distribution (Resolved vs Pending)")
        fig_cat.update_xaxes(title_text="Category")
        fig_cat.update_yaxes(title_text="Complaints")
        st.plotly_chart(fig_cat, width="stretch")

    with col2:
        fig_month = go.Figure()
        fig_month.add_trace(
            go.Bar(
                x=monthly_df["reporting_month"],
                y=monthly_df["registered"],
                name="Registered",
                marker_color=PRIMARY_NAVY,
            )
        )
        fig_month.add_trace(
            go.Scatter(
                x=monthly_df["reporting_month"],
                y=monthly_df["overdue"],
                name="Currently Overdue",
                mode="lines+markers",
                line=dict(color="#B91C1C", width=2),
            )
        )
        apply_blue_theme(fig_month, "Monthly Complaint Trend")
        fig_month.update_xaxes(title_text="Reporting Month")
        fig_month.update_yaxes(title_text="Complaints")
        st.plotly_chart(fig_month, width="stretch")

    col3, col4 = st.columns(2)
    with col3:
        fig_src = px.bar(
            source_df,
            x="total_complaints",
            y="source",
            orientation="h",
            text="share_pct",
            color="source",
            color_discrete_sequence=BLUE_PALETTE,
            labels={"total_complaints": "Complaints", "source": "Intake Channel"},
        )
        fig_src.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        fig_src.update_layout(yaxis=dict(categoryorder="total ascending"))
        apply_blue_theme(fig_src, "Intake Source / Channel Distribution", show_legend=False)
        st.plotly_chart(fig_src, width="stretch")

    with col4:
        fig_stat = px.pie(
            status_df,
            names="status",
            values="total_complaints",
            hole=0.45,
            color_discrete_sequence=BLUE_PALETTE,
        )
        apply_blue_theme(fig_stat, "Resolution Status Breakdown")
        st.plotly_chart(fig_stat, width="stretch")

    col5, col6 = st.columns(2)
    with col5:
        fig_zone_vol = px.bar(
            zone_df.sort_values("total_complaints", ascending=False),
            x="zone",
            y="total_complaints",
            text="total_complaints",
            color="total_complaints",
            color_continuous_scale=["#7CC0F7", "#1D6FA5", "#0B4F8A"],
            labels={"zone": "Zone", "total_complaints": "Total Complaints"},
        )
        fig_zone_vol.update_traces(texttemplate="%{text:,}", textposition="outside")
        apply_blue_theme(fig_zone_vol, "Zone-Wise Complaint Volume", height=360, show_legend=False)
        fig_zone_vol.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_zone_vol, width="stretch")

    with col6:
        if not hourly_df.empty:
            fig_hr = px.bar(
                hourly_df,
                x="reg_hour",
                y="total_complaints",
                color_discrete_sequence=[PRIMARY_BLUE],
                labels={"reg_hour": "Hour of Day (IST)", "total_complaints": "Complaints"},
            )
            apply_blue_theme(
                fig_hr,
                "Hourly Registration Pattern (IST)",
                height=360,
                show_legend=False,
            )
            fig_hr.update_xaxes(dtick=2)
            st.plotly_chart(fig_hr, width="stretch")

    if not localities_df.empty:
        st.markdown("#### Top 15 Localities by Complaint Volume (Zero PII)")
        st.dataframe(
            localities_df,
            width="stretch",
            hide_index=True,
            column_config={
                "locality": "Locality",
                "zone": "Zone",
                "total_complaints": st.column_config.NumberColumn("Total", format="%d"),
                "resolved_complaints": st.column_config.NumberColumn("Resolved", format="%d"),
                "pending_complaints": st.column_config.NumberColumn("Pending", format="%d"),
                "overdue_complaints": st.column_config.NumberColumn("Overdue", format="%d"),
                "sla_compliance_pct": st.column_config.NumberColumn("SLA %", format="%.1f%%"),
            },
        )
