"""Page 3: Complaint Analysis."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.complaint_metrics import (
    get_category_distribution,
    get_complaint_kpis,
    get_monthly_complaint_trend,
    get_source_distribution,
    get_status_distribution,
)
from src.analytics.sla_metrics import get_sla_by_zone

from dashboard.components import (
    BLUE_PALETTE,
    PRIMARY_BLUE,
    PRIMARY_NAVY,
    DashboardFilters,
    apply_blue_theme,
    render_kpi_cards,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render category, monthly, source/channel, zone volume, and status distributions."""
    st.subheader("Complaint Analysis")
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
    zone_df = get_sla_by_zone(use_zone_group=filters.use_zone_group, db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        fig_cat = px.bar(
            cat_df,
            x="category",
            y=["resolved_complaints", "pending_complaints"],
            barmode="stack",
            color_discrete_sequence=[PRIMARY_BLUE, "#D97706"],
        )
        apply_blue_theme(fig_cat, "Complaint Type Distribution (Resolved vs Pending)")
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

    fig_zone_vol = px.bar(
        zone_df.sort_values("total_complaints", ascending=False),
        x="zone",
        y="total_complaints",
        text="total_complaints",
        color="total_complaints",
        color_continuous_scale=["#7CC0F7", "#1D6FA5", "#0B4F8A"],
    )
    fig_zone_vol.update_traces(texttemplate="%{text:,}", textposition="outside")
    apply_blue_theme(fig_zone_vol, "Zone-Wise Complaint Volume", height=360, show_legend=False)
    fig_zone_vol.update_layout(coloraxis_showscale=False)
    st.plotly_chart(fig_zone_vol, width="stretch")
