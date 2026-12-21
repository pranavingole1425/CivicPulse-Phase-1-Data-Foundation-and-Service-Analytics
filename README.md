# CivicPulse – Phase 1: Data Foundation and Service Analytics

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain, Madhya Pradesh  
**Engineering Partner:** LogicVeda Technologies  
**Release:** Phase 1 – `v1.0.0`

---

## 1. Project Overview

CivicPulse is a Python `3.11+` and DuckDB-based service analytics platform built for water and sewer utility operations at Kshipra Jal Seva Limited (KJSL), Ujjain. It ingests monthly complaint register CSVs, validates and quarantines invalid/excluded rows without PII, clusters 6-hour multi-complaint incidents, computes working-hours and 24x7 SLA metrics from `KJSL_complaints_targets.csv`, generates immutable monthly regulatory returns, weekly complaint status reports, and a management findings report, and serves an interactive 8-page Streamlit dashboard (plus a Mobile Zone Engineer View).

### Core Business Question
> *"Which zones miss the leak repair target most often, and is it getting better or worse over the twelve months?"*

### Quick Start (VS Code / Local Terminal)
See the full step-by-step guide in [HOW_TO_RUN.md](HOW_TO_RUN.md). Open the repository folder in VS Code, open a terminal (`Ctrl + ~`), and run:

```powershell
# Windows (PowerShell / VS Code Terminal)
cd "<path-to>\CivicPulse Phase 1 Data Foundation and Service Analytics"
dir                          # Confirm app.py, requirements.txt, .venv, README.md
python -m venv .venv         # First time only
.venv\Scripts\Activate
pip install -r requirements.txt
python -m streamlit run app.py
```
*(If PowerShell blocks activation, run `.\.venv\Scripts\python.exe -m streamlit run app.py` directly. `app.py` auto-builds DuckDB from the tracked PII-free Parquet files on first startup; run `python run_pipeline.py --all` to re-run full raw CSV ingestion.)*

```bash
# Linux / macOS
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m streamlit run app.py
```

---

## 2. Features & Architecture

| Layer | Modules / Files | Responsibility |
| :--- | :--- | :--- |
| **Ingestion & Audit** | `src/ingestion/load_data.py`, `src/ingestion/run_logger.py` | Out-of-order monthly CSV loading, SHA-256 idempotency, reconciliation (`rows_read == rows_loaded + rows_rejected`), `ingestion_log` & `data_quality_log` |
| **Validation & Security** | `src/validation/schemas.py`, `src/validation/validate_data.py` | Pandera schema checks, PII stripping (`CONSUMER`, `MOBILE` dropped), `TEST` twin rejection before deduplication, `BILLING`/`TANKER REQUEST` exclusion, Sept UTC+05:30 normalization |
| **Transformation & SLA** | `src/transformation/transform.py` | Dynamic target loading (`KJSL_complaints_targets.csv`), Mon–Sat 10:00–17:30 working-hours & 24x7 clocks, configurable Open Point rules |
| **Warehouse (DuckDB + Parquet)** | `src/database/connection.py`, `src/database/create_tables.py`, `sql/*.sql` | PII-free star schema (`fact_complaints`, `fact_incidents`, `dim_category`, `dim_zone`, `dim_calendar`, `daily_service_metrics`) |
| **Central Analytics** | `src/analytics/measures.py`, `src/analytics/*.py` | Single-definition SQL core measures (`volume`, `median`, `P90`, `open backlog`, `SLA %`) reused across complaints, SLAs, 6-hour incidents, backlog/ageing, reports, and dashboard |
| **Reporting** | `src/reporting/monthly_return.py`, `weekly_report.py`, `findings_report.py` | Immutable monthly regulatory snapshots (CSV/XLSX/PDF), weekly zone status reports with burst-main remarks, and Management Findings Report (6 charts) |
| **FastAPI Service** | `src/api/app.py`, `src/api/routers/*.py` | PII-free REST API (`/health`, `/ready`, `/api/v1/{complaints,sla,backlog,incidents,reports}/*`, OpenAPI `/docs`) served via Uvicorn |
| **Streamlit Dashboard** | `dashboard/app.py`, `dashboard/pages/*.py`, `dashboard/components/*.py` | 8 interactive blue/white enterprise pages + Mobile Zone Engineer Overdue View |

---

## 3. Prerequisites

- **Python:** `3.11` or `3.12` (`>=3.11,<3.13`, matching `.python-version` and `pyproject.toml`)
- **Git:** For cloning and branch-based collaboration
- **Docker & Docker Compose (optional):** Required for containerized pipeline and dashboard execution

---

## 4. Python 3.11+ Setup & Dependency Installation

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

### Linux / macOS (bash / zsh)
```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
cp .env.example .env
```

---

## 5. One-Command Pipeline Execution

`run_pipeline.py` executes 6 structured stages (`Configuration & Directories`, `Environment & Dependencies`, `Database Connectivity`, `Ingestion & Validation`, `Transformation & DuckDB Warehouse`, `Regulatory, Weekly & Findings Reports`) with rotating PII-redacting logging to `logs/civicpulse_app.log`:

### Windows (PowerShell)
```powershell
.\.venv\Scripts\python.exe run_pipeline.py --all
# Optional flags:
.\.venv\Scripts\python.exe run_pipeline.py --month 2025-11
.\.venv\Scripts\python.exe run_pipeline.py --force-reprocess --all
.\.venv\Scripts\python.exe run_pipeline.py --db-path data/warehouse/civicpulse.duckdb
```

### Linux / macOS
```bash
.venv/bin/python run_pipeline.py --all
# Optional flags:
.venv/bin/python run_pipeline.py --month 2025-11
.venv/bin/python run_pipeline.py --force-reprocess --all
```

### Task Runners (`run.cmd` / `Makefile`)
```powershell
.\run.cmd pipeline     # Run end-to-end pipeline
.\run.cmd check-db     # Verify DuckDB connectivity
.\run.cmd test         # Run Pytest suite
.\run.cmd lint         # Run Ruff linter
```

---

## 6. Running the Streamlit Dashboard

```powershell
# Windows (PowerShell / VS Code Terminal)
.venv\Scripts\Activate
python -m streamlit run app.py
```

```bash
# Linux / macOS
source .venv/bin/activate
python -m streamlit run app.py
```

Open `http://localhost:8501` in your browser. Append `?mobile=1&zone=ZONE+4` to open the mobile-first zone overdue view directly. (`dashboard/app.py` also remains directly runnable when DuckDB is already initialized.)

---

## 7. Data Security & Privacy

- Raw register CSVs contain `CONSUMER` and `MOBILE` fields. Validation immediately strips all personal information before writing `validated_*.parquet`, `rejected_*.parquet`, `fact_complaints`, `fact_incidents`, reports, or logs.
- Logging uses a PII-redacting filter (`src/utils/logger.py`) for phone numbers and email addresses.
- `.env`, `.duckdb`, `logs/`, and `reports/` generated outputs are excluded in `.gitignore`.

---

## 8. Running Tests & Code Quality Checks

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -m pytest -v
.\.venv\Scripts\python.exe -m ruff check run_pipeline.py src tests scripts dashboard
```

```bash
# Linux / macOS
.venv/bin/python -m pytest -v
.venv/bin/python -m ruff check run_pipeline.py src tests scripts dashboard
```

---

## 9. Docker Build & Deployment

```bash
# Build pipeline image and run end-to-end pipeline
docker build -t civicpulse-pipeline .
docker run --rm -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" -v "$(pwd)/reports:/app/reports" civicpulse-pipeline

# Launch FastAPI REST service & Streamlit dashboard via Docker Compose (ports 8000 & 8501)
docker compose build
docker compose up -d
```

To run the FastAPI service directly in local development (without Docker):
```powershell
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --host 0.0.0.0 --port 8000
# OpenAPI interactive docs: http://localhost:8000/docs
```

On Windows PowerShell, use `${PWD}\data:/app/data`, `${PWD}\logs:/app/logs`, and `${PWD}\reports:/app/reports` for volume mounts.

---

## 10. Repository Structure

```text
CivicPulse/
├── .github/workflows/      # GitHub Actions CI workflow (tests.yml)
├── dashboard/              # Streamlit app (app.py), 8 pages + Mobile View, reusable components
├── data/                   # Data zones (raw, staging, validated, rejected, processed, warehouse)
├── docs/                   # Design doc, data dictionary, decision log, user guide, release notes
├── logs/                   # Rotating application & ingestion run logs
├── reports/                # Management findings, weekly bundles, regulatory snapshots
├── scripts/                # Operational scripts (check_database.py, run_pipeline.py)
├── sql/                    # Documented DuckDB DDL/ELT scripts (schema, facts, dimensions, daily)
├── src/                    # Core ingestion, validation, transformation, analytics, reporting, utils
├── tests/                  # Automated Pytest suites (ingestion, validation, duplicates, SLA, incidents, reports, dashboard)
├── Dockerfile              # Python 3.12-slim container image
├── app.py                  # Root Streamlit entrypoint (auto-bootstraps DuckDB on fresh hosts)
├── docker-compose.yml      # FastAPI & Streamlit dashboard service definitions
├── pyproject.toml          # Project metadata, Pytest & Ruff configuration
├── requirements.txt        # Pinned dependencies
└── run_pipeline.py         # Main 6-stage one-command pipeline entrypoint
```

See [docs/client_review_verification.md](docs/client_review_verification.md) for the **Client Review & Acceptance Verification Guide** (self-service SQL queries, file-by-file reconciliation, idempotent reload proof, and zone leakage spot checks).

Also see [docs/decision_log.md](docs/decision_log.md), [docs/design_document.md](docs/design_document.md), [docs/data_dictionary.md](docs/data_dictionary.md), [docs/brd_compliance_audit.md](docs/brd_compliance_audit.md), [docs/client_questions_day3.md](docs/client_questions_day3.md), and [docs/user_guide.md](docs/user_guide.md) for detailed specifications.
