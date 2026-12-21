"""Automated tests for the CivicPulse FastAPI REST deployment layer."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from src.api.app import create_app
from src.database.create_tables import build_warehouse
from src.ingestion.load_data import ingest_all_months
from src.reporting.monthly_return import file_all_available_snapshots
from src.transformation.transform import transform_complaints
from src.utils.config import Settings


def _build_api_test_settings(tmp_path: Path) -> Settings:
    """Create an isolated temporary warehouse with PII rows, bursts, and tanker requests."""
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\nLEAKAGE,24,WORKING\nNO WATER,12,24X7\n",
        encoding="utf-8",
    )
    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_API_1",
                "REG_DT": "10-10-2026 10:00",
                "CLOSE_DT": "10-10-2026 14:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Secret Citizen One",
                "MOBILE": "9876543210",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "10-10-2026 14:00",
            },
            {
                "COMP_NO": "KJ_API_2",
                "REG_DT": "11-10-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "Secret Citizen Two",
                "MOBILE": "9876543211",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_API_3",
                "REG_DT": "12-10-2026 11:00",
                "CLOSE_DT": "12-10-2026 15:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 7A",
                "STATUS": "CLOSED",
                "SOURCE": "WEB",
                "CONSUMER": "Secret Citizen Three",
                "MOBILE": "9876543212",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "12-10-2026 15:00",
            },
            {
                "COMP_NO": "KJ_API_4",
                "REG_DT": "12-10-2026 12:30",
                "CLOSE_DT": "",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 7A",
                "STATUS": "IN PROGRESS",
                "SOURCE": "APP",
                "CONSUMER": "Secret Citizen Four",
                "MOBILE": "9876543213",
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_API_5",
                "REG_DT": "12-10-2026 13:00",
                "CLOSE_DT": "12-10-2026 16:00",
                "COMP_TYPE": "TANKER REQUEST",
                "ZONE": "ZONE 7B",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": "Secret Citizen Five",
                "MOBILE": "9876543214",
                "LOCALITY": "Vasant Vihar",
                "RESOLVED_DT": "12-10-2026 16:00",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_10.csv", index=False)

    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "api_test.duckdb",
        data_raw_dir=raw_dir,
        data_staging_dir=tmp_path / "data" / "staging",
        data_validated_dir=tmp_path / "data" / "validated",
        data_rejected_dir=tmp_path / "data" / "rejected",
        data_processed_dir=tmp_path / "data" / "processed",
        parquet_dir=tmp_path / "data" / "processed",
        targets_file=targets,
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "regulatory" / "snapshots",
    )
    ingest_all_months(settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)
    file_all_available_snapshots(settings=cfg)
    return cfg


@pytest.mark.unit
def test_api_health_and_uninitialized_readiness(tmp_path: Path) -> None:
    """Verify `/health` succeeds and `/ready` returns 503 when DuckDB warehouse is absent."""
    cfg = Settings(
        app_env="testing",
        duckdb_path=tmp_path / "missing.duckdb",
    )
    client = TestClient(create_app(settings=cfg))

    root_res = client.get("/")
    assert root_res.status_code == 200
    assert root_res.json()["docs_url"] == "/docs"

    health_res = client.get("/health")
    assert health_res.status_code == 200
    assert health_res.json()["status"] == "ok"
    assert health_res.json()["warehouse_present"] is False

    ready_res = client.get("/ready")
    assert ready_res.status_code == 503
    assert "not found" in ready_res.json()["detail"].lower()


@pytest.mark.integration
def test_api_analytics_and_reporting_endpoints(tmp_path: Path) -> None:
    """Verify all FastAPI complaint, SLA, backlog, incident, and report endpoints."""
    cfg = _build_api_test_settings(tmp_path)
    client = TestClient(create_app(settings=cfg))

    ready_res = client.get("/ready")
    assert ready_res.status_code == 200
    assert ready_res.json()["tables"]["fact_complaints"] == 4

    openapi_res = client.get("/openapi.json")
    assert openapi_res.status_code == 200
    assert "/api/v1/complaints/kpis" in openapi_res.json()["paths"]

    filters_res = client.get("/api/v1/complaints/filters")
    assert filters_res.status_code == 200
    assert set(filters_res.json()["categories"]) == {"LEAKAGE", "NO WATER"}

    kpis_res = client.get("/api/v1/complaints/kpis")
    assert kpis_res.status_code == 200
    assert kpis_res.json()["total_complaints"] == 4
    assert kpis_res.json()["resolved_complaints"] == 2
    assert kpis_res.json()["open_complaints"] == 2

    tanker_res = client.get("/api/v1/complaints/tanker-requests")
    assert tanker_res.status_code == 200
    assert tanker_res.json()["summary"]["total_tanker_requests"] == 1

    # Zone group rollup filter check (ZONE 7A + ZONE 7B -> ZONE 7)
    zone_group_res = client.get(
        "/api/v1/complaints/kpis",
        params={"zones": ["ZONE 7"], "use_zone_group": "true"},
    )
    assert zone_group_res.status_code == 200
    assert zone_group_res.json()["total_complaints"] == 2

    for path in (
        "/api/v1/complaints/monthly-trend",
        "/api/v1/complaints/categories",
        "/api/v1/complaints/sources",
        "/api/v1/complaints/statuses",
        "/api/v1/complaints/localities",
        "/api/v1/complaints/hourly-pattern",
        "/api/v1/sla/kpis",
        "/api/v1/sla/by-category",
        "/api/v1/sla/by-zone",
        "/api/v1/sla/monthly-trend",
        "/api/v1/sla/leakage/zone-ranking",
        "/api/v1/sla/leakage/monthly-trend",
        "/api/v1/backlog/kpis",
        "/api/v1/backlog/ageing",
        "/api/v1/backlog/overdue",
        "/api/v1/backlog/daily-trend",
        "/api/v1/backlog/zone-summary",
        "/api/v1/incidents/summary",
        "/api/v1/incidents/breakdown",
        "/api/v1/incidents/bursts",
        "/api/v1/incidents/leakage-ranking",
        "/api/v1/incidents/sla-by-category",
        "/api/v1/incidents/zone-ranking",
        "/api/v1/incidents/leakage/monthly-trend",
        "/api/v1/incidents/backlog-kpis",
        "/api/v1/incidents/ageing",
        "/api/v1/incidents/overdue",
        "/api/v1/incidents/zone-pending",
        "/api/v1/insights/executive",
        "/api/v1/insights/hotspots/zone-category",
        "/api/v1/insights/hotspots/localities",
        "/api/v1/insights/time-windows",
        "/api/v1/insights/channels",
        "/api/v1/insights/policy-seasonal",
        "/api/v1/insights/cleaning-manifest",
        "/api/v1/reports/monthly-snapshots",
        "/api/v1/reports/monthly-return/2026-10",
        "/api/v1/reports/monthly-return/2026-10/zones",
        "/api/v1/reports/weekly-status?week_ending=2026-10-31",
        "/api/v1/reports/data-quality",
    ):
        res = client.get(path)
        assert res.status_code == 200, f"{path} failed with {res.status_code}: {res.text}"
        body_text = json.dumps(res.json())
        assert "Secret Citizen" not in body_text, f"PII name leaked at {path}"
        assert not re.search(r"987654321\d", body_text), f"PII phone leaked at {path}"

    assert client.get("/api/v1/incidents/summary").json()["multi_complaint_incidents"] == 1
    assert client.get("/api/v1/reports/data-quality").json()["kpis"]["total_rows_loaded"] == 4


@pytest.mark.unit
def test_api_validation_and_not_found_responses(tmp_path: Path) -> None:
    """Verify invalid parameters and missing snapshots return clean HTTP 422/404 responses."""
    cfg = _build_api_test_settings(tmp_path)
    client = TestClient(create_app(settings=cfg))

    assert client.get("/api/v1/incidents/breakdown?group_by=invalid").status_code == 422
    assert client.get("/api/v1/reports/monthly-return/2099-01").status_code == 404
    assert client.get("/api/v1/reports/monthly-return/bad-month").status_code == 422
    assert client.get("/api/v1/reports/weekly-status?week_ending=not-a-date").status_code == 422
