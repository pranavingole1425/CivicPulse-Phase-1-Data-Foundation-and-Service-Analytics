"""CivicPulse Streamlit Dashboard Placeholder (Week 1 Setup).

The full interactive analytics dashboard will be implemented in a later milestone
by Member 4 (Dashboard and Reporting). This placeholder verifies the Streamlit
entrypoint and configuration loading.
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.config import get_settings  # noqa: E402


def main() -> None:
    """Render the Week 1 placeholder page."""
    settings = get_settings()
    st.set_page_config(page_title="CivicPulse – KJSL Analytics", layout="wide")
    st.title("CivicPulse – Kshipra Jal Seva Limited (KJSL), Ujjain")
    st.info(
        "Week 1 Repository & Environment Setup complete. "
        "Analytical tables, KPIs, and dashboard views are planned for upcoming milestones."
    )
    st.caption(f"Environment: `{settings.app_env}` | DuckDB path: `{settings.duckdb_path}`")


if __name__ == "__main__":
    main()
