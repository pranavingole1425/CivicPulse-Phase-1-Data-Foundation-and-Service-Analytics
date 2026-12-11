"""Complaint volume, distribution, and tanker request endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from src.analytics.complaint_metrics import (
    get_category_distribution,
    get_complaint_kpis,
    get_filter_options,
    get_hourly_registration_pattern,
    get_monthly_complaint_trend,
    get_source_distribution,
    get_status_distribution,
    get_tanker_request_summary,
    get_tanker_requests_by_zone,
    get_top_localities,
)
from src.api.dependencies import (
    DbPathDep,
    FiltersDep,
    serialize_dataframe,
    serialize_value,
    table_payload,
)
from src.api.schemas import (
    ComplaintKpisResponse,
    FilterOptionsResponse,
    TableResponse,
    TankerSummaryResponse,
)

router = APIRouter(prefix="/api/v1/complaints", tags=["Complaints"])


@router.get("/filters", response_model=FilterOptionsResponse, summary="Available filter options")
def filter_options(
    db_path: DbPathDep,
    use_zone_group: Annotated[bool, Query()] = False,
) -> FilterOptionsResponse:
    """Return available date bounds, categories, zones, and reporting months."""
    opts = get_filter_options(db_path=db_path, use_zone_group=use_zone_group)
    return FilterOptionsResponse(
        min_date=serialize_value(opts.get("min_date")),
        max_date=serialize_value(opts.get("max_date")),
        categories=list(opts.get("categories") or []),
        zones=list(opts.get("zones") or []),
        reporting_months=list(opts.get("reporting_months") or []),
    )


@router.get("/kpis", response_model=ComplaintKpisResponse, summary="Complaint volume KPIs")
def complaint_kpis(filters: FiltersDep, db_path: DbPathDep) -> ComplaintKpisResponse:
    """Return total, registered, resolved, open, in-progress, and multi-channel counts."""
    data = get_complaint_kpis(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return ComplaintKpisResponse(**data)


@router.get("/monthly-trend", response_model=TableResponse, summary="Monthly complaint trend")
def monthly_trend(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return monthly registered, resolved, pending, and overdue complaint counts."""
    df = get_monthly_complaint_trend(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/categories", response_model=TableResponse, summary="Category distribution")
def category_distribution(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return complaint counts and share (%) by canonical category."""
    df = get_category_distribution(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/sources", response_model=TableResponse, summary="Intake source distribution")
def source_distribution(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return complaint counts by intake channel (`primary_source`)."""
    df = get_source_distribution(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/statuses", response_model=TableResponse, summary="Status distribution")
def status_distribution(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return complaint counts by normalized status."""
    df = get_status_distribution(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/localities", response_model=TableResponse, summary="Top localities by volume")
def top_localities(
    filters: FiltersDep,
    db_path: DbPathDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 15,
) -> TableResponse:
    """Return top localities by complaint volume and SLA compliance (zero PII)."""
    df = get_top_localities(
        limit=limit,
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
    "/hourly-pattern",
    response_model=TableResponse,
    summary="Hourly registration pattern (IST)",
)
def hourly_pattern(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return complaint counts by registration hour (0-23 IST)."""
    df = get_hourly_registration_pattern(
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
    "/tanker-requests",
    response_model=TankerSummaryResponse,
    summary="Excluded tanker request summary by zone",
)
def tanker_requests(
    db_path: DbPathDep,
    zones: Annotated[list[str] | None, Query()] = None,
    reporting_months: Annotated[list[str] | None, Query()] = None,
    use_zone_group: Annotated[bool, Query()] = False,
) -> TankerSummaryResponse:
    """Return separate non-complaint tanker request totals and zone counts."""
    summary = get_tanker_request_summary(
        db_path=db_path,
        zones=zones or None,
        reporting_months=reporting_months or None,
        use_zone_group=use_zone_group,
    )
    by_zone_df = get_tanker_requests_by_zone(
        db_path=db_path,
        zones=zones or None,
        reporting_months=reporting_months or None,
        use_zone_group=use_zone_group,
    )
    return TankerSummaryResponse(summary=summary, by_zone=serialize_dataframe(by_zone_df))
