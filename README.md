# CivicPulse – Phase 1: Data Foundation and Service Analytics

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Engineering Partner:** LogicVeda Technologies  
**Current Milestone:** Week 1 – Repository and Environment Setup

---

## 1. Project Overview

CivicPulse is a Python and DuckDB-based data foundation and service analytics platform designed for water and sewer utility operations at Kshipra Jal Seva Limited (KJSL), Ujjain.

> **Current Status (Week 1):** Only the repository structure, Python environment, configuration loader, logging utility, DuckDB connection layer, baseline tests, Docker base setup, CI workflow, and team documentation are implemented. All domain pipelines, schemas, KPIs, and dashboard visualizations are **planned** for subsequent milestones.

---

## 2. Project Objectives & Roadmap

| Component | Target Milestone | Current Status |
| :--- | :--- | :--- |
| Repository structure, venv, config, logging, DuckDB health check, CI | Week 1 | **Implemented** |
| Monthly complaint CSV ingestion, duplicate prevention & run logs | Upcoming (Member 1) | Planned |
| Row-level validation (Pandera) & rejection reason codes | Upcoming (Member 2) | Planned |
| DuckDB + Parquet warehouse (dimensions, facts, daily tables) | Upcoming (Members 1 & 3) | Planned |
| Centralized KPI & SLA calculations (complaint & incident level) | Upcoming (Member 3) | Planned |
| Interactive Streamlit dashboard & Plotly visualizations | Upcoming (Member 4) | Planned (placeholder `dashboard/app.py` only) |
| Management findings & regulatory data quality reports | Upcoming (Members 2 & 4) | Planned |

---

## 3. Technology Stack

- **Language:** Python `>=3.11, <3.13` (verified on Python `3.12.10`)
- **Analytical Database & Storage:** DuckDB, Apache Parquet (`pyarrow`)
- **Data Processing & Validation:** Pandas, Polars, NumPy, Pandera
- **Configuration & Logging:** `python-dotenv`, Pydantic, Python `logging` (with PII redaction filter)
- **Visualization & UI:** Streamlit, Plotly
- **Quality, Testing & Packaging:** Pytest, Ruff, Docker, Docker Compose, GitHub Actions

---

## 4. Folder Structure

```text
CivicPulse/
├── .github/workflows/      # GitHub Actions CI workflows (tests.yml)
├── config/                 # Configuration templates / future rule configs
├── dashboard/              # Streamlit app entrypoint (placeholder), pages/, components/
├── data/                   # Local data zones (gitignored: raw, staging, validated, rejected, processed, warehouse)
├── docs/                   # Audit report, Git workflow, team guide, completion report
├── logs/                   # Application & ingestion run logs (gitignored)
├── reports/                # Management, regulatory, and data quality outputs (gitignored)
├── scripts/                # Operational utility scripts (check_database.py)
├── sql/                    # Planned SQL DDL/analytics scripts (schema, dimensions, facts, daily, analytics)
├── src/
│   ├── analytics/          # Planned KPI & SLA analytics modules
│   ├── database/           # DuckDB connection utility (connection.py)
│   ├── ingestion/          # Planned CSV ingestion & deduplication
│   ├── reporting/          # Planned management & regulatory reporting
│   ├── transformation/     # Planned staging-to-warehouse transforms
│   ├── utils/              # Centralized config (config.py) & logger (logger.py)
│   └── validation/         # Planned Pandera/row-level validation
├── tests/                  # Pytest suites (test_environment.py + domain test packages)
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── docker-compose.yml
├── pyproject.toml
├── README.md
└── requirements.txt
```

---

## 5. Python Setup & Dependency Installation

### Windows (PowerShell / CMD)

```powershell
# 1. Create virtual environment using Python 3.12 (or 3.11)
python -m venv .venv

# 2. Activate virtual environment
.\.venv\Scripts\activate

# 3. Upgrade pip
python -m pip install --upgrade pip

# 4. Install dependencies
pip install -r requirements.txt
```

### Linux / macOS

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

---

## 6. Environment Configuration

Copy `.env.example` to `.env` and adjust values for your local environment:

```powershell
Copy-Item .env.example .env
```

All paths and runtime settings are loaded via `src/utils/config.py`. Never commit `.env` or real consumer data to Git.

---

## 7. Database Health Check

Verify DuckDB connectivity and execute a basic SQL query:

```powershell
python scripts/check_database.py
```

Expected output starts with `[OK] DuckDB connected successfully`.

---

## 8. Running Tests & Code Quality Checks

```powershell
# Run all Pytest checks
pytest -v

# Run Ruff linter and formatting verification
ruff check src tests scripts dashboard
ruff format --check src tests scripts dashboard
```

---

## 9. Docker Base Setup

`Dockerfile` and `docker-compose.yml` provide the base container environment with persistent volume mounts for `data/`, `logs/`, `reports/`, and `config/`.

```powershell
docker compose build
docker compose up -d
```

> **Note:** Docker Desktop is not installed on the initial setup host, so container build/startup must be verified in an environment with Docker available before deployment milestones.

---

## 10. Git Collaboration

See [docs/git_workflow.md](docs/git_workflow.md) and [docs/team_development_guide.md](docs/team_development_guide.md) for:
- Branch strategy (`main`, `develop`, `feature/ingestion`, `feature/validation`, `feature/analytics`, `feature/dashboard`).
- Folder ownership across the four team members.
- Pull request, conflict resolution, and PII protection rules.
