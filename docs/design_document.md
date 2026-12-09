# CivicPulse Phase 1 – Technical Design Document

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Engineering Partner:** LogicVeda Technologies  
**Reference BRD:** `KshipraJalSeva-BRD-v1.0.pdf` (`LV/DEL/BRD/2026-121`, Section 1, Section 10 & Section 13)  
**Target Milestone:** Day 7 (`1 Dec 2026`) – Design Document Submission & Client Approval  
**Client Contact for Approval:** Rekha Chouhan (Head of Customer Services, KJSL) via Team Workspace  
**Release:** Phase 1 – `v1.0.0`

---

## 1. Purpose & System Architecture

This design document defines how the CivicPulse team implements BRD v1.0 (`R1`–`R30`, Sections 8–12, Annexure A) using a reproducible, PII-free 6-stage ELT and analytics architecture:

1. **Configuration & PII-Safe Logging (`src/utils/config.py`, `src/utils/logger.py`):** Pydantic settings loaded from `.env` / environment variables; relative paths resolved from repository root; rotating logger with PII redaction.
2. **Ingestion & Idempotent Audit (`src/ingestion/load_data.py`, `src/ingestion/run_logger.py`, `run_pipeline.py`):** Discovers `KJSL_complaints_YYYY_MM.csv` files in any order, verifies SHA-256 file checksums so reloading a month causes zero duplicates or overwrites, enforces `rows_read == rows_loaded + rows_rejected`, and logs each run in `ingestion_log` and `logs/ingestion/`.
3. **Validation, Cleaning & Quarantine (`src/validation/schemas.py`, `src/validation/validate_data.py`):** Validates raw structure with Pandera, strips `CONSUMER` and `MOBILE` immediately, executes ordered row-level checks, quarantines rejected/excluded rows into `data/rejected/rejected_<YYYY_MM>.parquet` with explicit `reason_code`s, and records summaries in `data_quality_log` and `reports/data_quality/`.
4. **Transformation & Incident Clustering (`src/transformation/transform.py`, `src/analytics/incident_metrics.py`):** Joins dynamic SLA targets from `KJSL_complaints_targets.csv`, evaluates `24X7` and `WORKING` (`Mon–Sat, 10:00–17:30`, excluding optional `HOLIDAYS_FILE`) SLA clocks, computes open ageing against `AS_OF_TIMESTAMP`, and clusters complaints into 6-hour same-category/zone/locality incidents.
5. **DuckDB Star-Schema Warehouse (`sql/schema.sql`, `sql/fact_tables.sql`, `sql/dimension_tables.sql`, `sql/daily_metrics.sql`, `src/database/create_tables.py`):** Executes documented SQL scripts over `data/processed/*.parquet` and `KJSL_complaints_targets.csv` to materialize all 9 DuckDB tables in `data/warehouse/civicpulse.duckdb`.
6. **Single-Source Measures, Reporting & Dashboard (`src/analytics/`, `sql/analytics/kpi_verification.sql`, `src/reporting/`, `dashboard/`):** Powers immutable monthly regulatory snapshots (`monthly_regulatory_snapshots`), weekly Monday status bundles, the Management Findings Report (`<=6` charts, `<=3` recommendations), and the responsive 8-page Streamlit dashboard + Mobile Zone Engineer Overdue View.

---

## 2. DuckDB Warehouse Tables

`src/database/create_tables.py` (`build_warehouse`) executes the documented SQL scripts in deterministic order:
1. `sql/schema.sql` (audit & immutable snapshot tables, `CREATE TABLE IF NOT EXISTS`)
2. `sql/fact_tables.sql` (materialized from `data/processed/fact_complaints.parquet` and `fact_incidents.parquet`)
3. `sql/dimension_tables.sql` (materialized from `KJSL_complaints_targets.csv` and `fact_complaints.parquet`)
4. `sql/daily_metrics.sql` (derived inside DuckDB from `dim_calendar` and `fact_complaints`)

All warehouse tables are **strictly PII-free** (`CONSUMER` and `MOBILE` never leave the raw CSVs).

### 2.1 Fact Tables (`sql/fact_tables.sql`)

#### `fact_complaints`
- **Grain:** One deduplicated, validated service complaint (`comp_no`).
- **Key:** `comp_no` (`VARCHAR`, unique per retained complaint).
- **Columns:**
  - Identifiers & lineage: `comp_no` (`VARCHAR`), `incident_id` (`VARCHAR`), `reporting_month` (`VARCHAR`), `reg_month` (`VARCHAR`), `source_file` (`VARCHAR`)
  - Timestamps & dates: `reg_dt` (`TIMESTAMP`), `reg_date` (`DATE`), `close_dt` (`TIMESTAMP`), `resolved_dt` (`TIMESTAMP`), `sla_stop_dt` (`TIMESTAMP`), `sla_stop_date` (`DATE`), `sla_due_dt` (`TIMESTAMP`)
  - Normalized attributes: `category` (`VARCHAR`), `raw_category` (`VARCHAR`), `zone_name` (`VARCHAR`), `zone_group` (`VARCHAR`), `locality` (`VARCHAR`), `status` (`VARCHAR`), `primary_source` (`VARCHAR`), `all_sources` (`VARCHAR`), `channel_count` (`INTEGER`)
  - SLA & ageing measures: `time_allowed_hrs` (`INTEGER`), `clock_type` (`VARCHAR`), `sla_resolution_hours` (`DOUBLE`), `raw_resolution_hours` (`DOUBLE`), `is_resolved` (`BOOLEAN`), `is_within_sla` (`BOOLEAN`), `is_late` (`BOOLEAN`), `is_overdue` (`BOOLEAN`), `age_hours` (`DOUBLE`), `ageing_bucket` (`VARCHAR`)
  - Audit & Open Point flags: `is_tz_adjusted` (`BOOLEAN`), `tz_adjustment_note` (`VARCHAR`), `has_resolved_before_reg_anomaly` (`BOOLEAN`), `sla_clock_stop_rule` (`VARCHAR`), `as_of_timestamp` (`TIMESTAMP`)

#### `fact_incidents`
- **Grain:** One 6-hour same-category, same-zone (`zone_name`), same-normalized-locality complaint cluster (`incident_id`).
- **Key:** `incident_id` (`VARCHAR`, e.g., `INC-YYYYMM-NNNNN`).
- **Columns:** `incident_id` (`VARCHAR`), `reporting_month` (`VARCHAR`), `category` (`VARCHAR`), `zone_name` (`VARCHAR`), `zone_group` (`VARCHAR`), `locality` (`VARCHAR`), `first_reg_dt` (`TIMESTAMP`), `last_reg_dt` (`TIMESTAMP`), `complaint_count` (`INTEGER`), `resolved_complaint_count` (`INTEGER`), `pending_complaint_count` (`INTEGER`), `is_burst_main` (`BOOLEAN`, `TRUE` when `complaint_count >= 2`), `incident_status` (`VARCHAR`: `RESOLVED` / `OPEN`), `incident_stop_dt` (`TIMESTAMP`), `duration_hours` (`DOUBLE`), `raw_elapsed_hours` (`DOUBLE`), `time_allowed_hrs` (`INTEGER`), `clock_type` (`VARCHAR`), `is_within_sla` (`BOOLEAN`), `is_late` (`BOOLEAN`), `is_overdue` (`BOOLEAN`), `resolution_rule_applied` (`VARCHAR`).

### 2.2 Dimension Tables (`sql/dimension_tables.sql`)

| Table | Grain & Key | Source | Columns |
| :--- | :--- | :--- | :--- |
| **`dim_category`** | One contract complaint category (`category_id`, `category_name`) | `KJSL_complaints_targets.csv` | `category_id` (`BIGINT`), `category_name` (`VARCHAR`), `time_allowed_hrs` (`INTEGER`), `clock_type` (`VARCHAR`: `WORKING` or `24X7`) |
| **`dim_zone`** | One normalized zone (`zone_id`, `zone_name`) | `fact_complaints.parquet` | `zone_id` (`BIGINT`, `UNALLOCATED` sorted last with rank `999`), `zone_name` (`VARCHAR`), `zone_group` (`VARCHAR`), `is_unallocated` (`BOOLEAN`) |
| **`dim_calendar`** | One calendar day from `MIN(reg_date)` to `MAX(reg_date, sla_stop_date)` (`calendar_date`) | Generated `GENERATE_SERIES` | `calendar_date` (`DATE`), `year_month` (`VARCHAR`), `year_num` (`INTEGER`), `month_num` (`INTEGER`), `day_num` (`INTEGER`), `iso_day_of_week` (`INTEGER`), `day_name` (`VARCHAR`), `is_standard_working_day` (`BOOLEAN`, `ISODOW <= 6`) |

### 2.3 Daily Service Metrics Table (`sql/daily_metrics.sql`)

#### `daily_service_metrics`
- **Grain:** `(metric_date, zone_name, category)` across the full `dim_calendar` × distinct `(zone_name, zone_group, category)` spine.
- **Columns:** `metric_date` (`DATE`), `reporting_month` (`VARCHAR`), `zone_name` (`VARCHAR`), `zone_group` (`VARCHAR`), `category` (`VARCHAR`), `complaints_opened` (`INTEGER`), `complaints_resolved` (`INTEGER`), `opening_backlog` (`INTEGER`), `closing_backlog` (`INTEGER`), `overdue_complaints` (`INTEGER`).
- **Accounting Invariant:** On every row, `opening_backlog + complaints_opened - complaints_resolved == closing_backlog` and `0 <= overdue_complaints <= closing_backlog`.

### 2.4 Audit & Immutable Regulatory Tables (`sql/schema.sql`)

| Table | Primary Key | Purpose | Columns |
| :--- | :--- | :--- | :--- |
| **`ingestion_log`** | `run_id` (`VARCHAR`) | Per-run load audit & SHA-256 idempotency (`R1`–`R3`, `R6`) | `run_id`, `reporting_month`, `file_name`, `file_checksum`, `started_at`, `completed_at`, `duration_seconds`, `rows_read`, `rows_loaded`, `rows_rejected`, `status`, `notes` |
| **`data_quality_log`** | `(run_id, reason_code)` | Per-run rejection counts & up to 3 sample `COMP_NO`s (`R5`, `R7`) | `run_id`, `reporting_month`, `reason_code`, `row_count`, `sample_comp_nos`, `logged_at` |
| **`monthly_regulatory_snapshots`** | `(reporting_month, category)` | Immutable filed monthly return rows; later loads never overwrite filed months (`R23`) | `reporting_month`, `category`, `registered`, `within_time`, `late`, `pending`, `pct_within_time`, `filed_at`, `snapshot_version`, `sla_clock_stop_rule` |

---

## 3. Row-Check Validation Rules & Reason Codes

All validation and quarantine logic is implemented deterministically in `src/validation/schemas.py` and `src/validation/validate_data.py`.

### 3.1 File-Level & Privacy Controls
- **Structural Header Check (`build_raw_structure_schema`):** Verifies presence of all 11 raw columns (`COMP_NO`, `REG_DT`, `CLOSE_DT`, `COMP_TYPE`, `ZONE`, `STATUS`, `SOURCE`, `CONSUMER`, `MOBILE`, `LOCALITY`, `RESOLVED_DT`) before row processing.
- **PII Stripping (Annexure A.3):** `CONSUMER` and `MOBILE` are never copied into `validated_df`, `rejected_df`, Parquet files, DuckDB tables, logs, or reports.
- **Reconciliation Invariant (`R6`):** For every raw file, `rows_read == rows_loaded + rows_rejected` is asserted before committing outputs.

### 3.2 Ordered Row-Check Reason Codes (`REASON_CODE_DESCRIPTIONS`)

Each raw row is evaluated in strict sequential order so the highest-priority rule wins deterministically:

| Order | `reason_code` | Trigger Condition | Handling / BRD Ref |
| :---: | :--- | :--- | :--- |
| **1** | `INVALID_STRUCTURE` | Blank `COMP_NO`, `COMP_TYPE`, `STATUS`, or `SOURCE` | Quarantined (`R4`, `R5`) |
| **2** | `TEST_RECORD` | `COMP_TYPE` normalizes to `TEST` | Quarantined **before** `COMP_NO` deduplication so test twins never shadow genuine complaints (`Rule 6`) |
| **3** | `EXCLUDED_BILLING` | `COMP_TYPE` normalizes to `BILLING` | Quarantined and excluded from all operational/SLA metrics (`Sec 5.2`, `Rule 4`) |
| **4** | `EXCLUDED_TANKER_REQUEST` | `COMP_TYPE` normalizes to `TANKER REQUEST` while `INCLUDE_TANKER_REQUESTS=false` | Quarantined pending client Open Point 5 sign-off (`DEC-05`) |
| **5** | `INVALID_CATEGORY` | `COMP_TYPE` not in `CATEGORY_ALIASES` / allowed categories | Quarantined (`R4`, `R5`) |
| **6** | `INVALID_STATUS` | `STATUS` (uppercased/trimmed) not in `{"OPEN", "IN PROGRESS", "RESOLVED", "CLOSED"}` | Quarantined (`R4`, `R5`) |
| **7** | `INVALID_DATE` | Missing or unparseable `REG_DT`, or non-blank unparseable `CLOSE_DT` / `RESOLVED_DT` across `SUPPORTED_DT_FORMATS` | Quarantined (`R4`, `R5`) |
| **8** | `CLOSE_BEFORE_OPEN` | `CLOSE_DT < REG_DT`; or status in `{"RESOLVED", "CLOSED"}` with blank `CLOSE_DT`; or status in `{"OPEN", "IN PROGRESS"}` with populated `CLOSE_DT` | Quarantined rather than silently corrected (`Sec 7.2`, `R4`, `R5`, `DEC-10`) |
| **9** | `DUPLICATE_RECORD` | `COMP_NO` already seen in `existing_comp_nos` (prior month) or earlier in the same file | Extra row quarantined; retained row aggregates distinct channels into `all_sources` (`" | "` delimited) and `channel_count` (`Sec 8`, `Rule 7`, `DEC-08`) |

### 3.3 Accepted-Row Standardization Rules (In Code, Audited)
- **Category Aliases (`CATEGORY_ALIASES`):** Maps spelling variants (e.g., `Leakage - Main Line`, `Leak`, `No Supply`, `Low Pr.`, `Sewerage Overflow`, `Chamber Overflow`) to the 6 canonical contract categories (`LEAKAGE`, `NO WATER`, `LOW PRESSURE`, `SEWER OVERFLOW`, `CONTAMINATED WATER`, `METER FAULT`).
- **Zone Normalization (`ZONE_ALIASES`):** Maps short/long variants (`Z-01`/`ZONE-1` -> `ZONE 1` ... `Z-12` -> `ZONE 12`). Blank `ZONE` maps to `UNALLOCATED` (never dropped, `Rule 5`). `ZONE 7A` and `ZONE 7B` map to `zone_group = ZONE 7` (`ROLLUP_ZONE7_SUBZONES=false` preserves sub-zones while allowing group rollup, `DEC-04`).
- **Locality Normalization (`LOCALITY_ALIASES`):** Collapses whitespace/casing and known spelling variants (e.g., `NANA KHEDA` -> `Nanakheda`); blanks become `Unknown`.
- **September 2026 UTC-to-IST Offset (`DEC-06`):** When `NORMALIZE_SEPTEMBER_UTC_OFFSET=true` and `reporting_month == "2026-09"`, `reg_dt`, `close_dt`, and `resolved_dt` are shifted by `+05:30` with `is_tz_adjusted=True` and `tz_adjustment_note='UTC_TO_IST_PLUS_0530'`.

---

## 4. Measures as the Team Understands Them

All measures are defined once in centralized SQL/analytics modules (`src/analytics/` and verified in `sql/analytics/kpi_verification.sql`) so the dashboard and regulatory/weekly reports return identical figures (`R10`, `R28`):

1. **Complaint Cohort & Counts (`R11`, `Rule 1`):** Each complaint belongs to the month of `reg_dt` (`reg_month` / `reporting_month`). Statuses `RESOLVED` and `CLOSED` are treated as resolved (`is_resolved=TRUE`); `OPEN` and `IN PROGRESS` are pending (`is_resolved=FALSE`).
2. **SLA Clocks & Targets (`R18`, `R19`, `R21`, `Rule 3`):**
   - `time_allowed_hrs` and `clock_type` are loaded dynamically from `KJSL_complaints_targets.csv` (zero hardcoded thresholds).
   - `24X7` categories (`NO WATER` 12h, `SEWER OVERFLOW` 8h, `CONTAMINATED WATER` 24h) accrue continuous elapsed hours.
   - `WORKING` categories (`LEAKAGE` 24h, `LOW PRESSURE` 48h, `METER FAULT` 72h) count only Monday–Saturday `10:00–17:30` (excluding dates in `HOLIDAYS_FILE` if provided).
3. **SLA Clock Stop (`R12`, Open Point 1 / `DEC-01`):** Controlled by `SLA_CLOCK_STOP` (`close_dt` provisional default; also supports `resolved_dt` and `resolved_dt_if_valid_else_close_dt`).
4. **Resolution Time & Compliance (`R12`, `R13`, `Rule 8`):**
   - `median_resolution_hours` (`MEDIAN(sla_resolution_hours)`) and `p90_resolution_hours` (`QUANTILE_CONT(sla_resolution_hours, 0.90)`) over resolved complaints.
   - `sla_compliance_pct = ROUND(100.0 * within_sla_count / NULLIF(sla_evaluated_count, 0), 1)` (1 decimal place on dashboard; whole-number `ROUND(...)` in the Monthly Regulator Return).
5. **Backlog, Overdue & Ageing (`R14`, `R20`, `DEC-11`):**
   - Daily `opening_backlog`, `closing_backlog`, and `overdue_complaints` in `daily_service_metrics`.
   - Open age evaluated against `AS_OF_TIMESTAMP` (`2026-11-01 00:00:00` default for the historical 12-month dataset) into buckets `0-24h`, `24-48h`, `48-72h`, `3-7d`, `>7d`.
   - Overdue list ordered oldest first (`ORDER BY reg_dt ASC, comp_no ASC`).
6. **6-Hour Incident Clustering (`R15`–`R17`, Open Point 2 / `DEC-02`):**
   - Complaints sharing `(category, zone_name, locality)` where consecutive registrations are within `INCIDENT_WINDOW_HOURS` (`6.0` hours) form one `incident_id`.
   - `INCIDENT_RESOLUTION_RULE=last_resolved` (provisional default per R17: resolved only when all constituent complaints are resolved; `first_resolved` also supported).
7. **Monthly Regulator Return & Weekly Status (`R22`–`R24`, `KJSL_report_formats.pdf`):**
   - Monthly Return tracks cohort `registered`, `within_time`, `late`, `pending`, and whole-number `pct_within_time`, locked into `monthly_regulatory_snapshots` once filed.
   - Weekly Complaint Status summarizes `brought_fwd`, `registered`, `resolved`, `pending`, `beyond_time`, and burst-main `remarks` by zone.

---

## 5. Measurable Targets & Risks

### 5.1 Measurable Targets (BRD Section 10 & Section 12)
- **Clean-machine rebuild:** `python run_pipeline.py --all` rebuilds Parquet, DuckDB warehouse, regulatory snapshots, weekly bundle, and findings report in one command without editing raw files (`Acceptance #8`).
- **Exact row accounting:** `rows_read == rows_loaded + rows_rejected` on every file (`31,845 == 26,634 + 5,211` on the 12-month dataset, `Acceptance #1`).
- **Idempotency:** Reloading any already-loaded month produces `SKIPPED_ALREADY_LOADED` with zero duplicate rows (`Acceptance #2`).
- **Zero PII:** `0` `CONSUMER`/`MOBILE` columns and `0` 10-digit phone strings across Parquet, DuckDB, reports, and logs (`Acceptance #7`).
- **Interactive responsiveness:** Dashboard filter updates compute from pre-materialized DuckDB tables within `< 2` seconds (`R27`).

### 5.2 Key Risks & Mitigations
| Risk | Impact | Mitigation |
| :--- | :--- | :--- |
| **Open Point 1 (`RESOLVED_DT` anomaly, `DEC-01`)** | `RESOLVED_DT` is absent Nov–Mar and `CLOSE_DT - 72h` (often `< REG_DT`) Apr–Oct; using it blindly yields negative/invalid durations. | Default `SLA_CLOCK_STOP=close_dt`, flag `has_resolved_before_reg_anomaly`, label metrics **Provisional (Open Point 1)**, and keep toggleable pending RC/SJ sign-off. |
| **Open Point 5 & 3 (`TANKER REQUEST` / Historical Targets, `DEC-03`, `DEC-05`)** | Including un-targeted tanker requests or assuming historical targets would skew SLA % denominators. | Quarantine `TANKER REQUEST` (`EXCLUDED_TANKER_REQUEST`) behind `INCLUDE_TANKER_REQUESTS=false`; load `KJSL_complaints_targets.csv` dynamically with zero hardcoded limits. |
| **Open Point 6 (Sept 2026 `-05:30` shift, `DEC-06`)** | Without normalization, Sept 2026 overnight hours shift `WORKING`-clock SLA eligibility. | Apply `+05:30` shift in code behind `NORMALIZE_SEPTEMBER_UTC_OFFSET=true` with explicit audit flag `is_tz_adjusted`. |
| **Missing Public Holiday List (`DEC-07`)** | `WORKING` clock excludes Sun but cannot exclude unlisted public holidays yet. | Provide `HOLIDAYS_FILE` setting so client-supplied dates take effect immediately on rebuild without code changes. |
| **Regulator vs Internal Restatement (`R23`)** | Reloading/later months could alter previously filed monthly regulator figures. | Persist filed cohorts in `monthly_regulatory_snapshots` and never overwrite existing `(reporting_month, category)` rows. |

---

## 6. Day 7 Design Document Approval

| Role | Name | Organisation | Status | Date |
| :--- | :--- | :--- | :--- | :--- |
| **Team Lead** | Project Team Lead | LogicVeda Technologies | Prepared & Submitted | |
| **Client Contact** | Rekha Chouhan (Head of Customer Services) | Kshipra Jal Seva Limited (KJSL) | Pending Client Review (Team Workspace) | |
