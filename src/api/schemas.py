"""Pydantic response models for the CivicPulse FastAPI service."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """Liveness probe response."""

    status: str
    app_name: str
    app_env: str
    version: str
    warehouse_present: bool


class ReadinessResponse(BaseModel):
    """Readiness probe verifying DuckDB warehouse tables are queryable."""

    status: str
    database_path: str
    duckdb_version: str
    tables: dict[str, int]


class TableResponse(BaseModel):
    """Generic tabular analytics response."""

    count: int
    rows: list[dict[str, Any]]
    metadata: dict[str, Any] | None = None


class FilterOptionsResponse(BaseModel):
    """Available filter values from the warehouse."""

    min_date: str | None
    max_date: str | None
    categories: list[str]
    zones: list[str]
    reporting_months: list[str]


class ComplaintKpisResponse(BaseModel):
    """Central complaint volume KPIs."""

    total_complaints: int
    registered_complaints: int
    resolved_complaints: int
    open_complaints: int
    in_progress_complaints: int
    multi_channel_complaints: int


class TankerSummaryResponse(BaseModel):
    """Excluded non-complaint tanker request summary and zone breakdown."""

    summary: dict[str, int]
    by_zone: list[dict[str, Any]]


class SlaKpisResponse(BaseModel):
    """Central SLA compliance and resolution duration KPIs."""

    sla_evaluated_count: int
    within_sla_count: int
    late_resolved_count: int
    sla_compliance_pct: float
    median_resolution_hours: float
    p90_resolution_hours: float
    sla_clock_stop_rule: str
    is_provisional: bool


class BacklogKpisResponse(BaseModel):
    """Central open backlog and overdue KPIs."""

    pending_complaints: int
    open_backlog: int
    overdue_complaints: int
    overdue_share_pct: float
    median_open_age_hours: float
    max_open_age_hours: float


class IncidentSummaryResponse(BaseModel):
    """Central 6-hour incident cluster KPIs."""

    total_incidents: int
    total_associated_complaints: int
    multi_complaint_incidents: int
    complaints_in_multi_incidents: int
    resolved_incidents: int
    open_incidents: int
    overdue_incidents: int
    within_sla_incidents: int
    late_incidents: int
    incident_sla_compliance_pct: float
    median_resolution_hours: float
    p90_resolution_hours: float


class IncidentBacklogKpisResponse(BaseModel):
    """Incident-level open backlog and overdue KPIs."""

    open_incidents: int
    overdue_incidents: int
    overdue_share_pct: float
    median_open_age_hours: float
    max_open_age_hours: float


class DataQualitySummaryResponse(BaseModel):
    """Data quality KPIs, rejection breakdown, and ingestion run history."""

    kpis: dict[str, Any] = Field(default_factory=dict)
    rejections: list[dict[str, Any]] = Field(default_factory=list)
    ingestion_history: list[dict[str, Any]] = Field(default_factory=list)
