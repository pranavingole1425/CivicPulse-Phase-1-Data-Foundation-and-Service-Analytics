"""Regulatory return, weekly status report, and data quality endpoints."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from fastapi import Path as ApiPath

from src.analytics.quality_metrics import (
    get_data_quality_kpis,
    get_monthly_loading_history,
    get_rejection_breakdown,
)
from src.api.dependencies import (
    DbPathDep,
    serialize_dataframe,
    serialize_value,
    table_payload,
)
from src.api.schemas import DataQualitySummaryResponse, TableResponse
from src.reporting.monthly_return import (
    compute_monthly_return_from_db,
    compute_monthly_zone_breakdown,
    get_monthly_snapshot,
    get_monthly_zone_snapshot,
    list_filed_months,
)
from src.reporting.weekly_report import generate_weekly_report

router = APIRouter(prefix="/api/v1/reports", tags=["Reports"])

_MONTH_PATTERN = r"^\d{4}-\d{2}$"


@router.get(
    "/monthly-snapshots",
    response_model=TableResponse,
    summary="List filed monthly regulatory snapshots",
)
def monthly_snapshots(db_path: DbPathDep) -> TableResponse:
    """List all immutable filed monthly regulatory snapshots."""
    df = list_filed_months(db_path=db_path)
    return TableResponse(**table_payload(df))


@router.get(
    "/monthly-return/{reporting_month}",
    response_model=TableResponse,
    summary="Monthly regulatory return by category",
)
def monthly_return(
    reporting_month: Annotated[
        str,
        ApiPath(pattern=_MONTH_PATTERN, description="Reporting month in YYYY-MM format."),
    ],
    db_path: DbPathDep,
    compute_if_missing: Annotated[
        bool,
        Query(description="Compute dynamically from fact_complaints if no snapshot is filed."),
    ] = False,
) -> TableResponse:
    """Return the immutable filed regulatory return for `reporting_month`."""
    df = get_monthly_snapshot(reporting_month, db_path=db_path)
    source = "immutable_snapshot"
    if df.empty and compute_if_missing:
        df = compute_monthly_return_from_db(reporting_month, db_path=db_path)
        source = "computed_from_warehouse"
    if df.empty:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No monthly regulatory return found for '{reporting_month}'.",
        )
    return TableResponse(
        **table_payload(
            df,
            metadata={"reporting_month": reporting_month, "source": source},
        )
    )


@router.get(
    "/monthly-return/{reporting_month}/zones",
    response_model=TableResponse,
    summary="Monthly regulatory breakdown by zone and category",
)
def monthly_return_zones(
    reporting_month: Annotated[
        str,
        ApiPath(pattern=_MONTH_PATTERN, description="Reporting month in YYYY-MM format."),
    ],
    db_path: DbPathDep,
) -> TableResponse:
    """Return internal zone-by-category monthly regulatory breakdown (snapshot-first)."""
    df = get_monthly_zone_snapshot(reporting_month, db_path=db_path)
    source = "immutable_snapshot"
    if df.empty:
        df = compute_monthly_zone_breakdown(reporting_month, db_path=db_path)
        source = "computed_from_warehouse"
    if df.empty:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No complaints found for reporting month '{reporting_month}'.",
        )
    return TableResponse(
        **table_payload(df, metadata={"reporting_month": reporting_month, "source": source})
    )


@router.get(
    "/weekly-status",
    response_model=TableResponse,
    summary="Weekly complaint status report",
)
def weekly_status(
    db_path: DbPathDep,
    week_ending: Annotated[
        date,
        Query(description="End date (YYYY-MM-DD) of the 7-day reporting window."),
    ] = date(2026, 10, 31),
) -> TableResponse:
    """Generate the 7-day Weekly Complaint Status table ending on `week_ending`."""
    df = generate_weekly_report(week_ending=week_ending, db_path=db_path)
    return TableResponse(**table_payload(df, metadata={"week_ending": week_ending.isoformat()}))


@router.get(
    "/data-quality",
    response_model=DataQualitySummaryResponse,
    summary="Data quality & ingestion audit summary",
)
def data_quality(
    db_path: DbPathDep,
    reporting_months: Annotated[list[str] | None, Query()] = None,
) -> DataQualitySummaryResponse:
    """Return latest-run ingestion reconciliation KPIs, rejections, and run history."""
    months = reporting_months or None
    kpis = get_data_quality_kpis(db_path=db_path, reporting_months=months)
    rejections = get_rejection_breakdown(db_path=db_path, reporting_months=months)
    history = get_monthly_loading_history(db_path=db_path, reporting_months=months)
    return DataQualitySummaryResponse(
        kpis={str(k): serialize_value(v) for k, v in kpis.items()},
        rejections=serialize_dataframe(rejections),
        ingestion_history=serialize_dataframe(history),
    )
