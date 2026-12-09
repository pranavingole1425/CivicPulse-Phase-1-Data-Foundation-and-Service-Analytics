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
    render_active_filter_bar,
    render_info_banner,
    render_kpi_cards,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render incident-level KPIs, monthly/zone/category distributions, and burst clusters."""
    st.subheader("Incident Analysis")
    render_active_filter_bar(filters)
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
        fig_m.update_xaxes(title_text="Reporting Month")
        fig_m.update_yaxes(title_text="Incidents")
        st.plotly_chart(fig_m, width="stretch")

    with col2:
        fig_z = px.bar(
            zone_df,
            x="group_key",
            y="total_incidents",
            color="multi_complaint_incidents",
            color_continuous_scale=["#7CC0F7", "#1D6FA5", "#0B4F8A"],
            labels={
                "group_key": "Zone",
                "total_incidents": "Incidents",
                "multi_complaint_incidents": "Multi-Complaint",
            },
        )
        apply_blue_theme(fig_z, "Incident Distribution by Zone", show_legend=False)
        fig_z.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_z, width="stretch")

    fig_cat = go.Figure()
    fig_cat.add_trace(
        go.Bar(
            x=cat_df["group_key"],
            y=cat_df["total_incidents"],
            name="Total Incidents",
            marker_color=BLUE_PALETTE[0],
        )
    )
    fig_cat.add_trace(
        go.Bar(
            x=cat_df["group_key"],
            y=cat_df["associated_complaints"],
            name="Associated Complaints",
            marker_color=BLUE_PALETTE[2],
        )
    )
    fig_cat.update_layout(barmode="group")
    apply_blue_theme(fig_cat, "Incident vs Complaint Count by Category", height=350)
    fig_cat.update_xaxes(title_text="Category")
    fig_cat.update_yaxes(title_text="Count")
    st.plotly_chart(fig_cat, width="stretch")

    st.markdown("#### Largest Multi-Complaint / Burst Main Incidents")
    ic1, ic2, ic3 = st.columns([1, 1, 1])
    with ic1:
        min_cluster = st.selectbox(
            "Minimum Complaints in Cluster",
            options=[2, 3, 4],
            index=0,
            key="cp_inc_min_cluster",
        )
    with ic2:
        inc_status = st.selectbox(
            "Incident Status",
            options=["ALL", "OPEN", "RESOLVED"],
            index=0,
            key="cp_inc_status",
        )
    with ic3:
        inc_limit = st.selectbox(
            "Max Incidents",
            options=[50, 100, 250],
            index=1,
            key="cp_inc_limit",
        )

    burst_df = get_multi_complaint_incidents(
        limit=int(inc_limit),
        db_path=db_path,
        min_complaints=int(min_cluster),
        incident_status=inc_status,
        **q,
    )
    if burst_df.empty:
        st.info("No multi-complaint incidents match the current filter selection.")
    else:
        st.dataframe(
            burst_df,
            width="stretch",
            hide_index=True,
            column_config={
                "incident_id": "Incident ID",
                "reporting_month": "Month",
                "category": "Category",
                "zone_name": "Zone",
                "locality": "Locality",
                "first_reg_dt": "First Registered",
                "last_reg_dt": "Last Registered",
                "complaint_count": st.column_config.NumberColumn("Complaints", format="%d"),
                "resolved_complaint_count": st.column_config.NumberColumn("Resolved", format="%d"),
                "pending_complaint_count": st.column_config.NumberColumn("Pending", format="%d"),
                "incident_status": "Status",
                "duration_hours": st.column_config.NumberColumn("Duration (hrs)", format="%.2f"),
            },
        )
