"""Page 4: SLA Performance (Complaint & Incident Levels)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.incident_metrics import (
    get_incident_breakdown,
    get_incident_resolution_time_samples,
    get_incident_sla_by_category,
    get_incident_summary,
    get_incident_zone_ranking,
)
from src.analytics.sla_metrics import (
    get_monthly_sla_trend,
    get_resolution_time_samples,
    get_sla_by_category,
    get_sla_by_zone,
    get_sla_kpis,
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


def _render_sla_charts_and_table(
    *,
    level_label: str,
    unit_label: str,
    cat_df: pd.DataFrame,
    zone_df: pd.DataFrame,
    monthly_df: pd.DataFrame,
    samples_df: pd.DataFrame,
    month_col: str,
    cat_total_col: str,
    cat_res_col: str,
    cat_within_col: str,
    cat_late_col: str,
    cat_pending_col: str,
    zone_late_col: str,
    duration_col: str,
    pal: dict[str, object],
) -> None:
    """Render shared SLA category, monthly, distribution, target, and zone visuals."""
    col1, col2 = st.columns(2)
    with col1:
        fig_cat = px.bar(
            cat_df,
            x="sla_compliance_pct",
            y="category",
            orientation="h",
            text="sla_compliance_pct",
            color="clock_type",
            color_discrete_map={"WORKING": pal["navy"], "24X7": pal["teal"]},
            labels={
                "sla_compliance_pct": "SLA Compliance (%)",
                "category": "Category",
                "clock_type": "SLA Clock",
            },
        )
        fig_cat.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        apply_blue_theme(fig_cat, f"[{level_label}] SLA Compliance (%) by Complaint Type")
        st.plotly_chart(fig_cat, width="stretch", theme=None)

    with col2:
        fig_late = go.Figure()
        fig_late.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df[cat_within_col],
                name="Within Time",
                marker_color=pal["blue"],
            )
        )
        fig_late.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df[cat_late_col],
                name="Late Resolved",
                marker_color=pal["alert"],
            )
        )
        fig_late.update_layout(barmode="stack")
        apply_blue_theme(
            fig_late, f"[{level_label}] Late vs Within-SLA Resolved {unit_label} by Type"
        )
        fig_late.update_xaxes(title_text="Category")
        fig_late.update_yaxes(title_text=unit_label)
        st.plotly_chart(fig_late, width="stretch", theme=None)

    col3, col4 = st.columns(2)
    with col3:
        fig_trend = go.Figure()
        fig_trend.add_trace(
            go.Scatter(
                x=monthly_df[month_col],
                y=monthly_df["sla_compliance_pct"],
                mode="lines+markers",
                name="SLA Compliance %",
                line=dict(color=pal["navy"], width=3),
            )
        )
        apply_blue_theme(fig_trend, f"[{level_label}] Monthly SLA Compliance Trend (%)")
        fig_trend.update_xaxes(title_text="Reporting Month")
        fig_trend.update_yaxes(title_text="SLA %", range=[0, 105])
        st.plotly_chart(fig_trend, width="stretch", theme=None)

    with col4:
        if not samples_df.empty:
            fig_box = px.box(
                samples_df,
                x="category",
                y=duration_col,
                color="category",
                points=False,
                color_discrete_sequence=pal["palette"],
                labels={
                    "category": "Category",
                    duration_col: "Resolution Time (SLA hrs)",
                },
            )
            apply_blue_theme(
                fig_box,
                f"[{level_label}] Resolution Time Distribution by Category (SLA Clock Hours)",
                show_legend=False,
            )
            st.plotly_chart(fig_box, width="stretch", theme=None)

    col5, col6 = st.columns(2)
    with col5:
        fig_target = go.Figure()
        fig_target.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df["time_allowed_hrs"],
                name="Target (hrs)",
                marker_color="#94A3B8",
            )
        )
        fig_target.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df["median_resolution_hours"],
                name="Median (hrs)",
                marker_color=pal["navy"],
            )
        )
        fig_target.add_trace(
            go.Bar(
                x=cat_df["category"],
                y=cat_df["p90_resolution_hours"],
                name="P90 (hrs)",
                marker_color=pal["accent"],
            )
        )
        fig_target.update_layout(barmode="group")
        apply_blue_theme(
            fig_target,
            f"[{level_label}] Contract Target vs Median & P90 Resolution Hours",
            height=360,
        )
        fig_target.update_xaxes(title_text="Category")
        fig_target.update_yaxes(title_text="Hours")
        st.plotly_chart(fig_target, width="stretch", theme=None)

    with col6:
        fig_zone = px.bar(
            zone_df.sort_values("sla_compliance_pct", ascending=True),
            x="zone",
            y="sla_compliance_pct",
            text="sla_compliance_pct",
            color=zone_late_col,
            color_continuous_scale=pal["heat_scale_inv"],
            labels={
                "zone": "Zone",
                "sla_compliance_pct": "SLA Compliance (%)",
                zone_late_col: "Late Resolved",
            },
        )
        fig_zone.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        apply_blue_theme(
            fig_zone,
            f"[{level_label}] SLA Compliance (%) by Zone",
            height=360,
            show_legend=False,
        )
        fig_zone.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_zone, width="stretch", theme=None)

    st.markdown(f"#### [{level_label}] SLA Performance Summary by Complaint Type")
    st.dataframe(
        cat_df,
        width="stretch",
        hide_index=True,
        column_config={
            "category": "Category",
            "time_allowed_hrs": st.column_config.NumberColumn("Target (hrs)", format="%.0f"),
            "clock_type": "Clock Type",
            cat_total_col: st.column_config.NumberColumn(f"Total {unit_label}", format="%d"),
            cat_res_col: st.column_config.NumberColumn("Resolved", format="%d"),
            cat_within_col: st.column_config.NumberColumn("Within SLA", format="%d"),
            cat_late_col: st.column_config.NumberColumn("Late", format="%d"),
            cat_pending_col: st.column_config.NumberColumn("Pending / Open", format="%d"),
            "sla_compliance_pct": st.column_config.NumberColumn("SLA %", format="%.1f%%"),
            "median_resolution_hours": st.column_config.NumberColumn("Median (hrs)", format="%.2f"),
            "p90_resolution_hours": st.column_config.NumberColumn("P90 (hrs)", format="%.2f"),
        },
    )


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render SLA compliance by category/zone at both Complaint and Incident levels."""
    st.subheader("SLA Performance (Complaint & Incident Levels)")
    render_active_filter_bar(filters)
    q = filters.as_query_kwargs()
    pal = get_theme_palette()

    sla_kpis = run_cached_query(get_sla_kpis, db_path=db_path, **q)
    inc_kpis = run_cached_query(get_incident_summary, db_path=db_path, **q)
    render_info_banner(
        f"Confirmed SLA Rules (`{sla_kpis['sla_clock_stop_rule']}`): Resolution clock stops at "
        "RESOLVED (CLOSE_DT - 3 days before 2026-04-01; RESOLVED_DT from 2026-04-01 onwards). "
        "Historical Leakage SLA: 48h (< 2026-04-01) -> 24h (>= 2026-04-01) working hours "
        "(Mon–Sat 10:00–17:30); SEWER OVERFLOW, NO WATER, and CONTAMINATED WATER use a 24x7 clock. "
        "Incidents resolve at the >= 90% complaint threshold."
    )

    tab_comp, tab_inc = st.tabs(["Complaint Level", "Incident Level (90% Threshold)"])

    with tab_comp:
        render_kpi_cards(
            [
                {
                    "label": "Complaint SLA Evaluated",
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
        else:
            cat_df = run_cached_query(get_sla_by_category, db_path=db_path, **q)
            zone_df = run_cached_query(get_sla_by_zone, db_path=db_path, **q)
            monthly_df = run_cached_query(get_monthly_sla_trend, db_path=db_path, **q)
            samples_df = run_cached_query(
                get_resolution_time_samples, db_path=db_path, limit=12000, **q
            )
            _render_sla_charts_and_table(
                level_label="Complaint Level",
                unit_label="Complaints",
                cat_df=cat_df,
                zone_df=zone_df,
                monthly_df=monthly_df,
                samples_df=samples_df,
                month_col="reporting_month",
                cat_total_col="registered",
                cat_res_col="resolved",
                cat_within_col="within_sla",
                cat_late_col="late_resolved",
                cat_pending_col="pending",
                zone_late_col="late_resolved",
                duration_col="sla_resolution_hours",
                pal=pal,
            )

    with tab_inc:
        inc_evaluated = int(inc_kpis["within_sla_incidents"]) + int(inc_kpis["late_incidents"])
        render_kpi_cards(
            [
                {
                    "label": "Incident SLA Evaluated",
                    "value": f"{inc_evaluated:,}",
                    "sub": f"{inc_kpis['total_incidents']:,} total incidents",
                },
                {
                    "label": "Within SLA",
                    "value": f"{inc_kpis['within_sla_incidents']:,}",
                    "sub": f"{inc_kpis['incident_sla_compliance_pct']:.1f}% compliance",
                },
                {
                    "label": "Late Resolved",
                    "value": f"{inc_kpis['late_incidents']:,}",
                    "tone": "alert" if inc_kpis["late_incidents"] > 0 else "",
                },
                {
                    "label": "Median Duration",
                    "value": f"{inc_kpis['median_resolution_hours']:.2f} hrs",
                },
                {
                    "label": "P90 Duration",
                    "value": f"{inc_kpis['p90_resolution_hours']:.2f} hrs",
                },
            ]
        )

        if inc_evaluated == 0:
            st.info("No resolved SLA-evaluated incidents match the current filter selection.")
        else:
            inc_cat_df = run_cached_query(get_incident_sla_by_category, db_path=db_path, **q)
            inc_zone_df = run_cached_query(get_incident_zone_ranking, db_path=db_path, **q)
            inc_monthly_df = run_cached_query(
                get_incident_breakdown, db_path=db_path, group_by="reporting_month", **q
            )
            inc_samples_df = run_cached_query(
                get_incident_resolution_time_samples, db_path=db_path, limit=12000, **q
            )
            _render_sla_charts_and_table(
                level_label="Incident Level (90% Rule)",
                unit_label="Incidents",
                cat_df=inc_cat_df,
                zone_df=inc_zone_df,
                monthly_df=inc_monthly_df,
                samples_df=inc_samples_df,
                month_col="group_key",
                cat_total_col="total_incidents",
                cat_res_col="resolved_incidents",
                cat_within_col="within_sla_incidents",
                cat_late_col="late_incidents",
                cat_pending_col="open_incidents",
                zone_late_col="late_incidents",
                duration_col="duration_hours",
                pal=pal,
            )
