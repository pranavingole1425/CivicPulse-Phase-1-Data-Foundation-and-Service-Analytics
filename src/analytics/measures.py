"""Single-definition repository module for CivicPulse's five core service measures.

Defines each core KPI exactly once as reusable DuckDB SQL expressions so every
analytics query, API endpoint, dashboard view, and verification check shares the
same authoritative definition:

1. **Volume** — total deduplicated complaints (or incidents) registered in scope.
2. **Median time to close** — 50th percentile elapsed SLA-clock hours across
   resolved items with a valid resolution duration.
3. **90th percentile time to close (P90)** — continuous 90th percentile elapsed
   SLA-clock hours across resolved items with a valid resolution duration.
4. **Open backlog** — count of items not yet resolved as of the snapshot timestamp.
5. **Share closed within the time allowed** — percentage of SLA-evaluated resolved
   items resolved within their applicable contract target (operational SLA %).

Note on Regulatory Cohort Return:
    The monthly regulator return (`src/reporting/monthly_return.py`) follows KJSL's
    filed cohort formula: `ROUND(100.0 * within_time / NULLIF(registered, 0), 0)`
    (whole integer, `registered` denominator including pending complaints), distinct
    from the operational resolved-only SLA % above.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from src.database.connection import duckdb_connection
from src.utils.config import get_settings


@dataclass(frozen=True)
class MeasureDefinition:
    """Authoritative metadata for one core CivicPulse service measure."""

    key: str
    label: str
    unit: str
    description: str
    complaint_level_rule: str
    incident_level_rule: str


CORE_MEASURES: dict[str, MeasureDefinition] = {
    "volume": MeasureDefinition(
        key="volume",
        label="Volume",
        unit="count",
        description="Total deduplicated service records registered in the selected scope.",
        complaint_level_rule="COUNT(*) over fact_complaints (BILLING, TEST, TANKER excluded).",
        incident_level_rule="COUNT(*) over fact_incidents (6-hour same-type/zone/locality groups).",
    ),
    "median_time_to_close": MeasureDefinition(
        key="median_time_to_close",
        label="Median Time to Close",
        unit="hours",
        description=(
            "50th percentile elapsed SLA-clock hours from REG_DT to resolved stop timestamp "
            "(CLOSE_DT - 3 days before 2026-04-01; RESOLVED_DT from 2026-04-01 onwards)."
        ),
        complaint_level_rule="ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL), 2).",
        incident_level_rule="ROUND(MEDIAN(duration_hours) FILTER (WHERE incident_status = 'RESOLVED' AND duration_hours IS NOT NULL), 2).",
    ),
    "p90_time_to_close": MeasureDefinition(
        key="p90_time_to_close",
        label="90th Percentile Time to Close (P90)",
        unit="hours",
        description="Continuous 90th percentile elapsed SLA-clock hours across resolved records.",
        complaint_level_rule="ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL), 2).",
        incident_level_rule="ROUND(QUANTILE_CONT(duration_hours, 0.90) FILTER (WHERE incident_status = 'RESOLVED' AND duration_hours IS NOT NULL), 2).",
    ),
    "open_backlog": MeasureDefinition(
        key="open_backlog",
        label="Open Backlog",
        unit="count",
        description="Count of records not yet resolved as of the warehouse snapshot timestamp.",
        complaint_level_rule="COUNT(*) FILTER (WHERE NOT is_resolved).",
        incident_level_rule="COUNT(*) FILTER (WHERE incident_status = 'OPEN').",
    ),
    "within_time_allowed_pct": MeasureDefinition(
        key="within_time_allowed_pct",
        label="Share Closed Within Time Allowed",
        unit="%",
        description=(
            "Operational SLA compliance percentage among resolved records evaluated against "
            "their registration-date target (LEAKAGE: 48h WORKING < 2026-04-01, 24h WORKING >= 2026-04-01)."
        ),
        complaint_level_rule=(
            "ROUND(100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE) / "
            "NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0), 1)."
        ),
        incident_level_rule=(
            "ROUND(100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE) / "
            "NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0), 1)."
        ),
    ),
}


def _qualify(column: str, table_alias: str = "") -> str:
    """Prefix a column name with `table_alias.` when provided."""
    return f"{table_alias}.{column}" if table_alias else column


def _and_filter(base: str, extra_filter: str | None) -> str:
    """Join a base SQL predicate with an optional extra filter predicate."""
    if extra_filter:
        return f"({extra_filter}) AND ({base})"
    return base


def _complaint_resolved_pred(table_alias: str = "") -> str:
    return _qualify("is_resolved", table_alias)


def _incident_resolved_pred(table_alias: str = "") -> str:
    return f"{_qualify('incident_status', table_alias)} = 'RESOLVED'"


def volume_sql(
    table_alias: str = "",
    *,
    extra_filter: str | None = None,
    cast_int: bool = False,
) -> str:
    """Measure 1 (Volume): canonical SQL expression for record count."""
    _ = table_alias  # COUNT(*) ignores alias; retained for uniform builder signature
    expr = f"COUNT(*) FILTER (WHERE {extra_filter})" if extra_filter else "COUNT(*)"
    return f"{expr}::INTEGER" if cast_int else expr


def median_time_to_close_sql(
    table_alias: str = "",
    *,
    level: Literal["complaint", "incident"] = "complaint",
    decimals: int = 2,
) -> str:
    """Measure 2 (Median time to close): canonical SQL expression in SLA-clock hours."""
    if level == "incident":
        dur_col = _qualify("duration_hours", table_alias)
        resolved_pred = _incident_resolved_pred(table_alias)
    else:
        dur_col = _qualify("sla_resolution_hours", table_alias)
        resolved_pred = _complaint_resolved_pred(table_alias)
    return f"ROUND(MEDIAN({dur_col}) FILTER (WHERE {resolved_pred} AND {dur_col} IS NOT NULL), {decimals})"


def p90_time_to_close_sql(
    table_alias: str = "",
    *,
    level: Literal["complaint", "incident"] = "complaint",
    decimals: int = 2,
) -> str:
    """Measure 3 (90th percentile time to close): canonical SQL expression in SLA-clock hours."""
    if level == "incident":
        dur_col = _qualify("duration_hours", table_alias)
        resolved_pred = _incident_resolved_pred(table_alias)
    else:
        dur_col = _qualify("sla_resolution_hours", table_alias)
        resolved_pred = _complaint_resolved_pred(table_alias)
    return (
        f"ROUND(QUANTILE_CONT({dur_col}, 0.90) "
        f"FILTER (WHERE {resolved_pred} AND {dur_col} IS NOT NULL), {decimals})"
    )


def open_backlog_sql(
    table_alias: str = "",
    *,
    level: Literal["complaint", "incident"] = "complaint",
    extra_filter: str | None = None,
    cast_int: bool = False,
    resolved_col: str | None = None,
) -> str:
    """Measure 4 (Open backlog): canonical SQL expression for unresolved records."""
    if resolved_col is not None:
        open_pred = f"NOT {_qualify(resolved_col, table_alias)}"
    elif level == "incident":
        open_pred = f"{_qualify('incident_status', table_alias)} = 'OPEN'"
    else:
        open_pred = f"NOT {_qualify('is_resolved', table_alias)}"
    pred = _and_filter(open_pred, extra_filter)
    expr = f"COUNT(*) FILTER (WHERE {pred})"
    return f"{expr}::INTEGER" if cast_int else expr


def within_time_allowed_pct_sql(
    table_alias: str = "",
    *,
    level: Literal["complaint", "incident"] = "complaint",
    extra_filter: str | None = None,
    late_instead: bool = False,
    decimals: int = 1,
    cohort_resolved_col: str | None = None,
) -> str:
    """Measure 5 (Share closed within time allowed): canonical SLA % SQL expression.

    When `late_instead=True`, computes the exact complement (late share among
    SLA-evaluated resolved records).
    When `cohort_resolved_col` is provided (for KJSL's filed Monthly Regulator
    Return), evaluates `cohort_resolved_col AND is_within_sla IS TRUE` over the
    registered cohort denominator `COUNT(*)` rounded as an integer when
    `decimals=0`.
    """
    if cohort_resolved_col is not None:
        within_col = _qualify("is_within_sla", table_alias)
        num_pred = _and_filter(f"{cohort_resolved_col} AND {within_col} IS TRUE", extra_filter)
        den_expr = f"COUNT(*) FILTER (WHERE {extra_filter})" if extra_filter else "COUNT(*)"
        pct = f"ROUND(100.0 * COUNT(*) FILTER (WHERE {num_pred}) / NULLIF({den_expr}, 0), {decimals})"
        return f"COALESCE({pct}::INTEGER, 0)" if decimals == 0 else pct

    outcome_col = _qualify("is_late" if late_instead else "is_within_sla", table_alias)
    within_col = _qualify("is_within_sla", table_alias)
    if level == "incident":
        evaluated_pred = f"{within_col} IS NOT NULL"
    else:
        evaluated_pred = f"{_complaint_resolved_pred(table_alias)} AND {within_col} IS NOT NULL"

    num_pred = _and_filter(f"{outcome_col} IS TRUE", extra_filter)
    den_pred = _and_filter(evaluated_pred, extra_filter)
    return (
        f"ROUND(100.0 * COUNT(*) FILTER (WHERE {num_pred}) "
        f"/ NULLIF(COUNT(*) FILTER (WHERE {den_pred}), 0), {decimals})"
    )


def get_core_measures(
    *,
    level: Literal["complaint", "incident"] = "complaint",
    db_path: Path | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    categories: list[str] | None = None,
    zones: list[str] | None = None,
    reporting_months: list[str] | None = None,
    use_zone_group: bool = False,
) -> dict[str, Any]:
    """Return all five canonical service measures in a single dictionary."""
    target = db_path or get_settings().duckdb_path
    zone_col = "zone_group" if use_zone_group else "zone_name"
    date_col = "CAST(first_reg_dt AS DATE)" if level == "incident" else "reg_date"
    table_name = "fact_incidents" if level == "incident" else "fact_complaints"

    clauses: list[str] = ["1 = 1"]
    params: list[Any] = []
    if start_date:
        clauses.append(f"{date_col} >= CAST(? AS DATE)")
        params.append(start_date)
    if end_date:
        clauses.append(f"{date_col} <= CAST(? AS DATE)")
        params.append(end_date)
    if categories:
        clauses.append(f"category IN ({', '.join(['?'] * len(categories))})")
        params.extend(categories)
    if zones:
        clauses.append(f"{zone_col} IN ({', '.join(['?'] * len(zones))})")
        params.extend(zones)
    if reporting_months:
        clauses.append(f"reporting_month IN ({', '.join(['?'] * len(reporting_months))})")
        params.extend(reporting_months)

    where_sql = " AND ".join(clauses)
    sql = f"""
        SELECT
            {volume_sql(cast_int=True)} AS volume,
            {median_time_to_close_sql(level=level)} AS median_time_to_close_hours,
            {p90_time_to_close_sql(level=level)} AS p90_time_to_close_hours,
            {open_backlog_sql(level=level, cast_int=True)} AS open_backlog,
            {within_time_allowed_pct_sql(level=level)} AS within_time_allowed_pct
        FROM {table_name}
        WHERE {where_sql}
    """
    with duckdb_connection(db_path=target, read_only=True) as conn:
        row = conn.execute(sql, params).fetchone()

    return {
        "level": level,
        "volume": int(row[0] or 0),
        "median_time_to_close_hours": float(row[1] or 0.0),
        "p90_time_to_close_hours": float(row[2] or 0.0),
        "open_backlog": int(row[3] or 0),
        "within_time_allowed_pct": float(row[4] or 0.0),
    }
