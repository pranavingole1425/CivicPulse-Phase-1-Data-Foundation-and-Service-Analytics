# Team Development Guide – CivicPulse (Phase 1)

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Engineering Team:** LogicVeda Technologies (5 Roles: Loader, Checks, Warehouse, Measures, Dashboard & Report)

This document defines module ownership, coding standards, shared database conventions, and integration expectations so all five role owners can develop in parallel without schema or environment conflicts.

---

## 1. Team Ownership & Module Responsibilities

| Role | Branch | Primary Folders & Files | Core Responsibilities |
| :--- | :--- | :--- | :--- |
| **1. Loader** | `feature/loader` *(alias `feature/ingestion`)* | `src/ingestion/`, `run_pipeline.py`, `scripts/run_pipeline.py`, `Makefile`, `tests/test_ingestion.py`, `tests/test_run_pipeline.py` | Monthly complaint CSV ingestion in any order (`R1`–`R3`), SHA-256 idempotent reloading, `rows_read == rows_loaded + rows_rejected` check, ingestion run logging (`ingestion_log`), one-command pipeline orchestration |
| **2. Checks** | `feature/checks` *(alias `feature/validation`)* | `src/validation/`, `data/rejected/`, `reports/data_quality/`, `tests/test_validation.py`, `tests/test_duplicates.py` | Pandera/row-level validation (`R4`–`R7`), PII stripping (`CONSUMER`, `MOBILE`), ordered row-check reason codes (`TEST_RECORD` before `DUPLICATE_RECORD`), exclusions, September 2026 timezone offset, monthly data quality note |
| **3. Warehouse** | `feature/warehouse` | `src/transformation/`, `src/database/`, `sql/schema.sql`, `sql/fact_tables.sql`, `sql/dimension_tables.sql`, `sql/daily_metrics.sql`, `scripts/check_database.py`, `data/processed/` | Dynamic SLA target & holiday enrichment (`R18`–`R19`, `R21`), `24X7` / `WORKING` clock calculation, Parquet outputs, DuckDB star schema (`fact_complaints`, `fact_incidents`, `dim_*`, `daily_service_metrics`, audit & snapshot tables) |
| **4. Measures** | `feature/measures` *(alias `feature/analytics`)* | `src/analytics/`, `sql/analytics/kpi_verification.sql`, `tests/test_sla.py`, `tests/test_incidents.py` | Single-source SQL KPI & SLA calculations (`R10`–`R20`, `R28`), median/P90 resolution hours, backlog & ageing buckets, 6-hour incident clustering (`INCIDENT_RESOLUTION_RULE`), oldest-first overdue lists |
| **5. Dashboard & Report** | `feature/dashboard` | `dashboard/`, `src/reporting/`, `reports/management/`, `reports/regulatory/`, `tests/test_dashboard.py`, `tests/test_reports.py` | Immutable monthly regulator returns (`R22`–`R24`), weekly status bundles, Management Findings Report (`<=6` charts, `<=3` recommendations), 8-page Streamlit UI & Mobile Zone View (`R25`–`R30`) |

> **Shared Modules:** `src/utils/config.py`, `src/utils/logger.py`, `src/database/connection.py`, `requirements.txt`, and `pyproject.toml` are shared foundations. Coordinate changes to shared files via PRs into `develop`.

---

## 2. Naming Conventions

- **Python packages & modules:** `snake_case.py` (e.g., `csv_loader.py`, `sla_metrics.py`).
- **Classes:** `PascalCase` (e.g., `DatabaseConnectionError`, `Settings`).
- **Functions & variables:** `snake_case` (e.g., `check_database_health`).
- **Constants:** `UPPER_SNAKE_CASE` (e.g., `PROJECT_ROOT`).
- **SQL files:** Numeric prefix + descriptive `snake_case.sql` for deterministic ordering (e.g., `01_dim_zone.sql`, `02_fact_complaints.sql`).
- **Test files:** `tests/<domain>/test_<module>.py` matching the module under `src/`.

---

## 3. Shared Database Access Approach

All members **must** access DuckDB through the shared connection layer rather than calling `duckdb.connect(...)` with hardcoded paths:

```python
from src.database.connection import duckdb_connection

with duckdb_connection() as conn:
    rows = conn.execute("SELECT 1").fetchall()
```

### Critical Integration Rules
1. **Single Shared Warehouse Schema:** Do **not** create independent, incompatible DuckDB files or competing schemas per member. All warehouse DDL lives under `sql/` and feeds the single configured `DUCKDB_PATH`.
2. **Environment-Driven Paths:** Always read directories and database paths from `src.utils.config.get_settings()`. Never hardcode `C:\Users\...` paths.
3. **Read-Only for Consumers:** Dashboard and analytics query modules should prefer `duckdb_connection(read_only=True)` when reading an existing warehouse file, avoiding write-lock contention.

---

## 4. Logging & PII Protection Rules

Use `src.utils.logger`:
- **Application diagnostics:** `logger = get_logger(__name__)`
- **Batch ingestion runs:** `ing_logger = get_ingestion_logger(run_id="YYYY_MM_run01")`

**Strict PII Rule:** Never log, print, or commit consumer names, mobile numbers, street addresses, or consumer account identifiers.

---

## 5. How to Add New Python Modules

1. Place the module in your owned package under `src/` (ensure `__init__.py` exists).
2. Add module and function docstrings plus type annotations (`from __future__ import annotations`).
3. Import configuration via `src.utils.config.get_settings()` and logging via `src.utils.logger`.
4. Add corresponding unit tests under `tests/<domain>/test_<module>.py`.
5. If a new third-party dependency is truly required, discuss with the team first, update `requirements.txt`, and verify `pip install -r requirements.txt` and `pytest -v`.

---

## 6. How to Run Checks & Tests

Activate `.venv` first (`.venv\Scripts\activate` on Windows), then run:

```bash
# Database connectivity health check
python scripts/check_database.py

# Lint and formatting check
ruff check src tests scripts dashboard
ruff format --check src tests scripts dashboard

# Full test suite
pytest -v
```

---

## 7. Integration Expectations Across Milestones

1. **Contract-First Handoffs:**
   - **Loader -> Checks:** Raw monthly CSV DataFrames and ingestion `run_id`, asserting `rows_read == rows_loaded + rows_rejected`.
   - **Checks -> Warehouse:** PII-free validated DataFrame + quarantined Parquet/summary with explicit `reason_code`s.
   - **Warehouse -> Measures:** Pre-materialized DuckDB star schema (`fact_complaints`, `fact_incidents`, `dim_*`, `daily_service_metrics`) accessed via `duckdb_connection(read_only=True)`.
   - **Measures -> Dashboard & Report:** Centralized SQL-backed KPI functions (never re-implement SLA or incident math inside Streamlit UI or report code).
2. **Pull Request Cadence:** Merge small, tested increments to `develop` frequently rather than holding large divergent branches.
3. **CI Must Stay Green:** Every PR targeting `develop` or `main` must pass GitHub Actions (`tests.yml`).
