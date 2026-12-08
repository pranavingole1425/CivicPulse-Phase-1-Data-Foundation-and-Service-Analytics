"""Page 5: Backlog Management (oldest overdue complaints displayed first)."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.backlog_metrics import (
    get_ageing_breakdown,
    get_backlog_kpis,
    get_daily_backlog_trend,
    get_overdue_complaints,
    get_zone_pending_summary,
)

from dashboard.components import (
    BLUE_PALETTE,
    PRIMARY_NAVY,
    DashboardFilters,
    apply_blue_theme,
    render_info_banner,
    render_kpi_cards,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render backlog KPIs, oldest-first overdue complaints list, ageing, and daily trends."""
    st.subheader("Backlog Management")
    q = filters.as_query_kwargs()

    kpis = get_backlog_kpis(db_path=db_path, **q)
    render_kpi_cards(
        [
            {
                "label": "Current Open Backlog",
                "value": f"{kpis['open_backlog']:,}",
                "sub": "Unresolved complaints",
                "tone": "warn" if kpis["open_backlog"] > 0 else "",
            },
            {
                "label": "Overdue Complaints",
                "value": f"{kpis['overdue_complaints']:,}",
                "sub": f"{kpis['overdue_share_pct']:.1f}% of open backlog",
                "tone": "alert" if kpis["overdue_complaints"] > 0 else "",
            },
            {
                "label": "Median Open Age",
                "value": f"{kpis['median_open_age_hours']:.1f} hrs",
            },
            {
                "label": "Max Open Age",
                "value": f"{kpis['max_open_age_hours']:.1f} hrs",
                "tone": "alert" if kpis["max_open_age_hours"] > 168 else "",
            },
        ]
    )

    # Display oldest overdue complaints FIRST per BRD R20 & Section 11
    st.markdown("#### Oldest Overdue Complaints First (Zero PII)")
    overdue_df = get_overdue_complaints(limit=300, db_path=db_path, **q)
    if overdue_df.empty:
        st.success("No overdue complaints found for the current filters.")
    else:
        render_info_banner(
            f"Showing {len(overdue_df)} oldest overdue complaints sorted by registration "
            "timestamp ascending. Consumer names and mobile numbers are excluded."
        )
        st.dataframe(
            overdue_df,
            width="stretch",
            hide_index=True,
            column_config={
                "comp_no": "Complaint No",
                "incident_id": "Incident ID",
                "zone_name": "Zone",
                "locality": "Locality",
                "category": "Category",
                "status": "Status",
                "primary_source": "Source",
                "reg_dt": "Registered At",
                "sla_due_dt": "SLA Due At",
                "time_allowed_hrs": "Target (hrs)",
                "clock_type": "Clock",
                "age_hours": st.column_config.NumberColumn("Age (hrs)", format="%.1f"),
                "ageing_bucket": "Age Bucket",
            },
        )

    ageing_df = get_ageing_breakdown(db_path=db_path, **q)
    zone_pend_df = get_zone_pending_summary(db_path=db_path, **q)
    daily_df = get_daily_backlog_trend(db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        if not ageing_df.empty:
            fig_age = px.bar(
                ageing_df,
                x="ageing_bucket",
                y=["open_complaints", "overdue_complaints"],
                barmode="group",
                color_discrete_sequence=[BLUE_PALETTE[1], "#B91C1C"],
            )
            apply_blue_theme(fig_age, "Complaint Ageing Buckets (Open vs Overdue)")
            st.plotly_chart(fig_age, width="stretch")

    with col2:
        if not zone_pend_df.empty:
            fig_zp = px.bar(
                zone_pend_df,
                x="zone_name",
                y=["pending_complaints", "overdue_complaints"],
                barmode="group",
                color_discrete_sequence=[PRIMARY_NAVY, "#B91C1C"],
            )
            apply_blue_theme(fig_zp, "Zone-Wise Pending & Overdue Complaints")
            st.plotly_chart(fig_zp, width="stretch")

    if not daily_df.empty:
        fig_daily = go.Figure()
        fig_daily.add_trace(
            go.Scatter(
                x=daily_df["metric_date"],
                y=daily_df["closing_backlog"],
                name="Closing Backlog",
                mode="lines",
                line=dict(color=PRIMARY_NAVY, width=2.5),
            )
        )
        fig_daily.add_trace(
            go.Scatter(
                x=daily_df["metric_date"],
                y=daily_df["overdue_complaints"],
                name="Overdue Backlog",
                mode="lines",
                line=dict(color="#B91C1C", width=2),
            )
        )
        apply_blue_theme(fig_daily, "Daily Backlog & Overdue Trend", height=360)
        st.plotly_chart(fig_daily, width="stretch")
