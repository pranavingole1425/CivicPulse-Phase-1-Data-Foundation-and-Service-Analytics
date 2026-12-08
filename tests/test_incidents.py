"""Tests for 6-hour incident grouping and independent complaint vs incident counts."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest
from src.analytics.incident_metrics import assign_incidents


def _sample_complaints() -> pd.DataFrame:
    return pd.DataFrame(
        [
            # Group 1: Two LEAKAGE complaints in ZONE 1 / Freeganj within 2 hours
            {
                "comp_no": "KJ101",
                "reporting_month": "2026-04",
                "category": "LEAKAGE",
                "zone_name": "ZONE 1",
                "zone_group": "ZONE 1",
                "locality": "Freeganj",
                "reg_dt": datetime(2026, 4, 10, 9, 0),
                "sla_stop_dt": datetime(2026, 4, 10, 12, 0),
                "time_allowed_hrs": 24,
                "clock_type": "WORKING",
                "sla_resolution_hours": 2.0,
                "is_resolved": True,
                "is_within_sla": True,
                "is_overdue": False,
            },
            {
                "comp_no": "KJ102",
                "reporting_month": "2026-04",
                "category": "LEAKAGE",
                "zone_name": "ZONE 1",
                "zone_group": "ZONE 1",
                "locality": "Freeganj",
                "reg_dt": datetime(2026, 4, 10, 11, 0),
                "sla_stop_dt": None,
                "time_allowed_hrs": 24,
                "clock_type": "WORKING",
                "sla_resolution_hours": None,
                "is_resolved": False,
                "is_within_sla": None,
                "is_overdue": True,
            },
            # Group 2: Same key, 8 hours after first (> 6h window) -> separate incident
            {
                "comp_no": "KJ103",
                "reporting_month": "2026-04",
                "category": "LEAKAGE",
                "zone_name": "ZONE 1",
                "zone_group": "ZONE 1",
                "locality": "Freeganj",
                "reg_dt": datetime(2026, 4, 10, 17, 0),
                "sla_stop_dt": datetime(2026, 4, 11, 11, 0),
                "time_allowed_hrs": 24,
                "clock_type": "WORKING",
                "sla_resolution_hours": 2.0,
                "is_resolved": True,
                "is_within_sla": True,
                "is_overdue": False,
            },
        ]
    )


@pytest.mark.unit
def test_six_hour_incident_grouping_and_resolution_rules() -> None:
    """Verify 6-hour clustering, independent counts, and last_resolved vs first_resolved."""
    df_in = _sample_complaints()

    # Default rule: last_resolved -> mixed cluster (1 resolved, 1 open) stays OPEN
    comp_last, inc_last = assign_incidents(df_in, window_hours=6.0, resolution_rule="last_resolved")
    assert len(comp_last) == 3
    assert len(inc_last) == 2
    assert int(inc_last["complaint_count"].sum()) == 3

    burst_inc = inc_last[inc_last["complaint_count"] == 2].iloc[0]
    assert bool(burst_inc["is_burst_main"]) is True
    assert burst_inc["incident_status"] == "OPEN"
    assert bool(burst_inc["is_overdue"]) is True

    # Alternate Open Point 2 rule: first_resolved -> mixed cluster counts as RESOLVED
    _, inc_first = assign_incidents(df_in, window_hours=6.0, resolution_rule="first_resolved")
    burst_first = inc_first[inc_first["complaint_count"] == 2].iloc[0]
    assert burst_first["incident_status"] == "RESOLVED"
