"""FastAPI application factory and ASGI entrypoint for CivicPulse."""

from __future__ import annotations

import duckdb
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from src.api.routers import backlog, complaints, health, incidents, insights, reports, sla
from src.database.connection import DatabaseConnectionError
from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _parse_cors_origins(raw_origins: str) -> list[str]:
    """Parse comma-separated CORS origins from configuration."""
    cleaned = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
    return cleaned or ["*"]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the CivicPulse FastAPI application."""
    cfg = settings or get_settings()

    application = FastAPI(
        title=f"{cfg.app_name} Service Analytics API",
        description=(
            "PII-free REST API serving CivicPulse Phase 1 complaint, SLA, backlog, "
            "6-hour incident cluster, and regulatory return analytics from DuckDB."
        ),
        version="1.0.0",
        debug=cfg.app_debug,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )
    application.state.settings = cfg

    cors_origins = _parse_cors_origins(cfg.api_cors_origins)
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials="*" not in cors_origins,
        allow_methods=["GET", "HEAD", "OPTIONS"],
        allow_headers=["*"],
    )

    @application.exception_handler(DatabaseConnectionError)
    async def _handle_db_connection_error(
        request: Request,
        exc: DatabaseConnectionError,
    ) -> JSONResponse:
        del request
        logger.error("Warehouse connection unavailable: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": str(exc),
                "hint": "Run `python run_pipeline.py --all` to initialize the DuckDB warehouse.",
            },
        )

    @application.exception_handler(duckdb.Error)
    async def _handle_duckdb_error(
        request: Request,
        exc: duckdb.Error,
    ) -> JSONResponse:
        del request
        logger.error("DuckDB query error: %s", exc)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": f"Warehouse query failed: {exc}"},
        )

    @application.exception_handler(ValueError)
    async def _handle_value_error(
        request: Request,
        exc: ValueError,
    ) -> JSONResponse:
        del request
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"detail": str(exc)},
        )

    application.include_router(health.router)
    application.include_router(complaints.router)
    application.include_router(sla.router)
    application.include_router(backlog.router)
    application.include_router(incidents.router)
    application.include_router(insights.router)
    application.include_router(reports.router)

    return application


app = create_app()
