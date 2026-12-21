"""Deeper operational insights and per-CSV cleaning manifest endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query

from src.analytics.insights import (
    generate_executive_insights,
    get_channel_efficiency_insights,
    get_cleaning_manifest_summary,
    get_locality_hotspots,
    get_policy_and_seasonal_insights,
    get_time_window_insights,
    get_zone_category_hotspots,
)
from src.api.dependencies import (
    DbPathDep,
    FiltersDep,
    SettingsDep,
    serialize_value,
    table_payload,
)
from src.api.schemas import TableResponse

router = APIRouter(prefix="/api/v1/insights", tags=["Insights"])


def _serialize_nested(obj: Any) -> Any:
    """Recursively convert nested dicts/lists containing pandas/numpy scalars."""
    if isinstance(obj, dict):
        return {str(k): _serialize_nested(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_serialize_nested(item) for item in obj]
    return serialize_value(obj)


@router.get("/executive", summary="Executive insights summary across cleaned data")
def executive_insights(
    filters: FiltersDep,
    settings: SettingsDep,
    db_path: DbPathDep,
) -> dict[str, Any]:
    """Return executive operational insights and per-CSV cleaning summary."""
    payload = generate_executive_insights(
        db_path=db_path,
        validated_dir=settings.data_validated_dir,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return _serialize_nested(payload)


@router.get(
    "/hotspots/zone-category", response_model=TableResponse, summary="Zone x Category hotspots"
)
def zone_category_hotspots(
    filters: FiltersDep,
    db_path: DbPathDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 15,
) -> TableResponse:
    """Return top `zone x category` pairs by late SLA misses and overdue backlog."""
    df = get_zone_category_hotspots(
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
    "/hotspots/localities", response_model=TableResponse, summary="Locality SLA & burst hotspots"
)
def locality_hotspots(
    filters: FiltersDep,
    db_path: DbPathDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 15,
) -> TableResponse:
    """Return localities ranked by SLA misses and multi-complaint burst incidents."""
    df = get_locality_hotspots(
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


@router.get("/time-windows", summary="Working hours vs off-hours and day-of-week insights")
def time_window_insights(filters: FiltersDep, db_path: DbPathDep) -> dict[str, Any]:
    """Return complaint volume and SLA % across registration windows and days of week."""
    payload = get_time_window_insights(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return _serialize_nested(payload)


@router.get("/channels", response_model=TableResponse, summary="Intake channel efficiency insights")
def channel_insights(filters: FiltersDep, db_path: DbPathDep) -> TableResponse:
    """Return volume, multi-channel follow-ups, pending count, and SLA % by intake source."""
    df = get_channel_efficiency_insights(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return TableResponse(**table_payload(df))


@router.get("/policy-seasonal", summary="48h vs 24h Leakage SLA and monsoon surge insights")
def policy_seasonal_insights(filters: FiltersDep, db_path: DbPathDep) -> dict[str, Any]:
    """Compare pre-April vs post-April SLA regimes and monsoon vs non-monsoon months."""
    payload = get_policy_and_seasonal_insights(
        db_path=db_path,
        start_date=filters.start_date,
        end_date=filters.end_date,
        categories=filters.categories,
        zones=filters.zones,
        reporting_months=filters.reporting_months,
        use_zone_group=filters.use_zone_group,
    )
    return _serialize_nested(payload)


@router.get("/cleaning-manifest", summary="Per-CSV cleaning audit summary")
def cleaning_manifest(settings: SettingsDep) -> dict[str, Any]:
    """Return per-file normalization and reconciliation stats from `cleaning_manifest.csv`."""
    return _serialize_nested(
        get_cleaning_manifest_summary(validated_dir=settings.data_validated_dir)
    )
