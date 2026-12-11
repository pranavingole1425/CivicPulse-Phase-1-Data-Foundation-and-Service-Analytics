"""Shared FastAPI dependencies, query filters, and JSON serialization helpers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Annotated, Any

import numpy as np
import pandas as pd
from fastapi import Depends, Query, Request

from src.utils.config import Settings, get_settings


def get_api_settings(request: Request) -> Settings:
    """Resolve active `Settings` from app state or process environment."""
    state_settings = getattr(request.app.state, "settings", None)
    if isinstance(state_settings, Settings):
        return state_settings
    return get_settings()


def get_db_path(request: Request) -> Path:
    """Return the configured DuckDB warehouse path for the API app."""
    return get_api_settings(request).duckdb_path


@dataclass(frozen=True)
class AnalyticsFilters:
    """Normalized filter parameters shared across CivicPulse analytics endpoints."""

    start_date: str | None
    end_date: str | None
    categories: list[str] | None
    zones: list[str] | None
    reporting_months: list[str] | None
    use_zone_group: bool


def get_analytics_filters(
    start_date: Annotated[
        date | None,
        Query(description="Filter complaints registered on or after YYYY-MM-DD."),
    ] = None,
    end_date: Annotated[
        date | None,
        Query(description="Filter complaints registered on or before YYYY-MM-DD."),
    ] = None,
    categories: Annotated[
        list[str] | None,
        Query(description="Filter by canonical complaint category (repeatable)."),
    ] = None,
    zones: Annotated[
        list[str] | None,
        Query(description="Filter by zone name or zone group (repeatable)."),
    ] = None,
    reporting_months: Annotated[
        list[str] | None,
        Query(description="Filter by reporting month in YYYY-MM format (repeatable)."),
    ] = None,
    use_zone_group: Annotated[
        bool,
        Query(description="Group ZONE 7A and ZONE 7B into ZONE 7 when true."),
    ] = False,
) -> AnalyticsFilters:
    """FastAPI dependency parsing common date, category, zone, and month filters."""
    return AnalyticsFilters(
        start_date=start_date.isoformat() if start_date else None,
        end_date=end_date.isoformat() if end_date else None,
        categories=categories or None,
        zones=zones or None,
        reporting_months=reporting_months or None,
        use_zone_group=use_zone_group,
    )


def serialize_value(value: Any) -> Any:
    """Convert pandas/numpy/datetime scalars into clean JSON-serializable Python primitives."""
    if value is None:
        return None
    if isinstance(value, (pd.Timestamp, datetime)):
        if pd.isna(value):
            return None
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return None if np.isnan(value) else float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, float) and np.isnan(value):
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def serialize_dataframe(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Serialize a pandas DataFrame to a list of JSON-safe row dictionaries."""
    if df.empty:
        return []
    records = df.to_dict(orient="records")
    return [{str(key): serialize_value(val) for key, val in row.items()} for row in records]


def table_payload(
    df: pd.DataFrame,
    *,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Wrap serialized DataFrame rows with `count` and optional metadata."""
    rows = serialize_dataframe(df)
    payload: dict[str, Any] = {
        "count": len(rows),
        "rows": rows,
    }
    if metadata:
        payload["metadata"] = {str(k): serialize_value(v) for k, v in metadata.items()}
    return payload


SettingsDep = Annotated[Settings, Depends(get_api_settings)]
DbPathDep = Annotated[Path, Depends(get_db_path)]
FiltersDep = Annotated[AnalyticsFilters, Depends(get_analytics_filters)]
