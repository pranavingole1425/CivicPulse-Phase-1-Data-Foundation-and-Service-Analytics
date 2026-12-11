"""Open backlog, ageing, and overdue complaint endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from src.analytics.backlog_metrics import (
    get_ageing_breakdown,
    get_backlog_kpis,
    get_daily_backlog_trend,
    get_overdue_complaints,
    get_zone_pending_summary,
)
from src.api.dependencies import DbPathDep, FiltersDep, table_payload
from src.api.schemas import BacklogKpisResponse, TableResponse

router = APIRouter(prefix="/api/v1/backlog", tags=["Backlog"])


@router.get("/kpis", response_model=BacklogKpisResponse, summary="Backlog & overdue KPIs")
def backlog_kpis(filters: FiltersDep, db_path: DbPathDep) -> BacklogKpisResponse:
    """Return open backlog, overdue count, share, median, and max open age hours."""
    data = get_backlog_kpis(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return BacklogKpisResponse(**data)


@router.get("/ageing", response_model=TableResponse, summary="Open complaint ageing buckets")
def ageing_breakdown(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return open complaint counts across ageing buckets (`0-24h` through `>7d`)."""
    df = get_ageing_breakdown(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/overdue", response_model=TableResponse, summary="Overdue complaints (oldest first)")
def overdue_complaints(
    filters: FiltersDep,
    db_path: DbPathDep,
    zone_filter: Annotated[str | None, Query(description="Single zone filter override.")] = None,
    ageing_buckets: Annotated[list[str] | None, Query()] = None,
    statuses: Annotated[list[str] | None, Query()] = None,
    search_text: Annotated[str | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> TableResponse:
    """Return open overdue complaints ordered oldest first (zero PII)."""
    df = get_overdue_complaints(
        zone_filter=zone_filter,
        limit=limit,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
        ageing_buckets=ageing_buckets or None,
        statuses=statuses or None,
        search_text=search_text,
    )
    return TableResponse(**table_payload(df))


@router.get("/daily-trend", response_model=TableResponse, summary="Daily service backlog trend")
def daily_trend(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return daily opened, resolved, opening backlog, closing backlog, and overdue counts."""
    df = get_daily_backlog_trend(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/zone-summary", response_model=TableResponse, summary="Pending & overdue by zone")
def zone_summary(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return pending and overdue complaint counts by zone."""
    df = get_zone_pending_summary(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))
