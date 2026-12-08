# CivicPulse Phase 1 – User Guide

## 1. Rebuilding the Pipeline
Place monthly KJSL register CSVs (`KJSL_complaints_YYYY_MM.csv`) and `KJSL_complaints_targets.csv` in `data/raw/`, then run:
```powershell
.\.venv\Scripts\python.exe run_pipeline.py --all
```
To ingest a single new month:
```powershell
.\.venv\Scripts\python.exe run_pipeline.py --month 2026-10
```
To reprocess an approved correction for an existing month:
```powershell
.\.venv\Scripts\python.exe run_pipeline.py --month 2026-09 --force-reprocess
```

## 2. Launching the Dashboard
```powershell
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py
```
- **Global Sidebar Filters**: Filter by registration date range, reporting month, complaint category, zone, or toggle Zone 7A/7B rollup.
- **Pages 1–8**: Navigate across Executive Overview, Zone Performance, Complaint Analysis, SLA Performance, Backlog Management (oldest overdue first), Incident Analysis, Regulatory Reports (CSV/XLSX/PDF downloads), and Data Quality.
- **Mobile Zone Engineer View**: Select `Mobile Zone Engineer View` (or open `?mobile=1&zone=ZONE+4`) to view a single zone's oldest overdue complaints first without displaying other zones.

## 3. Reviewing Generated Reports
- **Management Findings Report**: `reports/management/KJSL_Management_Findings_Report.md` (with 6 interactive HTML charts in `reports/management/charts/`).
- **Weekly Complaint Status**: `reports/management/weekly_complaint_status_<YYYY-MM-DD>.{csv,xlsx,pdf}`.
- **Monthly Regulatory Returns & Immutable Snapshots**: `reports/regulatory/monthly_return_<YYYY-MM>.{csv,xlsx,pdf}` and `reports/regulatory/snapshots/`.
