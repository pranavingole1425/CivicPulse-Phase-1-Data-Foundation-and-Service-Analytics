"""SLA compliance, resolution timing, and leakage trend endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from src.analytics.sla_metrics import (
    get_leakage_monthly_zone_trend,
    get_leakage_zone_ranking,
    get_monthly_sla_trend,
    get_sla_by_category,
    get_sla_by_zone,
    get_sla_kpis,
)
from src.api.dependencies import DbPathDep, FiltersDep, table_payload
from src.api.schemas import SlaKpisResponse, TableResponse

router = APIRouter(prefix="/api/v1/sla", tags=["SLA"])


@router.get("/kpis", response_model=SlaKpisResponse, summary="Overall SLA KPIs")
def sla_kpis(filters: FiltersDep, db_path: DbPathDep) -> SlaKpisResponse:
    """Return central SLA compliance %, median, and P90 resolution hours."""
    data = get_sla_kpis(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return SlaKpisResponse(**data)


@router.get("/by-category", response_model=TableResponse, summary="SLA breakdown by category")
def sla_by_category(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return SLA compliance and resolution times by complaint category."""
    df = get_sla_by_category(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/by-zone", response_model=TableResponse, summary="SLA breakdown by zone")
def sla_by_zone(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return ranked zone SLA performance across all complaints and leakage repairs."""
    df = get_sla_by_zone(
        use_zone_group=filters.use_zone_group,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
    )
    return TableResponse(**table_payload(df))


@router.get("/monthly-trend", response_model=TableResponse, summary="Monthly SLA trend")
def monthly_sla_trend(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return monthly SLA compliance %, late counts, median, and P90 hours."""
    df = get_monthly_sla_trend(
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
    "/leakage/zone-ranking",
    response_model=TableResponse,
    summary="Zone ranking for leakage SLA misses",
)
def leakage_zone_ranking(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return zones ranked by missed leakage repair SLA targets."""
    df = get_leakage_zone_ranking(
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
    summary="Monthly leakage SLA trend by zone",
)
def leakage_monthly_trend(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return 12-month leakage repair SLA compliance trend across zones."""
    df = get_leakage_monthly_zone_trend(
        use_zone_group=filters.use_zone_group,
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
    )
    return TableResponse(**table_payload(df))
