"""Page 1: Executive Overview."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.complaint_metrics import (
    get_category_distribution,
    get_complaint_kpis,
    get_monthly_complaint_trend,
)
from src.analytics.incident_metrics import get_incident_summary
from src.analytics.sla_metrics import (
    get_leakage_monthly_zone_trend,
    get_leakage_zone_ranking,
    get_sla_by_zone,
    get_sla_kpis,
)

from dashboard.components import (
    ACCENT_BLUE,
    BLUE_PALETTE,
    PRIMARY_BLUE,
    PRIMARY_NAVY,
    DashboardFilters,
    apply_blue_theme,
    render_active_filter_bar,
    render_info_banner,
    render_kpi_cards,
)


def render(db_path: Path, filters: DashboardFilters) -> None:
    """Render Executive Overview KPIs, core charts, and main business question summary."""
    st.subheader("Executive Overview")
    render_active_filter_bar(filters)
    q = filters.as_query_kwargs()

    comp_kpis = get_complaint_kpis(db_path=db_path, **q)
    sla_kpis = get_sla_kpis(db_path=db_path, **q)
    inc_kpis = get_incident_summary(db_path=db_path, **q)

    render_info_banner(
        f"Provisional SLA Notice (Open Point 1 / DEC-01): Compliance and resolution durations "
        f"currently use `{sla_kpis['sla_clock_stop_rule']}` as the SLA clock endpoint pending "
        f"client confirmation on RESOLVED_DT vs CLOSE_DT.",
        warning=True,
    )

    render_kpi_cards(
        [
            {
                "label": "Total Complaints",
                "value": f"{comp_kpis['total_complaints']:,}",
                "sub": "Validated non-billing",
            },
            {
                "label": "Registered Complaints",
                "value": f"{comp_kpis['registered_complaints']:,}",
                "sub": f"{comp_kpis['multi_channel_complaints']:,} multi-channel",
            },
            {
                "label": "Resolved Complaints",
                "value": f"{comp_kpis['resolved_complaints']:,}",
                "sub": f"{sla_kpis['late_resolved_count']:,} resolved late",
            },
            {
                "label": "Pending Complaints",
                "value": f"{comp_kpis['open_complaints']:,}",
                "sub": f"{comp_kpis['in_progress_complaints']:,} in progress",
                "tone": "warn" if comp_kpis["open_complaints"] > 0 else "",
            },
            {
                "label": "SLA Compliance (Prov.)",
                "value": f"{sla_kpis['sla_compliance_pct']:.1f}%",
                "sub": f"{sla_kpis['within_sla_count']:,} / {sla_kpis['sla_evaluated_count']:,}",
                "tone": "alert" if sla_kpis["sla_compliance_pct"] < 75.0 else "",
            },
            {
                "label": "Median Resolution",
                "value": f"{sla_kpis['median_resolution_hours']:.1f} hrs",
                "sub": f"P90: {sla_kpis['p90_resolution_hours']:.1f} hrs",
            },
            {
                "label": "Total Incidents",
                "value": f"{inc_kpis['total_incidents']:,}",
                "sub": f"{inc_kpis['multi_complaint_incidents']:,} multi-complaint",
            },
        ]
    )

    if comp_kpis["total_complaints"] == 0:
        st.info("No complaints match the current filter selection.")
        return

    monthly_df = get_monthly_complaint_trend(db_path=db_path, **q)
    cat_df = get_category_distribution(db_path=db_path, **q)
    zone_df = get_sla_by_zone(db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        fig_trend = go.Figure()
        fig_trend.add_trace(
            go.Scatter(
                x=monthly_df["reporting_month"],
                y=monthly_df["registered"],
                mode="lines+markers",
                name="Registered",
                line=dict(color=PRIMARY_NAVY, width=3),
            )
        )
        fig_trend.add_trace(
            go.Scatter(
                x=monthly_df["reporting_month"],
                y=monthly_df["resolved"],
                mode="lines+markers",
                name="Resolved",
                line=dict(color=ACCENT_BLUE, width=2, dash="dot"),
            )
        )
        apply_blue_theme(fig_trend, "Monthly Complaint Volume Trend")
        fig_trend.update_xaxes(title_text="Reporting Month")
        fig_trend.update_yaxes(title_text="Complaints")
        st.plotly_chart(fig_trend, width="stretch")

    with col2:
        fig_res_pend = go.Figure()
        fig_res_pend.add_trace(
            go.Bar(
                x=monthly_df["reporting_month"],
                y=monthly_df["resolved"],
                name="Resolved",
                marker_color=PRIMARY_BLUE,
            )
        )
        fig_res_pend.add_trace(
            go.Bar(
                x=monthly_df["reporting_month"],
                y=monthly_df["pending"],
                name="Pending",
                marker_color="#D97706",
            )
        )
        fig_res_pend.update_layout(barmode="stack")
        apply_blue_theme(fig_res_pend, "Resolved vs Pending Complaints by Month")
        fig_res_pend.update_xaxes(title_text="Reporting Month")
        fig_res_pend.update_yaxes(title_text="Complaints")
        st.plotly_chart(fig_res_pend, width="stretch")

    col3, col4 = st.columns(2)
    with col3:
        fig_cat = px.bar(
            cat_df,
            x="total_complaints",
            y="category",
            orientation="h",
            text="share_pct",
            color="category",
            color_discrete_sequence=BLUE_PALETTE,
            labels={"total_complaints": "Complaints", "category": "Category"},
        )
        fig_cat.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        fig_cat.update_layout(yaxis=dict(categoryorder="total ascending"))
        apply_blue_theme(fig_cat, "Complaint Category Distribution", show_legend=False)
        st.plotly_chart(fig_cat, width="stretch")

    with col4:
        fig_zone = px.bar(
            zone_df.sort_values("sla_compliance_pct", ascending=True),
            x="sla_compliance_pct",
            y="zone",
            orientation="h",
            text="sla_compliance_pct",
            color="sla_compliance_pct",
            color_continuous_scale=["#B91C1C", "#3898EC", "#0B4F8A"],
            labels={"sla_compliance_pct": "SLA Compliance (%)", "zone": "Zone"},
        )
        fig_zone.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        apply_blue_theme(fig_zone, "Zone-Wise SLA Compliance (%)", show_legend=False)
        fig_zone.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_zone, width="stretch")

    st.markdown("#### Client Business Question Summary (Leakage Repair Target)")
    leak_rank = get_leakage_zone_ranking(db_path=db_path, **q)
    leak_trend = get_leakage_monthly_zone_trend(db_path=db_path, **q)
    if not leak_rank.empty:
        worst = leak_rank.iloc[0]
        second = leak_rank.iloc[1] if len(leak_rank) > 1 else worst
        best = leak_rank.sort_values("leakage_sla_pct", ascending=False).iloc[0]

        overall_leak = (
            leak_trend.groupby("reporting_month", as_index=False)
            .agg(resolved_leakage=("resolved_leakage", "sum"), late_repairs=("late_repairs", "sum"))
            .sort_values("reporting_month")
        )
        overall_leak["within_sla"] = overall_leak["resolved_leakage"] - overall_leak["late_repairs"]
        overall_leak["leakage_sla_pct"] = (
            100.0
            * overall_leak["within_sla"]
            / overall_leak["resolved_leakage"].replace(0, float("nan"))
        ).round(1)

        if len(overall_leak) >= 2:
            mid = len(overall_leak) // 2
            h1 = overall_leak.iloc[:mid]
            h2 = overall_leak.iloc[mid:]
            h1_res = int(h1["resolved_leakage"].sum())
            h1_within = int(h1["within_sla"].sum())
            h2_res = int(h2["resolved_leakage"].sum())
            h2_within = int(h2["within_sla"].sum())
            h1_pct = round(100.0 * h1_within / h1_res, 1) if h1_res else 0.0
            h2_pct = round(100.0 * h2_within / h2_res, 1) if h2_res else 0.0
            direction = "worsened" if h2_pct < h1_pct else "improved"
            trend_msg = (
                f" Across the selected period, leakage SLA {direction} from {h1_pct:.1f}% "
                f"({h1['reporting_month'].iloc[0]}–{h1['reporting_month'].iloc[-1]}) to "
                f"{h2_pct:.1f}% ({h2['reporting_month'].iloc[0]}–{h2['reporting_month'].iloc[-1]})."
            )
        else:
            trend_msg = ""

        render_info_banner(
            f"Leakage SLA misses are highest in {worst['zone']} "
            f"({int(worst['late_repairs']):,} late / {float(worst['leakage_sla_pct']):.1f}% SLA)"
            + (
                f" and {second['zone']} ({int(second['late_repairs']):,} late / "
                f"{float(second['leakage_sla_pct']):.1f}% SLA)"
                if second["zone"] != worst["zone"]
                else ""
            )
            + f", compared with {best['zone']} at {float(best['leakage_sla_pct']):.1f}% SLA."
            + trend_msg
        )

        if len(overall_leak) > 1:
            fig_leak_overall = go.Figure()
            fig_leak_overall.add_trace(
                go.Scatter(
                    x=overall_leak["reporting_month"],
                    y=overall_leak["leakage_sla_pct"],
                    mode="lines+markers",
                    name="Overall Leakage SLA %",
                    line=dict(color=PRIMARY_NAVY, width=3),
                )
            )
            apply_blue_theme(
                fig_leak_overall,
                "Monthly Leakage Repair SLA Trend (% Within 24h Working Target)",
                height=290,
            )
            fig_leak_overall.update_xaxes(title_text="Reporting Month")
            fig_leak_overall.update_yaxes(title_text="SLA %", range=[0, 105])
            st.plotly_chart(fig_leak_overall, width="stretch")
