# How to Run CivicPulse Phase 1

This guide walks through running the complete CivicPulse pipeline, analytics warehouse, automated tests, and 8-page Streamlit dashboard in **VS Code** or from a fresh clone of the GitHub repository.

---

## Quick Start: Run on VS Code (Windows Terminal)

Open the project folder in VS Code (`File → Open Folder...`), open the integrated terminal (`Ctrl + ~`), and run these 4 steps:

**Step 1. Enter the repository folder** (replace the path with your local clone location):
```powershell
cd "<path-to>\CivicPulse Phase 1 Data Foundation and Service Analytics"
```

**Step 2. Check the folder contents:**
```powershell
dir
```
Confirm you see:
- `app.py`
- `requirements.txt`
- `.venv` (created in Section 3 below if cloning fresh)
- `README.md`

**Step 3. Activate the virtual environment:**
```powershell
.venv\Scripts\Activate
```
*(If PowerShell blocks `Activate.ps1`, run `.\.venv\Scripts\python.exe -m streamlit run app.py` directly instead of activating.)*

**Step 4. Run Streamlit:**
```powershell
python -m streamlit run app.py
```

Open **`http://localhost:8501`** in your browser. On a fresh clone, `app.py` automatically builds `data/warehouse/civicpulse.duckdb` and all 12 immutable monthly snapshots from the tracked PII-free Parquet files under `data/processed/` before rendering the dashboard.

---

## 1. Prerequisites

- **Python:** `3.11` or `3.12` (`>=3.11,<3.13`)
- **Git:** To clone the repository
- **Docker & Docker Compose (optional):** To run inside containers

---

## 2. Clone the Repository & Enter the Project Folder

> **Important:** Always run all commands **from inside the repository root folder**.

```powershell
git clone -b develop https://github.com/pranavingole1425/CivicPulse-Phase-1-Data-Foundation-and-Service-Analytics.git
cd CivicPulse-Phase-1-Data-Foundation-and-Service-Analytics
```

---

## 3. Create `.venv` & Install Dependencies

### Windows (PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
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

## 4. Run the Pipeline

The GitHub repository includes the **PII-free processed dataset** (`data/processed/validated_complaints.parquet`, `fact_complaints.parquet`, `fact_incidents.parquet`) and contract SLA targets (`data/raw/KJSL_complaints_targets.csv`) so the project runs out of the box without exposing consumer names or phone numbers.

### Option A: Run Immediately with the Included Repository Dataset
Rebuilds the DuckDB warehouse (`data/warehouse/civicpulse.duckdb`), immutable regulatory snapshots, weekly status reports, and Management Findings Report:

**Windows (PowerShell):**
```powershell
.\.venv\Scripts\python.exe run_pipeline.py --all
```

**Linux / macOS:**
```bash
.venv/bin/python run_pipeline.py --all
```

### Option B: Run Full Raw CSV Ingestion (When Supplying Monthly CSVs)
Place monthly files named `KJSL_complaints_YYYY_MM.csv` inside `data/raw/` alongside `KJSL_complaints_targets.csv`, then run:

```powershell
# Ingest all discovered monthly CSVs end-to-end
.\.venv\Scripts\python.exe run_pipeline.py --all

# Or ingest a single reporting month
.\.venv\Scripts\python.exe run_pipeline.py --month 2025-11

# Force reprocess an approved correction
.\.venv\Scripts\python.exe run_pipeline.py --month 2026-09 --force-reprocess
```

> **Windows Task Runner Shortcut:** You can also use `.\run.cmd pipeline`, `.\run.cmd check-db`, `.\run.cmd test`, and `.\run.cmd lint`.

---

## 5. Launch the Interactive Streamlit Dashboard

### Windows (PowerShell / VS Code Terminal)
```powershell
.venv\Scripts\Activate
python -m streamlit run app.py
```
*(Or without activating: `.\.venv\Scripts\python.exe -m streamlit run app.py`.)*

### Linux / macOS
```bash
.venv/bin/python -m streamlit run app.py
```

> **Note:** `app.py` is the root entrypoint (also used for Streamlit Community Cloud deployments) and delegates to `dashboard/app.py`. Running `streamlit run dashboard/app.py` works identically when the DuckDB warehouse is already built.

Open **`http://localhost:8501`** in your browser.
- Use the left sidebar to switch across **Pages 1–8** and filter by date range, reporting month, complaint category, or zone.
- Open **`http://localhost:8501/?mobile=1&zone=ZONE+4`** (or select **Mobile Zone Engineer View** in the sidebar) to view a single zone's oldest overdue complaints first.

---

## 6. Verify Tests, Database Health & Code Quality

### Windows (PowerShell)
```powershell
.\.venv\Scripts\python.exe scripts/check_database.py
.\.venv\Scripts\python.exe -m ruff check run_pipeline.py src tests scripts dashboard
.\.venv\Scripts\python.exe -m pytest -v
```

### Linux / macOS
```bash
.venv/bin/python scripts/check_database.py
.venv/bin/python -m ruff check run_pipeline.py src tests scripts dashboard
.venv/bin/python -m pytest -v
```

---

## 7. Run with Docker (Optional)

### Run the Pipeline Container
```bash
docker build -t civicpulse-pipeline .
docker run --rm -v "$(pwd)/data:/app/data" -v "$(pwd)/logs:/app/logs" -v "$(pwd)/reports:/app/reports" civicpulse-pipeline
```

### Run the FastAPI Service & Streamlit Dashboard via Docker Compose
```bash
docker compose build
docker compose up -d
```
Access the containerized services at:
- **FastAPI REST API & Swagger Docs:** `http://localhost:8000/docs` (`/health`, `/ready`, `/api/v1/*`)
- **Streamlit Dashboard:** `http://localhost:8501`

To run the FastAPI server directly without Docker:
```powershell
.\.venv\Scripts\python.exe -m uvicorn src.api.app:app --host 0.0.0.0 --port 8000
```

---

## 8. Common Issues & Fixes

| Issue | Fix |
| :--- | :--- |
| `can't open file 'C:\Users\...\run_pipeline.py': No such file or directory` | `cd` into the cloned `CivicPulse-Phase-1-Data-Foundation-and-Service-Analytics` directory first. |
| `Activate.ps1 cannot be loaded because running scripts is disabled` | Invoke `.\.venv\Scripts\python.exe` directly or use `.\run.cmd pipeline` instead of activating `.ps1`. |
| `DuckDB warehouse not found` when opening Streamlit | Run `python -m streamlit run app.py` (auto-builds from tracked Parquet files) or run `.\.venv\Scripts\python.exe run_pipeline.py --all`. |
| DuckDB lock error | Close any other running Streamlit / DuckDB process or pass `--db-path <other-file.duckdb>`. |
