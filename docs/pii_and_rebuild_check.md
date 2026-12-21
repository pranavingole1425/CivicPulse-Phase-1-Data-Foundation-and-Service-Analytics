# CivicPulse Phase 1 – PII Audit & One-Command Rebuild Check

**Date:** 2026-12-21  
**Result:** **PASS** (zero personal data outside `data/raw/`; full warehouse rebuild succeeded with zero errors)

## 1. Personal Data (PII) Audit Outside `data/raw/`

- **Personal fields present in raw CSVs (`data/raw/KJSL_complaints_20*.csv`):** `CONSUMER` and `MOBILE` (plus non-personal fields `COMP_NO`, `REG_DT`, `CLOSE_DT`, `COMP_TYPE`, `ZONE`, `STATUS`, `SOURCE`, `LOCALITY`, `RESOLVED_DT`). Raw reference sets checked in memory only: `81` distinct `CONSUMER` names (`>= 5` chars) and `30,945` distinct `MOBILE` numbers.
- **No `ADDRESS`, `EMAIL`, or `AADHAAR` columns** exist in the raw CSVs.
- **Scan results across outputs and repo folders outside `data/raw/`:**

| Location | Scope Checked | PII Column Hits | Phone/Email Regex Hits | Raw `CONSUMER` Name Hits | Status |
| :--- | :--- | ---: | ---: | ---: | :---: |
| `data/processed/` | 16 Parquet files | 0 | 0 | 0 | **PASS** |
| `data/rejected/` | 13 Parquet files | 0 | 0 | 0 | **PASS** |
| `data/validated/` | 27 cleaned/manifest files | 0 | 0 | 0 | **PASS** |
| `data/warehouse/civicpulse.duckdb` | 14 tables | 0 | 0 | 0 | **PASS** |
| `reports/` | 46 `.csv`/`.md`/`.json`/`.html` files | N/A | 0 | N/A | **PASS** |
| `logs/` | 251 log/text files | N/A | 0 | N/A | **PASS** |
| `sql/` | All `.sql` files | 0 | 0 | N/A | **PASS** |

- **Codebase field-name hits (all benign, zero personal data exposed):**
  - `src/` (8 hits): `src/validation/schemas.py` (`CONSUMER`, `MOBILE` raw header validation), `src/validation/validate_data.py` & `src/validation/clean_csv.py` (stripping docstrings/notes), `src/utils/logger.py` (redaction comments), `src/reporting/monthly_return.py` (report heading `"MONTHLY RETURN OF CONSUMER COMPLAINTS"`).
  - `dashboard/` (11 hits): UI labels/routes for `"Mobile Zone Engineer View"` (`?mobile=1`) and the privacy notice `"Consumer names and mobile numbers are excluded."` in `dashboard/pages/backlog_management.py`.

## 2. One-Command Pipeline Rebuild Verification

- **Steps executed:**
  1. Deleted `data/warehouse/civicpulse.duckdb` (confirmed `Test-Path` returned `False`).
  2. Ran `.\.venv\Scripts\python.exe run_pipeline.py --all`.
- **Outcome:** Exit code `0`, **`Overall Status: SUCCESS | Total Duration: 50.045s`**, zero errors:
  - Stage 1 (`Configuration & Directories`, `0.019s`): `env=development, warehouse=civicpulse.duckdb, sla_stop=resolved_dt_client`
  - Stage 2 (`Environment & Dependencies`, `3.098s`): Python `3.12.10`, 12 packages & 16 project modules verified
  - Stage 3 (`Database Connectivity`, `0.101s`): DuckDB `v2.0.1`
  - Stage 4 (`Ingestion & Validation`, `15.994s`): 12 months processed (`skipped=0`), `read=31845`, `loaded=26634`, `rejected=5211` (`0` diff)
  - Stage 5 (`Transformation & DuckDB Warehouse`, `6.958s`): `fact_complaints=26634`, `fact_incidents=25024`, `fact_tanker_requests=1249`, `dim_category=6`, `dim_zone=15`, `dim_calendar=378`, `daily_service_metrics=34020`
  - Stage 6 (`Regulatory, Weekly & Findings Reports`, `23.869s`): 12 immutable snapshots restored from `reports/regulatory/snapshots/*.json`, 12 monthly bundles exported, weekly bundle exported, findings report generated (`6` charts)
