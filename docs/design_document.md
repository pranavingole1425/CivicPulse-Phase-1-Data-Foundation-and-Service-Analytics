# CivicPulse Phase 1 – Technical Design Document

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Release:** Phase 1 – `v1.0.0`

## 1. System Architecture
CivicPulse follows a decoupled 6-stage ELT and analytics architecture:
1. **Configuration & Logging (`src/utils/config.py`, `src/utils/logger.py`)**: Pydantic settings loaded from `.env` / environment variables; PII-redacting rotating logger.
2. **Ingestion & Audit (`src/ingestion/load_data.py`, `src/ingestion/run_logger.py`)**: Discovers `KJSL_complaints_YYYY_MM.csv` files, computes SHA-256 checksums for idempotency, enforces `rows_read == rows_loaded + rows_rejected`, and logs runs into DuckDB `ingestion_log` and `data_quality_log`.
3. **Validation & Cleaning (`src/validation/schemas.py`, `src/validation/validate_data.py`)**: Pandera structural validation, PII stripping (`CONSUMER`, `MOBILE` dropped), rejection of `TEST` rows prior to `COMP_NO` deduplication, exclusion of `BILLING` and `TANKER REQUEST` (configurable), normalization of categories/zones/localities/statuses, and `+05:30` UTC-to-IST adjustment for September 2026 (`DEC-06`).
4. **Transformation & Incident Grouping (`src/transformation/transform.py`, `src/analytics/incident_metrics.py`)**: Joins dynamically loaded SLA targets (`KJSL_complaints_targets.csv`), evaluates Mon–Sat 10:00–17:30 working-hours and 24x7 clocks, computes open age/overdue flags as of `AS_OF_TIMESTAMP`, and clusters complaints into 6-hour same-type/zone/locality incidents.
5. **Warehouse (`sql/schema.sql`, `fact_tables.sql`, `dimension_tables.sql`, `daily_metrics.sql`, `src/database/create_tables.py`)**: Materializes Parquet outputs into DuckDB fact, dimension, and daily backlog tables.
6. **Analytics, Reporting & Dashboard (`src/analytics/`, `src/reporting/`, `dashboard/`)**: Single-source SQL queries power immutable regulatory snapshots (`monthly_regulatory_snapshots`), weekly status bundles, the Management Findings Report, and the 8-page Streamlit dashboard + Mobile Zone Engineer View.

## 2. Configurable Open Points Isolation
All unresolved BRD client questions are documented in [docs/decision_log.md](decision_log.md) and isolated behind `.env` settings (`SLA_CLOCK_STOP`, `INCIDENT_RESOLUTION_RULE`, `INCLUDE_TANKER_REQUESTS`, `NORMALIZE_SEPTEMBER_UTC_OFFSET`, `ROLLUP_ZONE7_SUBZONES`, `HOLIDAYS_FILE`, `AS_OF_TIMESTAMP`).
