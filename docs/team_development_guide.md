# Team Development Guide – CivicPulse (Phase 1)

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Engineering Team:** LogicVeda Technologies (4 Developers)

This document defines module ownership, coding standards, shared database conventions, and integration expectations so all four team members can develop in parallel without schema or environment conflicts.

---

## 1. Team Ownership & Module Responsibilities

| Member | Role | Branch | Primary Folders | Core Responsibilities |
| :--- | :--- | :--- | :--- | :--- |
| **Member 1** | Data Engineering | `feature/ingestion` | `src/ingestion/`, `src/database/`, `src/transformation/`, `data/`, `sql/schema/` | Monthly complaint CSV ingestion, DuckDB & Parquet persistence, duplicate prevention, ingestion run logging (`get_ingestion_logger`), staging/warehouse loading |
| **Member 2** | Data Validation | `feature/validation` | `src/validation/`, `tests/validation/`, `reports/data_quality/` | Pandera/row-level validation rules, standardized rejection reason codes, routing valid vs rejected records, data quality summary outputs |
| **Member 3** | Data Analytics | `feature/analytics` | `src/analytics/`, `sql/dimensions/`, `sql/facts/`, `sql/daily/`, `sql/analytics/`, `tests/analytics/` | Star schema SQL definitions, daily aggregates, centralized KPI & SLA calculations, complaint-level and incident-level metrics, zone performance |
| **Member 4** | Dashboard & Reporting | `feature/dashboard` | `dashboard/`, `src/reporting/`, `reports/management/`, `reports/regulatory/` | Streamlit UI (`app.py`, `pages/`, `components/`), Plotly visualizations, trend analysis, management findings, and regulatory reports |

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
   - Member 1 -> Member 2: Standardized staging Parquet/DataFrame columns and ingestion `run_id`.
   - Member 2 -> Member 3: Validated dataset schema + rejection reason summary tables.
   - Member 3 -> Member 4: Documented SQL views/tables and centralized KPI functions (never re-implement SLA math inside Streamlit UI code).
2. **Pull Request Cadence:** Merge small, tested increments to `develop` frequently rather than holding large divergent branches.
3. **CI Must Stay Green:** Every PR targeting `develop` or `main` must pass GitHub Actions (`tests.yml`).
