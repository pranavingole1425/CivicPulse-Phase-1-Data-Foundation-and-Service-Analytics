"""Page 4: SLA Performance."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.sla_metrics import (
    get_monthly_sla_trend,
    get_resolution_time_samples,
    get_sla_by_category,
    get_sla_by_zone,
    get_sla_kpis,
)

from dashboard.components import (
    BLUE_PALETTE,
    PRIMARY_BLUE,
    PRIMARY_NAVY,
    DashboardFilters,
    apply_blue_theme,
    render_info_banner,
    render_kpi_cards,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render SLA compliance by category/zone, late complaints, and resolution distributions."""
    st.subheader("SLA Performance")
    q = filters.as_query_kwargs()

    sla_kpis = get_sla_kpis(db_path=db_path, **q)
    render_info_banner(
        f"Provisional SLA Rule (DEC-01): Clock stops at `{sla_kpis['sla_clock_stop_rule']}`. "
        "Working-hours categories use Mon–Sat 10:00–17:30; SEWER OVERFLOW, NO WATER, and "
        "CONTAMINATED WATER use a 24x7 clock per KJSL_complaints_targets.csv.",
        warning=True,
    )

    render_kpi_cards(
        [
            {
                "label": "SLA Evaluated",
                "value": f"{sla_kpis['sla_evaluated_count']:,}",
                "sub": "Resolved with contract target",
            },
            {
                "label": "Within SLA",
                "value": f"{sla_kpis['within_sla_count']:,}",
                "sub": f"{sla_kpis['sla_compliance_pct']:.1f}% compliance",
            },
            {
                "label": "Late Resolved",
                "value": f"{sla_kpis['late_resolved_count']:,}",
                "tone": "alert" if sla_kpis["late_resolved_count"] > 0 else "",
            },
            {
                "label": "Median Resolution",
                "value": f"{sla_kpis['median_resolution_hours']:.2f} hrs",
            },
            {
                "label": "P90 Resolution",
                "value": f"{sla_kpis['p90_resolution_hours']:.2f} hrs",
            },
        ]
    )

    if sla_kpis["sla_evaluated_count"] == 0:
        st.info("No resolved SLA-evaluated complaints match the current filter selection.")
        return

    cat_df = get_sla_by_category(db_path=db_path, **q)
    zone_df = get_sla_by_zone(use_zone_group=filters.use_zone_group, db_path=db_path, **q)
    monthly_df = get_monthly_sla_trend(db_path=db_path, **q)
    samples_df = get_resolution_time_samples(limit=12000, db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        fig_cat = px.bar(
            cat_df,
            x="sla_compliance_pct",
            y="category",
            orientation="h",
            text="sla_compliance_pct",
            color="clock_type",
            color_discrete_map={"WORKING": PRIMARY_NAVY, "24X7": "#0E8A9D"},
        )
        fig_cat.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        apply_blue_theme(fig_cat, "SLA Compliance (%) by Complaint Type")
        st.plotly_chart(fig_cat, width="stretch")

    with col2:
        fig_late = go.Figure()
        fig_late.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df["within_sla"],
                name="Within Time",
                marker_color=PRIMARY_BLUE,
            )
        )
        fig_late.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df["late_resolved"],
                name="Late Resolved",
                marker_color="#B91C1C",
            )
        )
        fig_late.update_layout(barmode="stack")
        apply_blue_theme(fig_late, "Late vs Within-SLA Resolved Complaints by Type")
        st.plotly_chart(fig_late, width="stretch")

    col3, col4 = st.columns(2)
    with col3:
        fig_trend = go.Figure()
        fig_trend.add_trace(
            go.Scatter(
                x=monthly_df["reporting_month"],
                y=monthly_df["sla_compliance_pct"],
                mode="lines+markers",
                name="SLA Compliance %",
                line=dict(color=PRIMARY_NAVY, width=3),
            )
        )
        apply_blue_theme(fig_trend, "Monthly SLA Compliance Trend (%)")
        fig_trend.update_yaxes(range=[0, 105])
        st.plotly_chart(fig_trend, width="stretch")

    with col4:
        if not samples_df.empty:
            fig_box = px.box(
                samples_df,
                x="category",
                y="sla_resolution_hours",
                color="category",
                points=False,
                color_discrete_sequence=BLUE_PALETTE,
            )
            apply_blue_theme(
                fig_box,
                "Resolution Time Distribution by Category (SLA Clock Hours)",
                show_legend=False,
            )
            st.plotly_chart(fig_box, width="stretch")

    fig_zone = px.bar(
        zone_df.sort_values("sla_compliance_pct", ascending=True),
        x="zone",
        y="sla_compliance_pct",
        text="sla_compliance_pct",
        color="late_resolved",
        color_continuous_scale=["#3898EC", "#0B4F8A", "#B91C1C"],
    )
    fig_zone.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
    apply_blue_theme(fig_zone, "SLA Compliance (%) by Zone", height=360, show_legend=False)
    st.plotly_chart(fig_zone, width="stretch")

    st.markdown("#### SLA Performance Summary by Complaint Type")
    st.dataframe(cat_df, width="stretch", hide_index=True)
