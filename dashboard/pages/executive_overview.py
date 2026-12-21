"""Page 1: Executive Overview (5-Tab Complaint, Incident, Leakage, Regulatory & DQ Workspace)."""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st
from src.analytics.complaint_metrics import (
    get_category_distribution,
    get_complaint_kpis,
    get_filter_options,
    get_monthly_complaint_trend,
)
from src.analytics.incident_metrics import (
    get_incident_breakdown,
    get_incident_summary,
    get_leakage_incident_monthly_trend,
    get_leakage_incident_ranking,
    get_multi_complaint_incidents,
)
from src.analytics.quality_metrics import (
    get_data_quality_kpis,
    get_monthly_loading_history,
    get_rejection_breakdown,
)
from src.analytics.sla_metrics import (
    get_leakage_monthly_zone_trend,
    get_leakage_zone_ranking,
    get_sla_by_zone,
    get_sla_kpis,
)
from src.reporting.monthly_return import (
    compute_monthly_zone_breakdown,
    export_monthly_return_bundle,
    get_monthly_snapshot,
    get_monthly_zone_snapshot,
    list_filed_months,
)
from src.utils.config import Settings, get_settings

from dashboard.components import (
    DashboardFilters,
    apply_blue_theme,
    get_cached_bundle_bytes,
    get_theme_palette,
    render_active_filter_bar,
    render_info_banner,
    render_kpi_cards,
    run_cached_query,
)


def render(
    db_path: Path,
    filters: DashboardFilters,
    settings: Settings | None = None,
) -> None:
    """Render Executive Overview with 5 clearly separated analytical & verification tabs."""
    st.subheader("Executive Overview – Complaint & Incident Service Analytics")
    render_active_filter_bar(filters)
    q = filters.as_query_kwargs()
    pal = get_theme_palette()
    cfg = settings or get_settings()

    comp_kpis = run_cached_query(get_complaint_kpis, db_path=db_path, **q)
    sla_kpis = run_cached_query(get_sla_kpis, db_path=db_path, **q)
    inc_kpis = run_cached_query(get_incident_summary, db_path=db_path, **q)

    render_info_banner(
        "Confirmed Client SLA Rules: Resolution clock stops at RESOLVED (CLOSE_DT - 3 days before "
        "2026-04-01; RESOLVED_DT from 2026-04-01 without CLOSE_DT fallback). Historical Leakage SLA: "
        "48h working (< 2026-04-01) -> 24h working (>= 2026-04-01). Incidents resolve at >= 90% "
        "complaint threshold."
    )

    render_kpi_cards(
        [
            {
                "label": "Complaint Level: Validated",
                "value": f"{comp_kpis['total_complaints']:,}",
                "sub": f"{comp_kpis['multi_channel_complaints']:,} multi-channel deduped",
            },
            {
                "label": "Complaint Level: Resolved",
                "value": f"{comp_kpis['resolved_complaints']:,}",
                "sub": f"{sla_kpis['late_resolved_count']:,} late | {comp_kpis['open_complaints']:,} pending",
            },
            {
                "label": "Complaint Level: SLA %",
                "value": f"{sla_kpis['sla_compliance_pct']:.1f}%",
                "sub": f"Median {sla_kpis['median_resolution_hours']:.1f}h | P90 {sla_kpis['p90_resolution_hours']:.1f}h",
                "tone": "alert" if sla_kpis["sla_compliance_pct"] < 75.0 else "ok",
            },
            {
                "label": "Incident Level: Total",
                "value": f"{inc_kpis['total_incidents']:,}",
                "sub": f"{inc_kpis['multi_complaint_incidents']:,} burst clusters (6h)",
            },
            {
                "label": "Incident Level: Resolved (>=90%)",
                "value": f"{inc_kpis['resolved_incidents']:,}",
                "sub": f"{inc_kpis['open_incidents']:,} open incidents",
            },
            {
                "label": "Incident Level: SLA %",
                "value": f"{inc_kpis['incident_sla_compliance_pct']:.1f}%",
                "sub": f"Median {inc_kpis['median_resolution_hours']:.1f}h | P90 {inc_kpis['p90_resolution_hours']:.1f}h",
            },
        ]
    )

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "TAB 1: Complaint Analytics",
            "TAB 2: Incident Analytics",
            "TAB 3: Leakage SLA Performance",
            "TAB 4: Regulatory Monthly Return",
            "TAB 5: Data Quality and Pipeline Verification",
        ]
    )

    with tab1:
        _render_complaint_tab(db_path, q, comp_kpis, sla_kpis, pal)

    with tab2:
        _render_incident_tab(db_path, q, inc_kpis, filters, pal)

    with tab3:
        _render_leakage_tab(db_path, q, pal)

    with tab4:
        _render_regulatory_tab(db_path, cfg)

    with tab5:
        _render_data_quality_tab(db_path, filters, pal)


def _render_complaint_tab(
    db_path: Path,
    q: dict[str, object],
    comp_kpis: dict[str, int],
    sla_kpis: dict[str, float | int | str | bool],
    pal: dict[str, object],
) -> None:
    st.markdown("#### Complaint-Level Analytics (Per Deduplicated Complaint)")
    if comp_kpis["total_complaints"] == 0:
        st.info("No complaints match the current filter selection.")
        return

    render_kpi_cards(
        [
            {
                "label": "Complaint Level: Registered",
                "value": f"{comp_kpis['registered_complaints']:,}",
            },
            {
                "label": "Complaint Level: Resolved",
                "value": f"{comp_kpis['resolved_complaints']:,}",
            },
            {"label": "Complaint Level: Pending", "value": f"{comp_kpis['open_complaints']:,}"},
            {"label": "Complaint Level: Within SLA", "value": f"{sla_kpis['within_sla_count']:,}"},
            {
                "label": "Complaint Level: Late",
                "value": f"{sla_kpis['late_resolved_count']:,}",
                "tone": "alert" if int(sla_kpis["late_resolved_count"]) > 0 else "",
            },
        ]
    )

    monthly_df = run_cached_query(get_monthly_complaint_trend, db_path=db_path, **q)
    cat_df = run_cached_query(get_category_distribution, db_path=db_path, **q)
    zone_df = run_cached_query(get_sla_by_zone, db_path=db_path, **q)

    col1, col2 = st.columns(2)
    with col1:
        fig_trend = go.Figure()
        fig_trend.add_trace(
            go.Scatter(
                x=monthly_df["reporting_month"],
                y=monthly_df["registered"],
                mode="lines+markers",
                name="Registered (Complaints)",
                line=dict(color=pal["navy"], width=3),
            )
        )
        fig_trend.add_trace(
            go.Scatter(
                x=monthly_df["reporting_month"],
                y=monthly_df["resolved"],
                mode="lines+markers",
                name="Resolved (Complaints)",
                line=dict(color=pal["accent"], width=2, dash="dot"),
            )
        )
        apply_blue_theme(fig_trend, "[Complaint Level] Monthly Volume Trend")
        fig_trend.update_xaxes(title_text="Reporting Month")
        fig_trend.update_yaxes(title_text="Complaints")
        st.plotly_chart(fig_trend, width="stretch", theme=None)

    with col2:
        fig_res_pend = go.Figure()
        fig_res_pend.add_trace(
            go.Bar(
                x=monthly_df["reporting_month"],
                y=monthly_df["resolved"],
                name="Resolved",
                marker_color=pal["blue"],
            )
        )
        fig_res_pend.add_trace(
            go.Bar(
                x=monthly_df["reporting_month"],
                y=monthly_df["pending"],
                name="Pending",
                marker_color=pal["warn"],
            )
        )
        fig_res_pend.update_layout(barmode="stack")
        apply_blue_theme(fig_res_pend, "[Complaint Level] Resolved vs Pending by Month")
        fig_res_pend.update_xaxes(title_text="Reporting Month")
        fig_res_pend.update_yaxes(title_text="Complaints")
        st.plotly_chart(fig_res_pend, width="stretch", theme=None)

    col3, col4 = st.columns(2)
    with col3:
        fig_cat = px.bar(
            cat_df,
            x="total_complaints",
            y="category",
            orientation="h",
            text="share_pct",
            color="category",
            color_discrete_sequence=pal["palette"],
            labels={"total_complaints": "Complaints", "category": "Category"},
        )
        fig_cat.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        fig_cat.update_layout(yaxis=dict(categoryorder="total ascending"))
        apply_blue_theme(fig_cat, "[Complaint Level] Category Distribution", show_legend=False)
        st.plotly_chart(fig_cat, width="stretch", theme=None)

    with col4:
        fig_zone = px.bar(
            zone_df.sort_values("sla_compliance_pct", ascending=True),
            x="sla_compliance_pct",
            y="zone",
            orientation="h",
            text="sla_compliance_pct",
            color="sla_compliance_pct",
            color_continuous_scale=pal["heat_scale"],
            labels={"sla_compliance_pct": "SLA Compliance (%)", "zone": "Zone"},
        )
        fig_zone.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        apply_blue_theme(
            fig_zone, "[Complaint Level] Zone-Wise SLA Compliance (%)", show_legend=False
        )
        fig_zone.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_zone, width="stretch", theme=None)


def _render_incident_tab(
    db_path: Path,
    q: dict[str, object],
    inc_kpis: dict[str, int | float],
    filters: DashboardFilters,
    pal: dict[str, object],
) -> None:
    st.markdown("#### Incident-Level Analytics (6-Hour Window, >= 90% Resolution Threshold)")
    if inc_kpis["total_incidents"] == 0:
        st.info("No incidents match the current filter selection.")
        return

    render_kpi_cards(
        [
            {"label": "Incident Level: Total", "value": f"{inc_kpis['total_incidents']:,}"},
            {"label": "Incident Level: Resolved", "value": f"{inc_kpis['resolved_incidents']:,}"},
            {"label": "Incident Level: Open (<90%)", "value": f"{inc_kpis['open_incidents']:,}"},
            {
                "label": "Incident Level: Within SLA",
                "value": f"{inc_kpis['within_sla_incidents']:,}",
            },
            {
                "label": "Incident Level: Late",
                "value": f"{inc_kpis['late_incidents']:,}",
                "tone": "alert" if int(inc_kpis["late_incidents"]) > 0 else "",
            },
        ]
    )

    monthly_inc = run_cached_query(
        get_incident_breakdown, db_path=db_path, group_by="reporting_month", **q
    )
    zone_col = "zone_group" if filters.use_zone_group else "zone_name"
    zone_inc = run_cached_query(get_incident_breakdown, db_path=db_path, group_by=zone_col, **q)

    ic1, ic2 = st.columns(2)
    with ic1:
        fig_im = go.Figure()
        fig_im.add_trace(
            go.Bar(
                x=monthly_inc["group_key"],
                y=monthly_inc["total_incidents"],
                name="Total Incidents",
                marker_color=pal["navy"],
            )
        )
        fig_im.add_trace(
            go.Scatter(
                x=monthly_inc["group_key"],
                y=monthly_inc["multi_complaint_incidents"],
                name="Burst Clusters (>=2)",
                mode="lines+markers",
                line=dict(color=pal["accent"], width=2.5),
            )
        )
        apply_blue_theme(fig_im, "[Incident Level] Monthly Incident Trends")
        fig_im.update_xaxes(title_text="Reporting Month")
        fig_im.update_yaxes(title_text="Incidents")
        st.plotly_chart(fig_im, width="stretch", theme=None)

    with ic2:
        fig_iz = px.bar(
            zone_inc.sort_values("sla_compliance_pct", ascending=True),
            x="sla_compliance_pct",
            y="group_key",
            orientation="h",
            text="sla_compliance_pct",
            color="sla_compliance_pct",
            color_continuous_scale=pal["heat_scale"],
            labels={"sla_compliance_pct": "Incident SLA (%)", "group_key": "Zone"},
        )
        fig_iz.update_traces(texttemplate="%{text:.1f}%", textposition="outside")
        apply_blue_theme(
            fig_iz,
            "[Incident Level] Zone-Wise Incident SLA Compliance (%)",
            show_legend=False,
        )
        fig_iz.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_iz, width="stretch", theme=None)

    burst_df = run_cached_query(
        get_multi_complaint_incidents, db_path=db_path, limit=25, min_complaints=2, **q
    )
    if not burst_df.empty:
        st.markdown(
            "##### [Incident Level] Largest Multi-Complaint Clusters (>= 90% Threshold Audit)"
        )
        st.dataframe(burst_df, width="stretch", hide_index=True)


def _render_leakage_tab(
    db_path: Path,
    q: dict[str, object],
    pal: dict[str, object],
) -> None:
    st.markdown("#### Historical Leakage SLA Performance (48h Pre-Apr 2026 vs 24h Apr 2026+)")
    render_info_banner(
        "Historical Leakage SLA Policy: Leakage complaints registered before 2026-04-01 are "
        "evaluated against a 48-hour working clock; complaints registered from 2026-04-01 onwards "
        "are evaluated against a 24-hour working clock (Mon–Sat 10:00–17:30)."
    )

    leak_comp = run_cached_query(get_leakage_zone_ranking, db_path=db_path, **q)
    leak_inc = run_cached_query(get_leakage_incident_ranking, db_path=db_path, **q)
    leak_trend = run_cached_query(get_leakage_monthly_zone_trend, db_path=db_path, **q)
    leak_inc_trend = run_cached_query(get_leakage_incident_monthly_trend, db_path=db_path, **q)

    if leak_comp.empty:
        st.info("No leakage complaints match the current filter selection.")
        return

    lc1, lc2 = st.columns(2)
    with lc1:
        fig_lc = px.bar(
            leak_comp.sort_values("late_repairs", ascending=True),
            x="late_repairs",
            y="zone",
            orientation="h",
            text="late_repairs",
            color="leakage_sla_pct",
            color_continuous_scale=pal["heat_scale"],
            labels={
                "late_repairs": "Late Leakage Complaints",
                "zone": "Zone",
                "leakage_sla_pct": "Leakage SLA %",
            },
        )
        fig_lc.update_traces(texttemplate="%{text:,}", textposition="outside")
        apply_blue_theme(
            fig_lc,
            "[Complaint Level] Late Leakage Repairs by Zone",
            height=420,
            show_legend=False,
        )
        fig_lc.update_layout(coloraxis_showscale=False)
        st.plotly_chart(fig_lc, width="stretch", theme=None)

    with lc2:
        if not leak_inc.empty:
            fig_li = px.bar(
                leak_inc.sort_values("late_leakage_incidents", ascending=True),
                x="late_leakage_incidents",
                y="zone",
                orientation="h",
                text="late_leakage_incidents",
                color="incident_leakage_sla_pct",
                color_continuous_scale=pal["heat_scale"],
                labels={
                    "late_leakage_incidents": "Late Leakage Incidents",
                    "zone": "Zone",
                    "incident_leakage_sla_pct": "Incident SLA %",
                },
            )
            fig_li.update_traces(texttemplate="%{text:,}", textposition="outside")
            apply_blue_theme(
                fig_li,
                "[Incident Level] Late Leakage Incidents by Zone (90% Rule)",
                height=420,
                show_legend=False,
            )
            fig_li.update_layout(coloraxis_showscale=False)
            st.plotly_chart(fig_li, width="stretch", theme=None)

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
    overall_leak["sla_regime"] = overall_leak["reporting_month"].apply(
        lambda m: "48h Working SLA" if str(m) < "2026-04" else "24h Working SLA"
    )

    overall_inc_leak = (
        leak_inc_trend.groupby("reporting_month", as_index=False)
        .agg(resolved_incidents=("resolved_incidents", "sum"), late_incidents=("late_incidents", "sum"))
        .sort_values("reporting_month")
    )
    overall_inc_leak["within_sla"] = (
        overall_inc_leak["resolved_incidents"] - overall_inc_leak["late_incidents"]
    )
    overall_inc_leak["incident_leakage_sla_pct"] = (
        100.0
        * overall_inc_leak["within_sla"]
        / overall_inc_leak["resolved_incidents"].replace(0, float("nan"))
    ).round(1)
    overall_inc_leak["sla_regime"] = overall_inc_leak["reporting_month"].apply(
        lambda m: "48h Working SLA" if str(m) < "2026-04" else "24h Working SLA"
    )

    if len(overall_leak) > 1 or len(overall_inc_leak) > 1:
        mt1, mt2 = st.columns(2)
        with mt1:
            if len(overall_leak) > 1:
                fig_lt = px.line(
                    overall_leak,
                    x="reporting_month",
                    y="leakage_sla_pct",
                    color="sla_regime",
                    markers=True,
                    color_discrete_sequence=[pal["teal"], pal["navy"]],
                    labels={
                        "reporting_month": "Reporting Month",
                        "leakage_sla_pct": "Leakage SLA %",
                        "sla_regime": "SLA Regime",
                    },
                )
                apply_blue_theme(
                    fig_lt,
                    "[Complaint Level] Monthly Leakage SLA Trend (48h -> 24h)",
                    height=320,
                )
                fig_lt.update_yaxes(range=[0, 105])
                st.plotly_chart(fig_lt, width="stretch", theme=None)
        with mt2:
            if len(overall_inc_leak) > 1:
                fig_ilt = px.line(
                    overall_inc_leak,
                    x="reporting_month",
                    y="incident_leakage_sla_pct",
                    color="sla_regime",
                    markers=True,
                    color_discrete_sequence=[pal["teal"], pal["navy"]],
                    labels={
                        "reporting_month": "Reporting Month",
                        "incident_leakage_sla_pct": "Incident SLA %",
                        "sla_regime": "SLA Regime",
                    },
                )
                apply_blue_theme(
                    fig_ilt,
                    "[Incident Level] Monthly Leakage SLA Trend (48h -> 24h)",
                    height=320,
                )
                fig_ilt.update_yaxes(range=[0, 105])
                st.plotly_chart(fig_ilt, width="stretch", theme=None)

    tc1, tc2 = st.columns(2)
    with tc1:
        st.markdown("##### [Complaint Level] Recalculated Zone Leakage Ranking")
        st.dataframe(leak_comp, width="stretch", hide_index=True)
    with tc2:
        st.markdown("##### [Incident Level] Recalculated Zone Leakage Ranking")
        st.dataframe(leak_inc, width="stretch", hide_index=True)


def _render_regulatory_tab(db_path: Path, cfg: Settings) -> None:
    st.markdown("#### Regulatory Monthly Return (Complaint Level – Immutable Snapshot)")
    render_info_banner(
        "Immutable Snapshot Guarantee (BRD R23): Regulatory returns are strictly complaint-based "
        "and never mixed with incident counts. Filed months are never restated by later loads."
    )
    filed_summary = run_cached_query(list_filed_months, db_path=db_path)
    if filed_summary.empty:
        st.info("No filed regulatory snapshots found in DuckDB.")
        return

    months = filed_summary["reporting_month"].tolist()
    selected_month = st.selectbox(
        "Select Filed Reporting Month",
        options=months,
        index=len(months) - 1,
        key="cp_exec_reg_month",
    )
    snap_df = run_cached_query(
        get_monthly_snapshot, db_path=db_path, reporting_month=selected_month
    )
    zone_df = run_cached_query(
        get_monthly_zone_snapshot, db_path=db_path, reporting_month=selected_month
    )
    if zone_df.empty:
        zone_df = run_cached_query(
            compute_monthly_zone_breakdown, db_path=db_path, reporting_month=selected_month
        )
    st.dataframe(snap_df, width="stretch", hide_index=True)

    bundle = get_cached_bundle_bytes(
        "exec_monthly_return",
        selected_month,
        db_path=db_path,
        reports_dir=cfg.reports_dir,
        exporter=lambda: export_monthly_return_bundle(selected_month, settings=cfg),
    )
    d1, d2 = st.columns(2)
    with d1:
        st.download_button(
            "Download Return CSV",
            data=bundle["csv"][1],
            file_name=bundle["csv"][0],
            mime="text/csv",
            key="cp_exec_reg_csv",
        )
    with d2:
        st.download_button(
            "Download Return PDF",
            data=bundle["pdf"][1],
            file_name=bundle["pdf"][0],
            mime="application/pdf",
            key="cp_exec_reg_pdf",
        )
    if not zone_df.empty:
        st.markdown(f"##### [Complaint Level] Zone Breakdown – {selected_month}")
        st.dataframe(zone_df, width="stretch", hide_index=True)


def _render_data_quality_tab(
    db_path: Path,
    filters: DashboardFilters,
    pal: dict[str, object],
) -> None:
    st.markdown("#### Data Quality & Pipeline Verification")
    available_months = run_cached_query(get_filter_options, db_path=db_path)["reporting_months"]
    active_months = [m for m in (filters.reporting_months or []) if m in available_months] or None
    dq = run_cached_query(get_data_quality_kpis, db_path=db_path, reporting_months=active_months)
    rej_df = run_cached_query(
        get_rejection_breakdown, db_path=db_path, reporting_months=active_months
    )
    hist_df = run_cached_query(
        get_monthly_loading_history, db_path=db_path, reporting_months=active_months
    )

    reconciled = dq["total_rows_read"] == (dq["total_rows_loaded"] + dq["total_rows_rejected"])
    render_info_banner(
        f"Reconciliation Check (`rows_read == rows_loaded + rows_rejected`): "
        f"{dq['total_rows_read']:,} == {dq['total_rows_loaded']:,} + "
        f"{dq['total_rows_rejected']:,} ({'PASS' if reconciled else 'MISMATCH'}). "
        f"Reconstructed RESOLVED < REG_DT audit anomalies flagged: "
        f"{dq['resolved_before_reg_anomalies']:,}."
    )

    dc1, dc2 = st.columns(2)
    with dc1:
        if not rej_df.empty:
            fig_rej = px.bar(
                rej_df,
                x="rejected_rows",
                y="reason_code",
                orientation="h",
                text="rejected_rows",
                color="reason_code",
                color_discrete_sequence=pal["palette"],
                labels={"rejected_rows": "Rows Set Aside", "reason_code": "Reason Code"},
            )
            fig_rej.update_traces(texttemplate="%{text:,}", textposition="outside")
            fig_rej.update_layout(yaxis=dict(categoryorder="total ascending"))
            apply_blue_theme(
                fig_rej, "Quarantined / Excluded Rows by Reason Code", show_legend=False
            )
            st.plotly_chart(fig_rej, width="stretch", theme=None)
    with dc2:
        if not hist_df.empty:
            st.markdown("##### Ingestion Run History & Reconciliation")
            st.dataframe(hist_df, width="stretch", hide_index=True)
