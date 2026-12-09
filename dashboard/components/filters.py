"""Sidebar navigation, filter state, active-filter pills, and warehouse readiness helpers."""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st
from src.analytics.complaint_metrics import get_filter_options
from src.database.connection import duckdb_connection

ALL_PAGES: list[str] = [
    "1. Executive Overview",
    "2. Zone Performance",
    "3. Complaint Analysis",
    "4. SLA Performance",
    "5. Backlog Management",
    "6. Incident Analysis",
    "7. Regulatory Reports",
    "8. Data Quality",
    "Mobile Zone Engineer View",
]


@dataclass(frozen=True)
class DashboardFilters:
    """Active user filter selections applied across analytics pages."""

    start_date: str | None
    end_date: str | None
    categories: list[str] | None
    zones: list[str] | None
    reporting_months: list[str] | None
    use_zone_group: bool = False

    def as_query_kwargs(self) -> dict[str, Any]:
        """Return keyword arguments accepted by central `src.analytics.*` functions."""
        return {
            "start_date": self.start_date,
            "end_date": self.end_date,
            "categories": self.categories,
            "zones": self.zones,
            "reporting_months": self.reporting_months,
            "use_zone_group": self.use_zone_group,
        }


def is_warehouse_ready(db_path: Path) -> tuple[bool, str]:
    """Verify the DuckDB file exists and contains `fact_complaints`."""
    if not db_path.is_file():
        return (
            False,
            f"DuckDB warehouse not found at `{db_path}`. Run `python run_pipeline.py --all` first.",
        )
    try:
        with duckdb_connection(db_path=db_path, read_only=True) as conn:
            row = conn.execute("SELECT COUNT(*) FROM fact_complaints").fetchone()
            count = int(row[0] or 0) if row else 0
            if count == 0:
                return (
                    False,
                    "Warehouse table `fact_complaints` is empty. Run `python run_pipeline.py --all`.",
                )
    except Exception as exc:
        return False, f"Warehouse inspection failed: {exc}"
    return True, ""


def _map_zone_selection_for_rollup(
    selected_zones: list[str],
    available_zones: list[str],
    use_zone_group: bool,
) -> list[str]:
    """Keep zone selections consistent when toggling Zone 7A/7B rollup."""
    mapped: list[str] = []
    for z in selected_zones:
        if use_zone_group and z in {"ZONE 7A", "ZONE 7B"}:
            if "ZONE 7" in available_zones and "ZONE 7" not in mapped:
                mapped.append("ZONE 7")
        elif not use_zone_group and z == "ZONE 7":
            for sub in ("ZONE 7A", "ZONE 7B"):
                if sub in available_zones and sub not in mapped:
                    mapped.append(sub)
        elif z in available_zones and z not in mapped:
            mapped.append(z)
    return mapped


def render_sidebar_filters(db_path: Path) -> tuple[str, DashboardFilters, dict[str, Any]]:
    """Render sidebar navigation and interactive filters.

    Returns:
        `(selected_page, filters, raw_options)`
    """
    base_options = get_filter_options(db_path=db_path, use_zone_group=False)
    min_d = base_options["min_date"]
    max_d = base_options["max_date"]
    if hasattr(min_d, "date"):
        min_d = min_d.date()
    if hasattr(max_d, "date"):
        max_d = max_d.date()

    # Allow deep-linking to Mobile Zone Engineer View via ?mobile=1
    query_params = st.query_params
    default_index = 0
    if str(query_params.get("mobile", "")).lower() in {"1", "true", "yes"}:
        default_index = ALL_PAGES.index("Mobile Zone Engineer View")

    with st.sidebar:
        st.markdown("### Navigation")
        selected_page = st.radio(
            "Select View",
            options=ALL_PAGES,
            index=default_index,
            label_visibility="collapsed",
        )

        st.divider()
        hdr_col, btn_col = st.columns([3, 2])
        with hdr_col:
            st.markdown("### Global Filters")
        with btn_col:
            if st.button("Reset", key="cp_reset_filters", width="stretch"):
                if isinstance(min_d, date) and isinstance(max_d, date):
                    st.session_state["cp_date_range"] = (min_d, max_d)
                st.session_state["cp_months"] = []
                st.session_state["cp_categories"] = []
                st.session_state["cp_zones"] = []
                st.session_state["cp_zone_rollup"] = False
                st.rerun()

        st.caption(
            "Filters apply dynamically across analytics views. Filed regulatory snapshots remain immutable."
        )

        use_zone_group = st.checkbox(
            "Roll up Zone 7A & 7B into Zone 7",
            key="cp_zone_rollup",
            help="Open Point 4 (DEC-04): Toggle sub-zone rollup for Zone 7.",
        )

        options = (
            get_filter_options(db_path=db_path, use_zone_group=True)
            if use_zone_group
            else base_options
        )

        if isinstance(min_d, date) and isinstance(max_d, date):
            if "cp_date_range" not in st.session_state:
                st.session_state["cp_date_range"] = (min_d, max_d)
            date_range = st.date_input(
                "Registration Date Range",
                min_value=min_d,
                max_value=max_d,
                key="cp_date_range",
            )
            if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
                start_str = date_range[0].strftime("%Y-%m-%d")
                end_str = date_range[1].strftime("%Y-%m-%d")
            elif isinstance(date_range, (tuple, list)) and len(date_range) == 1:
                start_str = date_range[0].strftime("%Y-%m-%d")
                end_str = max_d.strftime("%Y-%m-%d")
            else:
                start_str = date_range.strftime("%Y-%m-%d")
                end_str = date_range.strftime("%Y-%m-%d")
        else:
            start_str = None
            end_str = None

        selected_months = st.multiselect(
            "Reporting Month(s)",
            options=options["reporting_months"],
            placeholder="All 12 months",
            key="cp_months",
        )
        selected_categories = st.multiselect(
            "Complaint Category",
            options=options["categories"],
            placeholder="All categories",
            key="cp_categories",
        )

        if "cp_zones" in st.session_state:
            st.session_state["cp_zones"] = _map_zone_selection_for_rollup(
                list(st.session_state["cp_zones"]),
                options["zones"],
                use_zone_group=use_zone_group,
            )
        selected_zones = st.multiselect(
            "Zone",
            options=options["zones"],
            placeholder="All zones",
            key="cp_zones",
        )

    filters = DashboardFilters(
        start_date=start_str,
        end_date=end_str,
        categories=selected_categories or None,
        zones=selected_zones or None,
        reporting_months=selected_months or None,
        use_zone_group=use_zone_group,
    )
    return selected_page, filters, options


def render_active_filter_bar(filters: DashboardFilters) -> None:
    """Render compact active filter summary pills at the top of an analytical page."""
    pills: list[str] = []
    if filters.start_date and filters.end_date:
        pills.append(f"Dates: {filters.start_date} to {filters.end_date}")
    if filters.reporting_months:
        pills.append(f"Months: {', '.join(filters.reporting_months)}")
    else:
        pills.append("Months: All")
    if filters.categories:
        pills.append(f"Categories: {', '.join(filters.categories)}")
    if filters.zones:
        pills.append(f"Zones: {', '.join(filters.zones)}")
    if filters.use_zone_group:
        pills.append("Zone 7A+7B Rollup: ON")

    pill_html = "".join(f'<span class="cp-pill">{html.escape(p)}</span>' for p in pills)
    st.markdown(f'<div class="cp-filter-pills">{pill_html}</div>', unsafe_allow_html=True)
