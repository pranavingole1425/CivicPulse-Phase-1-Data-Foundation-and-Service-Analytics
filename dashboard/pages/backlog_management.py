"""Page 5: Backlog Management (Complaint & Incident Levels; oldest overdue first)."""

from __future__ import annotations

from pathlib import Path

import plotly.graph_objects as go
import streamlit as st
from src.analytics.backlog_metrics import (
    get_ageing_breakdown,
    get_backlog_kpis,
    get_daily_backlog_trend,
    get_overdue_complaints,
    get_zone_pending_summary,
)
from src.analytics.incident_metrics import (
    get_incident_ageing_breakdown,
    get_incident_backlog_kpis,
    get_incident_zone_pending_summary,
    get_overdue_incidents,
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


def _render_complaint_backlog(
    db_path: Path,
    q: dict[str, object],
    pal: dict[str, object],
) -> None:
    kpis = run_cached_query(get_backlog_kpis, db_path=db_path, **q)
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
    fc1, fc2, fc3, fc4 = st.columns([2, 2, 2, 1])
    with fc1:
        selected_buckets = st.multiselect(
            "Filter Ageing Bucket",
            options=["0-24h", "24-48h", "48-72h", "3-7d", ">7d"],
            default=[],
            placeholder="All buckets",
            key="cp_backlog_buckets",
        )
    with fc2:
        selected_statuses = st.multiselect(
            "Filter Status",
            options=["OPEN", "IN PROGRESS"],
            default=[],
            placeholder="All open statuses",
            key="cp_backlog_statuses",
        )
    with fc3:
        search_text = st.text_input(
            "Search Complaint No / Locality",
            value="",
            placeholder="e.g., Freeganj or KJ_",
            key="cp_backlog_search",
        )
    with fc4:
        row_limit = st.selectbox(
            "Max Rows",
            options=[100, 300, 500, 1000],
            index=1,
            key="cp_backlog_limit",
        )

    overdue_df = run_cached_query(
        get_overdue_complaints,
        db_path=db_path,
        limit=int(row_limit),
        ageing_buckets=selected_buckets or None,
        statuses=selected_statuses or None,
        search_text=search_text or None,
        **q,
    )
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
                "time_allowed_hrs": st.column_config.NumberColumn("Target (hrs)", format="%.0f"),
                "clock_type": "Clock",
                "age_hours": st.column_config.NumberColumn("Age (hrs)", format="%.1f"),
                "ageing_bucket": "Age Bucket",
            },
        )
        st.download_button(
            "Download Filtered Overdue List (CSV, Zero PII)",
            data=overdue_df.to_csv(index=False).encode("utf-8"),
            file_name="civicpulse_overdue_complaints.csv",
            mime="text/csv",
        )

    ageing_df = run_cached_query(get_ageing_breakdown, db_path=db_path, **q)
    zone_pend_df = run_cached_query(get_zone_pending_summary, db_path=db_path, **q)
    daily_df = run_cached_query(get_daily_backlog_trend, db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        if not ageing_df.empty:
            fig_age = go.Figure()
            fig_age.add_trace(
                go.Bar(
                    x=ageing_df["ageing_bucket"],
                    y=ageing_df["open_complaints"],
                    name="Open",
                    marker_color=pal["blue"],
                )
            )
            fig_age.add_trace(
                go.Bar(
                    x=ageing_df["ageing_bucket"],
                    y=ageing_df["overdue_complaints"],
                    name="Overdue",
                    marker_color=pal["alert"],
                )
            )
            fig_age.update_layout(barmode="group")
            apply_blue_theme(fig_age, "Complaint Ageing Buckets (Open vs Overdue)")
            fig_age.update_xaxes(title_text="Ageing Bucket")
            fig_age.update_yaxes(title_text="Complaints")
            st.plotly_chart(fig_age, width="stretch", theme=None)

    with col2:
        if not zone_pend_df.empty:
            fig_zp = go.Figure()
            fig_zp.add_trace(
                go.Bar(
                    x=zone_pend_df["zone_name"],
                    y=zone_pend_df["pending_complaints"],
                    name="Pending",
                    marker_color=pal["navy"],
                )
            )
            fig_zp.add_trace(
                go.Bar(
                    x=zone_pend_df["zone_name"],
                    y=zone_pend_df["overdue_complaints"],
                    name="Overdue",
                    marker_color=pal["alert"],
                )
            )
            fig_zp.update_layout(barmode="group")
            apply_blue_theme(fig_zp, "Zone-Wise Pending & Overdue Complaints")
            fig_zp.update_xaxes(title_text="Zone")
            fig_zp.update_yaxes(title_text="Complaints")
            st.plotly_chart(fig_zp, width="stretch", theme=None)

    if not daily_df.empty:
        fig_daily = go.Figure()
        fig_daily.add_trace(
            go.Scatter(
                x=daily_df["metric_date"],
                y=daily_df["closing_backlog"],
                name="Closing Backlog",
                mode="lines",
                line=dict(color=pal["navy"], width=2.5),
            )
        )
        fig_daily.add_trace(
            go.Scatter(
                x=daily_df["metric_date"],
                y=daily_df["overdue_complaints"],
                name="Overdue Backlog",
                mode="lines",
                line=dict(color=pal["alert"], width=2),
            )
        )
        apply_blue_theme(fig_daily, "Daily Backlog & Overdue Trend", height=360)
        fig_daily.update_xaxes(title_text="Date")
        fig_daily.update_yaxes(title_text="Complaints")
        st.plotly_chart(fig_daily, width="stretch", theme=None)

    if not zone_pend_df.empty:
        st.markdown("#### Zone Pending & Ageing Summary (Complaints)")
        st.dataframe(
            zone_pend_df,
            width="stretch",
            hide_index=True,
            column_config={
                "zone_name": "Zone",
                "pending_complaints": st.column_config.NumberColumn("Pending", format="%d"),
                "overdue_complaints": st.column_config.NumberColumn("Overdue", format="%d"),
                "median_open_age_hours": st.column_config.NumberColumn(
                    "Median Open Age (hrs)", format="%.1f"
                ),
                "max_open_age_hours": st.column_config.NumberColumn(
                    "Max Open Age (hrs)", format="%.1f"
                ),
            },
        )


def _render_incident_backlog(
    db_path: Path,
    q: dict[str, object],
    pal: dict[str, object],
) -> None:
    inc_kpis = run_cached_query(get_incident_backlog_kpis, db_path=db_path, **q)
    render_kpi_cards(
        [
            {
                "label": "Open Incidents (<90%)",
                "value": f"{inc_kpis['open_incidents']:,}",
                "sub": "Incidents below 90% resolution",
                "tone": "warn" if inc_kpis["open_incidents"] > 0 else "",
            },
            {
                "label": "Overdue Incidents",
                "value": f"{inc_kpis['overdue_incidents']:,}",
                "sub": f"{inc_kpis['overdue_share_pct']:.1f}% of open incidents",
                "tone": "alert" if inc_kpis["overdue_incidents"] > 0 else "",
            },
            {
                "label": "Median Open Age",
                "value": f"{inc_kpis['median_open_age_hours']:.1f} hrs",
            },
            {
                "label": "Max Open Age",
                "value": f"{inc_kpis['max_open_age_hours']:.1f} hrs",
                "tone": "alert" if inc_kpis["max_open_age_hours"] > 168 else "",
            },
        ]
    )

    st.markdown("#### Oldest Overdue Incidents First (90% Threshold)")
    ic1, ic2, ic3 = st.columns([2, 3, 1])
    with ic1:
        inc_buckets = st.multiselect(
            "Filter Ageing Bucket",
            options=["0-24h", "24-48h", "48-72h", "3-7d", ">7d"],
            default=[],
            placeholder="All buckets",
            key="cp_inc_backlog_buckets",
        )
    with ic2:
        inc_search = st.text_input(
            "Search Incident ID / Locality",
            value="",
            placeholder="e.g., Freeganj or INC-",
            key="cp_inc_backlog_search",
        )
    with ic3:
        inc_limit = st.selectbox(
            "Max Rows",
            options=[100, 300, 500, 1000],
            index=1,
            key="cp_inc_backlog_limit",
        )

    overdue_inc_df = run_cached_query(
        get_overdue_incidents,
        db_path=db_path,
        limit=int(inc_limit),
        ageing_buckets=inc_buckets or None,
        search_text=inc_search or None,
        **q,
    )
    if overdue_inc_df.empty:
        st.success("No overdue open incidents found for the current filters.")
    else:
        st.dataframe(
            overdue_inc_df,
            width="stretch",
            hide_index=True,
            column_config={
                "incident_id": "Incident ID",
                "zone_name": "Zone",
                "locality": "Locality",
                "category": "Category",
                "complaint_count": st.column_config.NumberColumn("Complaints", format="%d"),
                "resolved_complaint_count": st.column_config.NumberColumn("Resolved", format="%d"),
                "pending_complaint_count": st.column_config.NumberColumn("Pending", format="%d"),
                "first_reg_dt": "First Registered",
                "time_allowed_hrs": st.column_config.NumberColumn("Target (hrs)", format="%.0f"),
                "clock_type": "Clock",
                "age_hours": st.column_config.NumberColumn("Age (hrs)", format="%.1f"),
                "ageing_bucket": "Age Bucket",
            },
        )
        st.download_button(
            "Download Filtered Overdue Incidents (CSV, Zero PII)",
            data=overdue_inc_df.to_csv(index=False).encode("utf-8"),
            file_name="civicpulse_overdue_incidents.csv",
            mime="text/csv",
            key="cp_inc_overdue_dl",
        )

    inc_age_df = run_cached_query(get_incident_ageing_breakdown, db_path=db_path, **q)
    inc_zone_df = run_cached_query(get_incident_zone_pending_summary, db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        if not inc_age_df.empty:
            fig_ia = go.Figure()
            fig_ia.add_trace(
                go.Bar(
                    x=inc_age_df["ageing_bucket"],
                    y=inc_age_df["open_incidents"],
                    name="Open",
                    marker_color=pal["blue"],
                )
            )
            fig_ia.add_trace(
                go.Bar(
                    x=inc_age_df["ageing_bucket"],
                    y=inc_age_df["overdue_incidents"],
                    name="Overdue",
                    marker_color=pal["alert"],
                )
            )
            fig_ia.update_layout(barmode="group")
            apply_blue_theme(fig_ia, "Incident Ageing Buckets (Open vs Overdue)")
            fig_ia.update_xaxes(title_text="Ageing Bucket")
            fig_ia.update_yaxes(title_text="Incidents")
            st.plotly_chart(fig_ia, width="stretch", theme=None)

    with col2:
        if not inc_zone_df.empty:
            fig_izp = go.Figure()
            fig_izp.add_trace(
                go.Bar(
                    x=inc_zone_df["zone_name"],
                    y=inc_zone_df["open_incidents"],
                    name="Open",
                    marker_color=pal["navy"],
                )
            )
            fig_izp.add_trace(
                go.Bar(
                    x=inc_zone_df["zone_name"],
                    y=inc_zone_df["overdue_incidents"],
                    name="Overdue",
                    marker_color=pal["alert"],
                )
            )
            fig_izp.update_layout(barmode="group")
            apply_blue_theme(fig_izp, "Zone-Wise Open & Overdue Incidents")
            fig_izp.update_xaxes(title_text="Zone")
            fig_izp.update_yaxes(title_text="Incidents")
            st.plotly_chart(fig_izp, width="stretch", theme=None)

    if not inc_zone_df.empty:
        st.markdown("#### Zone Pending & Ageing Summary (Incidents)")
        st.dataframe(
            inc_zone_df,
            width="stretch",
            hide_index=True,
            column_config={
                "zone_name": "Zone",
                "open_incidents": st.column_config.NumberColumn("Open Incidents", format="%d"),
                "overdue_incidents": st.column_config.NumberColumn("Overdue Incidents", format="%d"),
                "median_open_age_hours": st.column_config.NumberColumn(
                    "Median Open Age (hrs)", format="%.1f"
                ),
                "max_open_age_hours": st.column_config.NumberColumn(
                    "Max Open Age (hrs)", format="%.1f"
                ),
            },
        )


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render backlog KPIs, oldest-first overdue lists, and ageing at both levels."""
    st.subheader("Backlog Management (Complaint & Incident Levels)")
    render_active_filter_bar(filters)
    q = filters.as_query_kwargs()
    pal = get_theme_palette()

    tab_comp, tab_inc = st.tabs(["Complaint Level Backlog", "Incident Level Backlog"])
    with tab_comp:
        _render_complaint_backlog(db_path, q, pal)
    with tab_inc:
        _render_incident_backlog(db_path, q, pal)
