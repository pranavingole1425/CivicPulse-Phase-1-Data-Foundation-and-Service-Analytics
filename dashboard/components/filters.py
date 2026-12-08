"""Sidebar navigation, filter state, and warehouse readiness helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import streamlit as st
from src.analytics.complaint_metrics import get_filter_options
from src.database.connection import duckdb_connection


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


def render_sidebar_filters(db_path: Path) -> tuple[str, DashboardFilters, dict[str, Any]]:
    """Render sidebar navigation and interactive filters.

    Returns:
        `(selected_page, filters, raw_options)`
    """
    options = get_filter_options(db_path=db_path)
    min_d = options["min_date"]
    max_d = options["max_date"]
    if hasattr(min_d, "date"):
        min_d = min_d.date()
    if hasattr(max_d, "date"):
        max_d = max_d.date()

    all_pages = [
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

    # Allow deep-linking to Mobile Zone Engineer View via ?mobile=1
    query_params = st.query_params
    default_index = 0
    if str(query_params.get("mobile", "")).lower() in {"1", "true", "yes"}:
        default_index = all_pages.index("Mobile Zone Engineer View")

    with st.sidebar:
        st.markdown("### Navigation")
        selected_page = st.radio(
            "Select View",
            options=all_pages,
            index=default_index,
            label_visibility="collapsed",
        )

        st.divider()
        st.markdown("### Global Filters")
        st.caption(
            "Filters apply dynamically to analytics pages. Filed regulatory snapshots remain immutable."
        )

        if isinstance(min_d, date) and isinstance(max_d, date):
            date_range = st.date_input(
                "Registration Date Range",
                value=(min_d, max_d),
                min_value=min_d,
                max_value=max_d,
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
            default=[],
            placeholder="All 12 months",
        )
        selected_categories = st.multiselect(
            "Complaint Category",
            options=options["categories"],
            default=[],
            placeholder="All categories",
        )
        selected_zones = st.multiselect(
            "Zone",
            options=options["zones"],
            default=[],
            placeholder="All zones",
        )
        use_zone_group = st.checkbox(
            "Roll up Zone 7A & 7B into Zone 7",
            value=False,
            help="Open Point 4 (DEC-04): Toggle sub-zone rollup for Zone 7.",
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
