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
    DashboardFilters,
    apply_blue_theme,
    get_theme_palette,
    render_active_filter_bar,
    render_info_banner,
    render_kpi_cards,
    run_cached_query,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render incident-level KPIs, monthly/zone/category distributions, and burst clusters."""
    st.subheader("Incident Analysis (Incident Level – >= 90% Resolution Threshold)")
    render_active_filter_bar(filters)
    q = filters.as_query_kwargs()
    pal = get_theme_palette()

    inc = run_cached_query(get_incident_summary, db_path=db_path, **q)
    render_info_banner(
        "Incident Grouping & 90% Resolution Rule (BRD R15–R16 / Client Clarification): Complaints "
        "of the same canonical category, zone, and locality within 6 hours form one incident. An "
        "incident is marked RESOLVED when at least 90% (ceiling) of its constituent complaints are "
        "resolved, using that threshold-crossing RESOLVED timestamp for SLA evaluation.",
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

    monthly_df = run_cached_query(
        get_incident_breakdown, db_path=db_path, group_by="reporting_month", **q
    )
    zone_group_col = "zone_group" if filters.use_zone_group else "zone_name"
    zone_df = run_cached_query(
        get_incident_breakdown, db_path=db_path, group_by=zone_group_col, **q
    )
    cat_df = run_cached_query(get_incident_breakdown, db_path=db_path, group_by="category", **q)

    col1, col2 = st.columns(2)
    with col1:
        fig_m = go.Figure()
        fig_m.add_trace(
            go.Bar(
                x=monthly_df["group_key"],
                y=monthly_df["total_incidents"],
                name="Total Incidents",
                marker_color=pal["navy"],
            )
        )
        fig_m.add_trace(
            go.Scatter(
                x=monthly_df["group_key"],
                y=monthly_df["multi_complaint_incidents"],
                name="Multi-Complaint (Burst)",
                mode="lines+markers",
                line=dict(color=pal["accent"], width=2.5),
            )
        )
        apply_blue_theme(fig_m, "Monthly Incident Trends")
        fig_m.update_xaxes(title_text="Reporting Month")
        fig_m.update_yaxes(title_text="Incidents")
        st.plotly_chart(fig_m, width="stretch", theme=None)

    with col2:
        fig_z = px.bar(
            zone_df,
            x="group_key",
            y="total_incidents",
            color="multi_complaint_incidents",
            color_continuous_scale=pal["volume_scale"],
            labels={
                "group_key": "Zone",
                "total_incidents": "Incidents",
                "multi_complaint_incidents": "Multi-Complaint",
            },
        )
        apply_blue_theme(fig_z, "Incident Distribution by Zone", show_legend=False)
        fig_z.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_z, width="stretch", theme=None)

    fig_cat = go.Figure()
    fig_cat.add_trace(
        go.Bar(
            x=cat_df["group_key"],
            y=cat_df["total_incidents"],
            name="Total Incidents",
            marker_color=pal["navy"],
        )
    )
    fig_cat.add_trace(
        go.Bar(
            x=cat_df["group_key"],
            y=cat_df["associated_complaints"],
            name="Associated Complaints",
            marker_color=pal["accent"],
        )
    )
    fig_cat.update_layout(barmode="group")
    apply_blue_theme(fig_cat, "Incident vs Complaint Count by Category", height=350)
    fig_cat.update_xaxes(title_text="Category")
    fig_cat.update_yaxes(title_text="Count")
    st.plotly_chart(fig_cat, width="stretch", theme=None)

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

    burst_df = run_cached_query(
        get_multi_complaint_incidents,
        db_path=db_path,
        limit=int(inc_limit),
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
                "required_resolved_count": st.column_config.NumberColumn("90% Req", format="%d"),
                "resolved_complaint_count": st.column_config.NumberColumn("Resolved", format="%d"),
                "pending_complaint_count": st.column_config.NumberColumn("Pending", format="%d"),
                "resolved_pct": st.column_config.NumberColumn("Resolved %", format="%.1f%%"),
                "incident_status": "Status",
                "incident_stop_dt": "90% Stop At",
                "duration_hours": st.column_config.NumberColumn("Duration (hrs)", format="%.2f"),
                "time_allowed_hrs": st.column_config.NumberColumn("Target (hrs)", format="%.0f"),
                "is_within_sla": "Within SLA",
            },
        )
