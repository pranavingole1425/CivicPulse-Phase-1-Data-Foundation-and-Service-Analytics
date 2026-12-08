"""Page 6: Incident Analysis."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.incident_metrics import (
    get_incident_breakdown,
    get_incident_summary,
    get_multi_complaint_incidents,
)

from dashboard.components import (
    ACCENT_BLUE,
    BLUE_PALETTE,
    PRIMARY_NAVY,
    DashboardFilters,
    apply_blue_theme,
    render_info_banner,
    render_kpi_cards,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render incident-level KPIs, monthly/zone/category distributions, and burst clusters."""
    st.subheader("Incident Analysis")
    q = filters.as_query_kwargs()

    inc = get_incident_summary(db_path=db_path, **q)
    render_info_banner(
        "Incident Grouping Rule (BRD R15–R17 / DEC-02): Complaints of the same canonical category, "
        "zone, and locality within 6 hours are grouped into one incident. Incident resolution follows "
        "`last_resolved` by default pending client confirmation on Open Point 2.",
        warning=True,
    )

    render_kpi_cards(
        [
            {
                "label": "Total Incidents",
                "value": f"{inc['total_incidents']:,}",
                "sub": "Distinct service events",
            },
            {
                "label": "Associated Complaints",
                "value": f"{inc['total_associated_complaints']:,}",
                "sub": "Complaints mapped 1:1",
            },
            {
                "label": "Multi-Complaint Incidents",
                "value": f"{inc['multi_complaint_incidents']:,}",
                "sub": f"{inc['complaints_in_multi_incidents']:,} complaints in clusters",
                "tone": "warn" if inc["multi_complaint_incidents"] > 0 else "",
            },
            {
                "label": "Incident SLA Compliance",
                "value": f"{inc['incident_sla_compliance_pct']:.1f}%",
                "sub": f"{inc['within_sla_incidents']:,} within / {inc['late_incidents']:,} late",
            },
            {
                "label": "Median Incident Duration",
                "value": f"{inc['median_resolution_hours']:.1f} hrs",
                "sub": f"P90: {inc['p90_resolution_hours']:.1f} hrs",
            },
        ]
    )

    if inc["total_incidents"] == 0:
        st.info("No incidents match the current filter selection.")
        return

    monthly_df = get_incident_breakdown(group_by="reporting_month", db_path=db_path, **q)
    zone_group_col = "zone_group" if filters.use_zone_group else "zone_name"
    zone_df = get_incident_breakdown(group_by=zone_group_col, db_path=db_path, **q)
    cat_df = get_incident_breakdown(group_by="category", db_path=db_path, **q)
    burst_df = get_multi_complaint_incidents(limit=100, db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        fig_m = go.Figure()
        fig_m.add_trace(
            go.Bar(
                x=monthly_df["group_key"],
                y=monthly_df["total_incidents"],
                name="Total Incidents",
                marker_color=PRIMARY_NAVY,
            )
        )
        fig_m.add_trace(
            go.Scatter(
                x=monthly_df["group_key"],
                y=monthly_df["multi_complaint_incidents"],
                name="Multi-Complaint (Burst)",
                mode="lines+markers",
                line=dict(color=ACCENT_BLUE, width=2.5),
            )
        )
        apply_blue_theme(fig_m, "Monthly Incident Trends")
        st.plotly_chart(fig_m, width="stretch")

    with col2:
        fig_z = px.bar(
            zone_df,
            x="group_key",
            y="total_incidents",
            color="multi_complaint_incidents",
            color_continuous_scale=["#7CC0F7", "#1D6FA5", "#0B4F8A"],
        )
        apply_blue_theme(fig_z, "Incident Distribution by Zone", show_legend=False)
        st.plotly_chart(fig_z, width="stretch")

    fig_cat = px.bar(
        cat_df,
        x="group_key",
        y=["total_incidents", "associated_complaints"],
        barmode="group",
        color_discrete_sequence=[BLUE_PALETTE[0], BLUE_PALETTE[2]],
    )
    apply_blue_theme(fig_cat, "Incident vs Complaint Count by Category", height=350)
    st.plotly_chart(fig_cat, width="stretch")

    st.markdown("#### Largest Multi-Complaint / Burst Main Incidents")
    if burst_df.empty:
        st.info("No multi-complaint incidents for the current filter selection.")
    else:
        st.dataframe(burst_df, width="stretch", hide_index=True)
