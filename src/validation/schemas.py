"""Pandera schemas and documented normalization mappings for CivicPulse.

All normalization rules are explicit, deterministic, and traced to BRD v1.0
and empirical profiling of the 12 monthly KJSL complaint exports (Nov 2025 – Oct 2026).
"""

from __future__ import annotations

import pandera.pandas as pa
from pandera.typing import Series

REQUIRED_RAW_COLUMNS: tuple[str, ...] = (
    "COMP_NO",
    "REG_DT",
    "CLOSE_DT",
    "COMP_TYPE",
    "ZONE",
    "STATUS",
    "SOURCE",
    "CONSUMER",
    "MOBILE",
    "LOCALITY",
    "RESOLVED_DT",
)

CONTRACT_CATEGORIES: frozenset[str] = frozenset(
    {
        "LEAKAGE",
        "NO WATER",
        "LOW PRESSURE",
        "SEWER OVERFLOW",
        "CONTAMINATED WATER",
        "METER FAULT",
    }
)

VALID_STATUSES: frozenset[str] = frozenset({"OPEN", "IN PROGRESS", "RESOLVED", "CLOSED"})
RESOLVED_STATUSES: frozenset[str] = frozenset({"RESOLVED", "CLOSED"})
OPEN_STATUSES: frozenset[str] = frozenset({"OPEN", "IN PROGRESS"})

# Documented category alias mapping (case-insensitive stripped lookup)
CATEGORY_ALIASES: dict[str, str] = {
    "LEAKAGE": "LEAKAGE",
    "LEAKAGE.": "LEAKAGE",
    "LEAK": "LEAKAGE",
    "LEAKAGE - MAIN LINE": "LEAKAGE",
    "NO WATER": "NO WATER",
    "NO SUPPLY": "NO WATER",
    "NO WATER SUPPLY": "NO WATER",
    "LOW PRESSURE": "LOW PRESSURE",
    "LOW PR.": "LOW PRESSURE",
    "SEWER OVERFLOW": "SEWER OVERFLOW",
    "SEWERAGE OVERFLOW": "SEWER OVERFLOW",
    "CHAMBER OVERFLOW": "SEWER OVERFLOW",
    "CONTAMINATED WATER": "CONTAMINATED WATER",
    "METER FAULT": "METER FAULT",
    "BILLING": "BILLING",
    "TEST": "TEST",
    "TANKER REQUEST": "TANKER REQUEST",
}

# Documented zone normalization mapping (blank -> UNALLOCATED per BRD Rule 5)
ZONE_ALIASES: dict[str, str] = {
    "": "UNALLOCATED",
    "UNALLOCATED": "UNALLOCATED",
    "ZONE 1": "ZONE 1",
    "Z-01": "ZONE 1",
    "ZONE-1": "ZONE 1",
    "ZONE 2": "ZONE 2",
    "Z-02": "ZONE 2",
    "ZONE-2": "ZONE 2",
    "ZONE 3": "ZONE 3",
    "Z-03": "ZONE 3",
    "ZONE-3": "ZONE 3",
    "ZONE 4": "ZONE 4",
    "Z-04": "ZONE 4",
    "ZONE-4": "ZONE 4",
    "ZONE 5": "ZONE 5",
    "Z-05": "ZONE 5",
    "ZONE-5": "ZONE 5",
    "ZONE 6": "ZONE 6",
    "Z-06": "ZONE 6",
    "ZONE-6": "ZONE 6",
    "ZONE 7": "ZONE 7",
    "Z-07": "ZONE 7",
    "ZONE-7": "ZONE 7",
    "ZONE 7A": "ZONE 7A",
    "ZONE 7B": "ZONE 7B",
    "ZONE 8": "ZONE 8",
    "Z-08": "ZONE 8",
    "ZONE-8": "ZONE 8",
    "ZONE 9": "ZONE 9",
    "Z-09": "ZONE 9",
    "ZONE-9": "ZONE 9",
    "ZONE 10": "ZONE 10",
    "Z-10": "ZONE 10",
    "ZONE-10": "ZONE 10",
    "ZONE 11": "ZONE 11",
    "Z-11": "ZONE 11",
    "ZONE-11": "ZONE 11",
    "ZONE 12": "ZONE 12",
    "Z-12": "ZONE 12",
    "ZONE-12": "ZONE 12",
}

LOCALITY_ALIASES: dict[str, str] = {
    "FREEGANJ": "Freeganj",
    "NANA KHEDA": "Nanakheda",
    "NANAKHEDA": "Nanakheda",
    "DASHERA MAIDAN": "Dashera Maidan",
    "INDORE ROAD": "Indore Road",
    "MAHAKAL MARG": "Mahakal Marg",
    "RISHI NAGAR": "Rishi Nagar",
    "DEWAS ROAD": "Dewas Road",
    "VASANT VIHAR": "Vasant Vihar",
}

REASON_CODE_DESCRIPTIONS: dict[str, str] = {
    "INVALID_STRUCTURE": "Missing required structural field (e.g. blank COMP_NO or SOURCE)",
    "TEST_RECORD": "Record marked COMP_TYPE=TEST (non-complaint test entry, BRD Rule 6)",
    "EXCLUDED_BILLING": "Billing dispute excluded from operational KPIs (BRD Sec 5.2 & Rule 4)",
    "EXCLUDED_TANKER_REQUEST": "Tanker request excluded pending client Open Point 5 decision",
    "INVALID_CATEGORY": "Unrecognized complaint category not in contract targets",
    "INVALID_STATUS": "Unrecognized complaint status value",
    "INVALID_DATE": "Missing or unparseable REG_DT, CLOSE_DT, or RESOLVED_DT timestamp",
    "CLOSE_BEFORE_OPEN": "Invalid date sequence (CLOSE_DT < REG_DT or mismatched status/closure)",
    "DUPLICATE_RECORD": "Duplicate COMP_NO occurrence (multi-channel or duplicate register entry)",
}

SUPPORTED_DT_FORMATS: tuple[str, ...] = (
    "%d-%m-%Y %H:%M",
    "%d/%m/%y %I:%M %p",
    "%Y-%m-%dT%H:%M:%S",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%d/%m/%Y %H:%M",
)


class TargetsSchema(pa.DataFrameModel):
    """Pandera schema for `KJSL_complaints_targets.csv`."""

    COMP_TYPE: Series[str] = pa.Field(isin=sorted(CONTRACT_CATEGORIES))
    TIME_ALLOWED_HRS: Series[int] = pa.Field(gt=0)
    CLOCK: Series[str] = pa.Field(isin=["WORKING", "24X7"])

    class Config:
        strict = False
        coerce = True


class ValidatedComplaintSchema(pa.DataFrameModel):
    """Pandera schema for cleaned, PII-free validated complaints."""

    comp_no: Series[str] = pa.Field(str_length={"min_value": 1})
    reporting_month: Series[str] = pa.Field(str_matches=r"^\d{4}-\d{2}$")
    category: Series[str] = pa.Field(isin=sorted(CONTRACT_CATEGORIES | {"TANKER REQUEST"}))
    zone_name: Series[str] = pa.Field(str_length={"min_value": 1})
    zone_group: Series[str] = pa.Field(str_length={"min_value": 1})
    locality: Series[str] = pa.Field(str_length={"min_value": 1})
    status: Series[str] = pa.Field(isin=sorted(VALID_STATUSES))
    primary_source: Series[str] = pa.Field(str_length={"min_value": 1})
    channel_count: Series[int] = pa.Field(ge=1)
    is_tz_adjusted: Series[bool]
    has_resolved_before_reg_anomaly: Series[bool]

    class Config:
        strict = False
        coerce = True


def build_raw_structure_schema() -> pa.DataFrameSchema:
    """Return Pandera schema checking raw CSV column presence."""
    return pa.DataFrameSchema(
        columns={
            col: pa.Column(str, nullable=True, required=True, coerce=True)
            for col in REQUIRED_RAW_COLUMNS
        },
        strict=False,
    )
