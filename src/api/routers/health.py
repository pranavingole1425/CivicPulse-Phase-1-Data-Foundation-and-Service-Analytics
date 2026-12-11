"""Health, readiness, and service metadata endpoints."""

from __future__ import annotations

from typing import Any

import duckdb
from fastapi import APIRouter, HTTPException, status

from src.api.dependencies import DbPathDep, SettingsDep
from src.api.schemas import HealthResponse, ReadinessResponse
from src.database.connection import duckdb_connection

router = APIRouter(tags=["Health"])

_REQUIRED_TABLES = (
    "fact_complaints",
    "fact_incidents",
    "daily_service_metrics",
    "monthly_regulatory_snapshots",
)


@router.get("/", summary="Service metadata")
def root(settings: SettingsDep) -> dict[str, Any]:
    """Return CivicPulse API metadata and documentation links."""
    return {
        "service": f"{settings.app_name} Service Analytics API",
        "version": "1.0.0",
        "environment": settings.app_env,
        "docs_url": "/docs",
        "redoc_url": "/redoc",
        "health_url": "/health",
        "ready_url": "/ready",
    }


@router.get("/health", response_model=HealthResponse, summary="Liveness probe")
def health_check(settings: SettingsDep, db_path: DbPathDep) -> HealthResponse:
    """Return process liveness status without mutating the DuckDB warehouse."""
    return HealthResponse(
        status="ok",
        app_name=settings.app_name,
        app_env=settings.app_env,
        version="1.0.0",
        warehouse_present=db_path.is_file(),
    )


@router.get("/ready", response_model=ReadinessResponse, summary="Warehouse readiness probe")
def readiness_check(db_path: DbPathDep) -> ReadinessResponse:
    """Verify the DuckDB warehouse exists and required analytical tables are queryable."""
    if not db_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                f"DuckDB warehouse not found at '{db_path}'. "
                "Run `python run_pipeline.py --all` before serving traffic."
            ),
        )

    table_counts: dict[str, int] = {}
    with duckdb_connection(db_path=db_path, read_only=True) as conn:
        version_row = conn.execute("SELECT version()").fetchone()
        duckdb_version = str(version_row[0]) if version_row else "unknown"
        existing = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
        missing = [table for table in _REQUIRED_TABLES if table not in existing]
        if missing:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=f"Warehouse is missing required table(s): {', '.join(missing)}.",
            )
        for table in _REQUIRED_TABLES:
            try:
                cnt_row = conn.execute(f"SELECT COUNT(*)::INTEGER FROM {table}").fetchone()
                table_counts[table] = int(cnt_row[0] or 0) if cnt_row else 0
            except duckdb.Error as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=f"Failed to query warehouse table '{table}': {exc}",
                ) from exc

    return ReadinessResponse(
        status="ready",
        database_path=str(db_path),
        duckdb_version=duckdb_version,
        tables=table_counts,
    )
