"""Mobile-first Zone Engineer Overdue Complaint View.

Prioritises a single selected zone's oldest overdue complaints BEFORE any summary
or charts, and never displays other zones' records in the restricted view.
"""

from __future__ import annotations

from pathlib import Path

import plotly.express as px
import streamlit as st
from src.analytics.backlog_metrics import (
    get_ageing_breakdown,
    get_backlog_kpis,
    get_overdue_complaints,
)
from src.analytics.complaint_metrics import get_complaint_kpis

from dashboard.components import (
    DashboardFilters,
    apply_blue_theme,
    get_theme_palette,
    render_info_banner,
    render_kpi_cards,
    run_cached_query,
)


def render(db_path: Path, zones: list[str], filters: DashboardFilters) -> None:
    """Render mobile-friendly zone-restricted overdue view (overdue list first)."""
    st.subheader("Mobile Zone Engineer View")
    pal = get_theme_palette()

    render_info_banner(
        "Operational View Filter Notice: This mobile view restricts all tables and charts to the "
        "single zone selected below so engineers see only their assigned zone. It is a UI view "
        "filter rather than authenticated role-based access control (RBAC)."
    )

    if not zones:
        st.warning("No zones available in the warehouse.")
        return

    qp_zone = st.query_params.get("zone")
    default_idx = zones.index(qp_zone) if qp_zone in zones else 0
    z_col1, z_col2, z_col3 = st.columns([2, 2, 2])
    with z_col1:
        selected_zone = st.selectbox(
            "Assigned Zone",
            options=zones,
            index=default_idx,
            key="cp_mobile_zone",
        )
    with z_col2:
        mobile_buckets = st.multiselect(
            "Ageing Bucket",
            options=["0-24h", "24-48h", "48-72h", "3-7d", ">7d"],
            default=[],
            placeholder="All buckets",
            key="cp_mobile_buckets",
        )
    with z_col3:
        mobile_search = st.text_input(
            "Search Locality / Complaint",
            value="",
            placeholder="Locality or ID",
            key="cp_mobile_search",
        )

    # Strictly scope all queries to the single selected zone (never expose other zones)
    scoped_zones = [selected_zone]
    start_date = filters.start_date
    end_date = filters.end_date
    categories = filters.categories
    reporting_months = filters.reporting_months
    use_zone_group = filters.use_zone_group

    # 1. OLDEST OVERDUE COMPLAINTS LIST FIRST (before KPIs or charts, for mobile field engineers)
    st.markdown(f"#### Overdue Complaints for {selected_zone} (Oldest First)")
    overdue_df = run_cached_query(
        get_overdue_complaints,
        db_path=db_path,
        zone_filter=selected_zone,
        limit=250,
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        reporting_months=reporting_months,
        use_zone_group=use_zone_group,
        ageing_buckets=mobile_buckets or None,
        search_text=mobile_search or None,
    )
    if overdue_df.empty:
        st.success(
            f"No overdue complaints in {selected_zone} for the current date/category filters."
        )
    else:
        display_df = overdue_df[
            [
                "comp_no",
                "category",
                "locality",
                "status",
                "reg_dt",
                "age_hours",
                "ageing_bucket",
            ]
        ]
        st.dataframe(
            display_df,
            width="stretch",
            hide_index=True,
            column_config={
                "comp_no": "Complaint No",
                "category": "Type",
                "locality": "Locality",
                "status": "Status",
                "reg_dt": "Registered",
                "age_hours": st.column_config.NumberColumn("Age (hrs)", format="%.1f"),
                "ageing_bucket": "Bucket",
            },
        )
        st.download_button(
            f"Download {selected_zone} Overdue CSV (Zero PII)",
            data=display_df.to_csv(index=False).encode("utf-8"),
            file_name=f"overdue_{selected_zone.lower().replace(' ', '_')}.csv",
            mime="text/csv",
        )

    # 2. Zone-scoped KPIs & chart AFTER the actionable overdue list
    comp_kpis = run_cached_query(
        get_complaint_kpis,
        db_path=db_path,
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        zones=scoped_zones,
        reporting_months=reporting_months,
        use_zone_group=use_zone_group,
    )
    backlog_kpis = run_cached_query(
        get_backlog_kpis,
        db_path=db_path,
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        zones=scoped_zones,
        reporting_months=reporting_months,
        use_zone_group=use_zone_group,
    )

    render_kpi_cards(
        [
            {"label": f"{selected_zone} Registered", "value": f"{comp_kpis['total_complaints']:,}"},
            {"label": "Pending", "value": f"{backlog_kpis['pending_complaints']:,}"},
            {
                "label": "Overdue",
                "value": f"{backlog_kpis['overdue_complaints']:,}",
                "tone": "alert" if backlog_kpis["overdue_complaints"] > 0 else "",
            },
            {"label": "Max Age", "value": f"{backlog_kpis['max_open_age_hours']:.1f} hrs"},
        ]
    )

    ageing_df = run_cached_query(
        get_ageing_breakdown,
        db_path=db_path,
        start_date=start_date,
        end_date=end_date,
        categories=categories,
        zones=scoped_zones,
        reporting_months=reporting_months,
        use_zone_group=use_zone_group,
    )
    if not ageing_df.empty:
        fig_age = px.bar(
            ageing_df,
            x="ageing_bucket",
            y="overdue_complaints",
            color="ageing_bucket",
            color_discrete_sequence=pal["palette"],
            labels={"ageing_bucket": "Ageing Bucket", "overdue_complaints": "Overdue Complaints"},
        )
        apply_blue_theme(
            fig_age,
            f"{selected_zone} – Overdue Complaints by Ageing Bucket",
            height=300,
            show_legend=False,
        )
        st.plotly_chart(fig_age, width="stretch", theme=None)
