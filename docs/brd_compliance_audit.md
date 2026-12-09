# CivicPulse Phase 1 – BRD Compliance & Release Audit (`v1.0.0`)

**Reference:** `KshipraJalSeva-BRD-v1.0.pdf` (`LV/DEL/BRD/2026-121`), `KJSL_report_formats.pdf`  
**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Release:** `v1.0.0`  

---

## 1. Functional & Engineering Requirements (R1–R30)

| Ref | Requirement Summary | Implementation & Evidence | Status |
| :--- | :--- | :--- | :--- |
| **R1** | Load 12 monthly CSVs independently in any order without code changes | `src/ingestion/load_data.py` (`discover_monthly_files`, `ingest_month`, `ingest_all_months`), `run_pipeline.py --month` / `--all` | **PASS** |
| **R2** | Idempotent reloading (checksum check, no duplicates/overwrites) | SHA-256 checksum check in `ingest_month`; verified by `tests/test_ingestion.py` (`SKIPPED_ALREADY_LOADED`) | **PASS** |
| **R3** | Per-run ingestion log (`file_name`, counts, duration, status) | `src/ingestion/run_logger.py` writes `ingestion_log` in DuckDB and rotating JSON/text logs | **PASS** |
| **R4** | Validate structure, date formats/sequences (`CLOSE_DT >= REG_DT`), categories, zones, statuses | `src/validation/schemas.py`, `src/validation/validate_data.py` (`tests/test_validation.py`) | **PASS** |
| **R5** | Quarantine failed/excluded rows with explicit reason codes | `rejected_*.parquet` + `data_quality_log` (`EXCLUDED_BILLING`, `EXCLUDED_TANKER_REQUEST`, `DUPLICATE_RECORD`, `CLOSE_BEFORE_OPEN`, `TEST_RECORD`) | **PASS** |
| **R6** | Mandatory reconciliation (`rows_read == rows_loaded + rows_rejected`) | Enforced in `ingest_month`; verified on 12-month dataset (`31,845 == 26,634 + 5,211`) | **PASS** |
| **R7** | Monthly data quality summary with sample `COMP_NO` examples | `reports/data_quality/data_quality_note.md`, `data_quality_summary.csv`, `data_quality_log`, Dashboard Page 8 | **PASS** |
| **R8** | Star schema built from documented SQL over Parquet (DuckDB) | `sql/schema.sql`, `sql/dimension_tables.sql`, `sql/fact_tables.sql` via `src/database/create_tables.py` | **PASS** |
| **R9** | Daily service metrics (`opened`, `resolved`, `opening_backlog`, `closing_backlog`, `overdue`) | `sql/daily_metrics.sql` (`34,290` rows); invariant verified in `tests/test_sla.py` (`0` mismatches) | **PASS** |
| **R10** | Single central SQL definition for every KPI/measure | `src/analytics/{complaint,sla,backlog,incident,quality}_metrics.py` + `sql/analytics/kpi_verification.sql` | **PASS** |
| **R11** | Complaints registered, resolved, open by day, type, and zone | `get_complaint_kpis`, `get_monthly_complaint_trend`, `get_category_distribution`, `get_sla_by_zone` | **PASS** |
| **R12** | Median & P90 resolution hours; configurable clock stop (Open Point 1) | `SLA_CLOCK_STOP` (`close_dt` default, `resolved_dt`, `resolved_dt_if_valid_else_close_dt`) in `config.py` / `transform.py` | **PASS** |
| **R13** | SLA compliance % by category and zone | `get_sla_kpis`, `get_sla_by_category`, `get_sla_by_zone` (`75.8%` overall provisional) | **PASS** |
| **R14** | Daily open backlog and open complaint ageing | `get_backlog_kpis`, `get_ageing_breakdown` (`0-24h`, `24-48h`, `48-72h`, `3-7d`, `>7d`), `get_daily_backlog_trend` | **PASS** |
| **R15** | 6-hour same-category/zone/locality incident grouping | `assign_incidents` in `src/analytics/incident_metrics.py` (`25,024` incidents, `1,512` clusters) | **PASS** |
| **R16** | Independent complaint-level and incident-level measures | Verified in `tests/test_incidents.py` (`test_incident_sql_measures_and_breakdowns`) | **PASS** |
| **R17** | Configurable incident resolution rule (Open Point 2) | `INCIDENT_RESOLUTION_RULE` (`last_resolved` default vs `first_resolved`) | **PASS** |
| **R18** | Dynamic SLA limits from `KJSL_complaints_targets.csv` | `load_sla_targets` in `src/transformation/transform.py` (zero hardcoded thresholds) | **PASS** |
| **R19** | `24X7` vs `WORKING` (Mon–Sat 10:00–17:30) SLA clocks | `compute_working_hours` & `add_working_hours` in `src/transformation/transform.py` | **PASS** |
| **R20** | Overdue list ordered oldest first by zone | `get_overdue_complaints` (`ORDER BY reg_dt ASC, comp_no ASC`), Page 5 & Mobile View | **PASS** |
| **R21** | Configurable public holiday exclusion (`WORKING` clock) | `HOLIDAYS_FILE` + `load_holidays` in `src/transformation/transform.py` (`tests/test_sla.py`) | **PASS** |
| **R22** | Monthly Regulator Return (`KJSL_report_formats.pdf` Page 2, whole-number %) | `src/reporting/monthly_return.py` (`12` monthly CSV/XLSX/PDF bundles + `_by_zone.csv`) | **PASS** |
| **R23** | Immutable filed monthly snapshots | `monthly_regulatory_snapshots` + `reports/regulatory/snapshots/*.json` (`tests/test_reports.py`) | **PASS** |
| **R24** | Zone-wise monthly breakdown & Weekly Complaint Status with burst remarks | `compute_monthly_zone_breakdown`, `generate_weekly_report` (`weekly_complaint_status_2026-10-31.{csv,xlsx,pdf}`) | **PASS** |
| **R25–R28** | Responsive 8-page dashboard, interactive filters, SQL parity, Mobile Zone View | `dashboard/app.py`, `dashboard/pages/*.py`, `dashboard/components/*.py` (`tests/test_dashboard.py`) | **PASS** |
| **R29–R30** | Management Findings Report (<=6 charts, <=3 recommendations, no invented causes) | `src/reporting/findings_report.py` -> `KJSL_Management_Findings_Report.{md,pdf}` + `6` HTML charts | **PASS** |

---

## 2. Privacy, Security & Open Points Verification

- **PII Stripping Verified (`tests/test_reports.py::test_live_warehouse_parquet_reports_and_logs_contain_zero_pii`):**
  - `CONSUMER` and `MOBILE` are dropped during validation before writing Parquet, DuckDB tables, logs, reports, or dashboard views.
  - Automated scan confirmed `0` PII columns and `0` 10-digit phone numbers across all `15` processed Parquet files, `13` rejected Parquet files, `9` DuckDB tables, `reports/`, and `logs/`.
  - `.dockerignore` excludes `data/raw/*` so raw complaint CSVs are never baked into Docker images.
- **Open Points Isolated Behind `.env` (`docs/decision_log.md`):**
  - `DEC-01`..`DEC-11` cover `SLA_CLOCK_STOP`, `INCIDENT_RESOLUTION_RULE`, `TARGETS_FILE`, `ROLLUP_ZONE7_SUBZONES` + `UNALLOCATED`, `INCLUDE_TANKER_REQUESTS`, `NORMALIZE_SEPTEMBER_UTC_OFFSET`, `HOLIDAYS_FILE`, and `AS_OF_TIMESTAMP`.
