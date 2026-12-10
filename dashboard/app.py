"""CivicPulse – Water & Sewer Service Analytics (Streamlit Dashboard).

Client: Kshipra Jal Seva Limited | Ujjain
All metrics are served directly from the DuckDB warehouse via `src.analytics`
and `src.reporting` without any hardcoded figures or PII exposure.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.config import get_settings  # noqa: E402

from dashboard.components import (  # noqa: E402
    inject_dashboard_styles,
    is_warehouse_ready,
    render_app_header,
    render_sidebar_filters,
)
from dashboard.pages import (  # noqa: E402
    backlog_management,
    complaint_analysis,
    data_quality,
    executive_overview,
    incident_analysis,
    mobile_zone_view,
    regulatory_reports,
    sla_performance,
    zone_performance,
)


def main() -> None:
    """Configure Streamlit and render the selected CivicPulse analytics page."""
    st.set_page_config(
        page_title="CivicPulse – Water & Sewer Service Analytics",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    inject_dashboard_styles()

    settings = get_settings()
    db_path = settings.duckdb_path

    ready, err_msg = is_warehouse_ready(db_path)
    if not ready:
        render_app_header("Warehouse Initialization Required")
        st.error(err_msg)
        st.code("python run_pipeline.py --all", language="bash")
        return

    selected_page, filters, options = render_sidebar_filters(db_path=db_path)
    render_app_header(selected_page)

    if selected_page == "1. Executive Overview":
        executive_overview.render(db_path=db_path, filters=filters, settings=settings)
    elif selected_page == "2. Zone Performance":
        zone_performance.render(db_path=db_path, filters=filters)
    elif selected_page == "3. Complaint Analysis":
        complaint_analysis.render(db_path=db_path, filters=filters)
    elif selected_page == "4. SLA Performance":
        sla_performance.render(db_path=db_path, filters=filters)
    elif selected_page == "5. Backlog Management":
        backlog_management.render(db_path=db_path, filters=filters)
    elif selected_page == "6. Incident Analysis":
        incident_analysis.render(db_path=db_path, filters=filters)
    elif selected_page == "7. Regulatory Reports":
        regulatory_reports.render(db_path=db_path, settings=settings, filters=filters)
    elif selected_page == "8. Data Quality":
        data_quality.render(db_path=db_path, filters=filters)
    elif selected_page == "Mobile Zone Engineer View":
        mobile_zone_view.render(
            db_path=db_path,
            zones=options.get("zones", []),
            filters=filters,
        )


if __name__ == "__main__":
    main()
