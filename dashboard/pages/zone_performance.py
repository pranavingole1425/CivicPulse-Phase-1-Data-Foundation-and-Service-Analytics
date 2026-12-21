"""Page 2: Zone Performance & Leakage Target Analysis."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import streamlit as st
from src.analytics.incident_metrics import (
    get_incident_zone_ranking,
    get_leakage_incident_monthly_trend,
    get_leakage_incident_ranking,
)
from src.analytics.sla_metrics import (
    get_leakage_monthly_zone_trend,
    get_leakage_zone_ranking,
    get_sla_by_zone,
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
    """Render all-zone ranking, worst-performing zones, and 12-month leakage trend."""
    st.subheader("Zone Performance & Leakage Target Analysis (Complaint & Incident Levels)")
    render_active_filter_bar(filters)
    q = filters.as_query_kwargs()
    pal = get_theme_palette()

    zone_df = run_cached_query(get_sla_by_zone, db_path=db_path, **q)
    if zone_df.empty:
        st.info("No zone records match the selected filters.")
        return

    worst_zone = zone_df.iloc[0]
    best_zone = zone_df.sort_values("sla_compliance_pct", ascending=False).iloc[0]
    total_late_leak = int(zone_df["late_leakage_repairs"].sum())
    total_leak = int(zone_df["total_leakage"].sum())

    render_kpi_cards(
        [
            {
                "label": "Zones Evaluated",
                "value": f"{len(zone_df)}",
                "sub": "Includes UNALLOCATED (Rule 5)",
            },
            {
                "label": "Worst Overall SLA Zone",
                "value": str(worst_zone["zone"]),
                "sub": f"{float(worst_zone['sla_compliance_pct']):.1f}% SLA",
                "tone": "alert",
            },
            {
                "label": "Best Overall SLA Zone",
                "value": str(best_zone["zone"]),
                "sub": f"{float(best_zone['sla_compliance_pct']):.1f}% SLA",
            },
            {
                "label": "Total Leakage Complaints",
                "value": f"{total_leak:,}",
                "sub": f"{total_late_leak:,} late repairs",
                "tone": "warn" if total_late_leak > 0 else "",
            },
        ]
    )

    col1, col2 = st.columns(2)
    with col1:
        fig_sla = px.bar(
            zone_df.sort_values("sla_compliance_pct", ascending=True),
            x="sla_compliance_pct",
            y="zone",
            orientation="h",
            text="sla_compliance_pct",
            color="late_leakage_repairs",
            color_continuous_scale=pal["heat_scale_inv"],
            labels={
                "sla_compliance_pct": "SLA Compliance (%)",
                "zone": "Zone",
                "late_leakage_repairs": "Late Leakage",
            },
        )
        fig_sla.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        apply_blue_theme(
            fig_sla, "Overall SLA Compliance (%) by Zone", height=440, show_legend=False
        )
        fig_sla.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_sla, width="stretch", theme=None)

    with col2:
        fig_leak = px.bar(
            zone_df.sort_values("late_leakage_repairs", ascending=True),
            x="late_leakage_repairs",
            y="zone",
            orientation="h",
            text="late_leakage_repairs",
            color="leakage_sla_pct",
            color_continuous_scale=pal["heat_scale"],
            labels={
                "late_leakage_repairs": "Late Leakage Repairs",
                "zone": "Zone",
                "leakage_sla_pct": "Leakage SLA %",
            },
        )
        fig_leak.update_traces(texttemplate="%{text:,}", textposition="outside")
        apply_blue_theme(
            fig_leak,
            "Late Leakage Repairs by Zone (48h < Apr 2026 / 24h Apr 2026+ Working SLA)",
            height=440,
            show_legend=False,
        )
        st.plotly_chart(fig_leak, width="stretch", theme=None)

    st.markdown("#### Complete Zone Performance Ranking (Worst SLA First)")
    z_tab_comp, z_tab_inc = st.tabs(
        ["Complaint Level Ranking", "Incident Level Ranking (90% Threshold)"]
    )
    with z_tab_comp:
        st.dataframe(
            zone_df,
            width="stretch",
            hide_index=True,
            column_config={
                "rank_worst_first": "Rank",
                "zone": "Zone",
                "total_complaints": st.column_config.NumberColumn("Total", format="%d"),
                "resolved_complaints": st.column_config.NumberColumn("Resolved", format="%d"),
                "pending_complaints": st.column_config.NumberColumn("Pending", format="%d"),
                "overdue_complaints": st.column_config.NumberColumn("Overdue", format="%d"),
                "within_sla": st.column_config.NumberColumn("Within SLA", format="%d"),
                "late_resolved": st.column_config.NumberColumn("Late Resolved", format="%d"),
                "total_leakage": st.column_config.NumberColumn("Total Leakage", format="%d"),
                "late_leakage_repairs": st.column_config.NumberColumn("Late Leakage", format="%d"),
                "sla_compliance_pct": st.column_config.NumberColumn("SLA %", format="%.1f%%"),
                "leakage_sla_pct": st.column_config.NumberColumn("Leakage SLA %", format="%.1f%%"),
                "median_resolution_hours": st.column_config.NumberColumn(
                    "Median (hrs)", format="%.2f"
                ),
                "p90_resolution_hours": st.column_config.NumberColumn("P90 (hrs)", format="%.2f"),
            },
        )
    with z_tab_inc:
        inc_zone_df = run_cached_query(get_incident_zone_ranking, db_path=db_path, **q)
        st.dataframe(
            inc_zone_df,
            width="stretch",
            hide_index=True,
            column_config={
                "rank_worst_first": "Rank",
                "zone": "Zone",
                "total_incidents": st.column_config.NumberColumn("Incidents", format="%d"),
                "associated_complaints": st.column_config.NumberColumn(
                    "Assoc. Complaints", format="%d"
                ),
                "resolved_incidents": st.column_config.NumberColumn("Resolved", format="%d"),
                "open_incidents": st.column_config.NumberColumn("Open", format="%d"),
                "overdue_incidents": st.column_config.NumberColumn("Overdue", format="%d"),
                "within_sla_incidents": st.column_config.NumberColumn("Within SLA", format="%d"),
                "late_incidents": st.column_config.NumberColumn("Late", format="%d"),
                "sla_compliance_pct": st.column_config.NumberColumn("SLA %", format="%.1f%%"),
                "total_leakage_incidents": st.column_config.NumberColumn(
                    "Leakage Incidents", format="%d"
                ),
                "late_leakage_incidents": st.column_config.NumberColumn(
                    "Late Leakage", format="%d"
                ),
                "leakage_sla_pct": st.column_config.NumberColumn("Leakage SLA %", format="%.1f%%"),
                "median_resolution_hours": st.column_config.NumberColumn(
                    "Median (hrs)", format="%.2f"
                ),
                "p90_resolution_hours": st.column_config.NumberColumn("P90 (hrs)", format="%.2f"),
            },
        )

    st.markdown("#### Leakage Repair Target Trend (48h Pre-Apr 2026 vs 24h Apr 2026+)")
    leak_rank = run_cached_query(get_leakage_zone_ranking, db_path=db_path, **q)
    leak_inc_rank = run_cached_query(get_leakage_incident_ranking, db_path=db_path, **q)
    leak_monthly = run_cached_query(get_leakage_monthly_zone_trend, db_path=db_path, **q)
    leak_inc_monthly = run_cached_query(get_leakage_incident_monthly_trend, db_path=db_path, **q)
    if not leak_rank.empty or not leak_inc_rank.empty:
        lr1, lr2 = st.columns(2)
        with lr1:
            if not leak_rank.empty:
                st.markdown("##### Complaint-Level Leakage Ranking")
                st.dataframe(leak_rank, width="stretch", hide_index=True)
        with lr2:
            if not leak_inc_rank.empty:
                st.markdown("##### Incident-Level Leakage Ranking (90% Threshold)")
                st.dataframe(leak_inc_rank, width="stretch", hide_index=True)
    if not leak_rank.empty and not leak_monthly.empty:
        focus_zones = st.multiselect(
            "Compare Zones on Monthly Leakage SLA Trend",
            options=leak_rank["zone"].tolist(),
            default=leak_rank["zone"].head(5).tolist(),
            key="cp_zone_perf_focus",
        )
        plot_df = (
            leak_monthly[leak_monthly["zone"].isin(focus_zones)] if focus_zones else leak_monthly
        )
        tc1, tc2 = st.columns(2)
        with tc1:
            fig_trend = px.line(
                plot_df,
                x="reporting_month",
                y="leakage_sla_pct",
                color="zone",
                markers=True,
                color_discrete_sequence=pal["palette"],
                labels={
                    "reporting_month": "Reporting Month",
                    "leakage_sla_pct": "Leakage SLA %",
                    "zone": "Zone",
                },
            )
            apply_blue_theme(
                fig_trend, "[Complaint Level] Monthly Leakage SLA (%) by Zone", height=380
            )
            fig_trend.update_yaxes(range=[0, 105])
            st.plotly_chart(fig_trend, width="stretch", theme=None)
        with tc2:
            if not leak_inc_monthly.empty:
                inc_plot_df = (
                    leak_inc_monthly[leak_inc_monthly["zone"].isin(focus_zones)]
                    if focus_zones
                    else leak_inc_monthly
                )
                fig_inc_trend = px.line(
                    inc_plot_df,
                    x="reporting_month",
                    y="incident_leakage_sla_pct",
                    color="zone",
                    markers=True,
                    color_discrete_sequence=pal["palette"],
                    labels={
                        "reporting_month": "Reporting Month",
                        "incident_leakage_sla_pct": "Incident Leakage SLA %",
                        "zone": "Zone",
                    },
                )
                apply_blue_theme(
                    fig_inc_trend,
                    "[Incident Level] Monthly Leakage SLA (%) by Zone",
                    height=380,
                )
                fig_inc_trend.update_yaxes(range=[0, 105])
                st.plotly_chart(fig_inc_trend, width="stretch", theme=None)

        render_info_banner(
            "Analytical Limitation: Raw complaint registers do not record pipe age, water pressure, "
            "crew staffing, or repair material delays. Zone performance reflects observed complaint "
            "and timestamp patterns only."
        )
