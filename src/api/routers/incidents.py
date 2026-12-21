"""6-hour multi-complaint incident clustering endpoints."""

from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from src.analytics.incident_metrics import (
    get_incident_ageing_breakdown,
    get_incident_backlog_kpis,
    get_incident_breakdown,
    get_incident_sla_by_category,
    get_incident_summary,
    get_incident_zone_pending_summary,
    get_incident_zone_ranking,
    get_leakage_incident_monthly_trend,
    get_leakage_incident_ranking,
    get_multi_complaint_incidents,
    get_overdue_incidents,
)
from src.api.dependencies import DbPathDep, FiltersDep, SettingsDep, table_payload
from src.api.schemas import IncidentBacklogKpisResponse, IncidentSummaryResponse, TableResponse

router = APIRouter(prefix="/api/v1/incidents", tags=["Incidents"])


@router.get("/summary", response_model=IncidentSummaryResponse, summary="Incident-level KPIs")
def incident_summary(filters: FiltersDep, db_path: DbPathDep) -> IncidentSummaryResponse:
    """Return 6-hour incident cluster metrics using the configured resolution threshold."""
    data = get_incident_summary(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return IncidentSummaryResponse(**data)


@router.get("/breakdown", response_model=TableResponse, summary="Incident breakdown")
def incident_breakdown(
    filters: FiltersDep,
    db_path: DbPathDep,
    group_by: Annotated[
        Literal["reporting_month", "zone_name", "zone_group", "category"],
        Query(description="Dimension to group incident metrics by."),
    ] = "zone_name",
) -> TableResponse:
    """Return incident metrics grouped by month, zone, zone group, or category."""
    df = get_incident_breakdown(
        group_by=group_by,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df, metadata={"group_by": group_by}))


@router.get("/bursts", response_model=TableResponse, summary="Multi-complaint burst incidents")
def burst_incidents(
    filters: FiltersDep,
    settings: SettingsDep,
    db_path: DbPathDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    min_complaints: Annotated[int, Query(ge=1, le=100)] = 2,
    incident_status: Annotated[Literal["ALL", "OPEN", "RESOLVED"], Query()] = "ALL",
) -> TableResponse:
    """Return multi-complaint burst incidents ordered by complaint count descending."""
    df = get_multi_complaint_incidents(
        limit=limit,
        db_path=db_path,
        settings=settings,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
        min_complaints=min_complaints,
        incident_status=incident_status,
    )
    return TableResponse(**table_payload(df))


@router.get(
    "/leakage-ranking",
    response_model=TableResponse,
    summary="Incident-level leakage SLA zone ranking",
)
def leakage_incident_ranking(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return zone-wise incident-level leakage SLA ranking (90% threshold)."""
    df = get_leakage_incident_ranking(
        use_zone_group=filters.use_zone_group,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
    )
    return TableResponse(**table_payload(df))


@router.get(
    "/sla-by-category",
    response_model=TableResponse,
    summary="Incident-level SLA performance by category",
)
def incident_sla_by_category(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return incident-level SLA compliance and resolution times by category."""
    df = get_incident_sla_by_category(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get(
    "/zone-ranking",
    response_model=TableResponse,
    summary="Incident-level zone SLA ranking",
)
def incident_zone_ranking(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return ranked zone SLA performance across all incidents and leakage incidents."""
    df = get_incident_zone_ranking(
        use_zone_group=filters.use_zone_group,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
    )
    return TableResponse(**table_payload(df))


@router.get(
    "/leakage/monthly-trend",
    response_model=TableResponse,
    summary="Monthly incident-level leakage SLA trend by zone",
)
def leakage_incident_monthly_trend(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return 12-month incident-level leakage SLA compliance trend across zones."""
    df = get_leakage_incident_monthly_trend(
        use_zone_group=filters.use_zone_group,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
    )
    return TableResponse(**table_payload(df))


@router.get(
    "/backlog-kpis",
    response_model=IncidentBacklogKpisResponse,
    summary="Incident-level open backlog KPIs",
)
def incident_backlog_kpis(
    filters: FiltersDep, db_path: DbPathDep
) -> IncidentBacklogKpisResponse:
    """Return open incident backlog, overdue count, share, median, and max open age hours."""
    data = get_incident_backlog_kpis(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return IncidentBacklogKpisResponse(**data)


@router.get("/ageing", response_model=TableResponse, summary="Open incident ageing buckets")
def incident_ageing(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return open incident counts across ageing buckets (`0-24h` through `>7d`)."""
    df = get_incident_ageing_breakdown(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get(
    "/overdue",
    response_model=TableResponse,
    summary="Overdue open incidents (oldest first)",
)
def overdue_incidents(
    filters: FiltersDep,
    db_path: DbPathDep,
    ageing_buckets: Annotated[list[str] | None, Query()] = None,
    search_text: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> TableResponse:
    """Return open overdue incidents ordered oldest first."""
    df = get_overdue_incidents(
        limit=limit,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
        ageing_buckets=ageing_buckets or None,
        search_text=search_text,
    )
    return TableResponse(**table_payload(df))


@router.get(
    "/zone-pending",
    response_model=TableResponse,
    summary="Open & overdue incidents by zone",
)
def incident_zone_pending(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return open and overdue incident counts by zone."""
    df = get_incident_zone_pending_summary(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))
