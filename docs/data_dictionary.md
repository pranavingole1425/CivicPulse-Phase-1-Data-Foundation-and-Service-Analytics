# CivicPulse Phase 1 – Data Dictionary

All analytical tables in `data/warehouse/civicpulse.duckdb` and `data/processed/*.parquet` are strictly **PII-free** (`CONSUMER` and `MOBILE` are never stored).

## 1. `fact_complaints`
| Column | Type | Description |
| :--- | :--- | :--- |
| `comp_no` | `VARCHAR` | Unique complaint identifier (deduplicated across channels) |
| `incident_id` | `VARCHAR` | 6-hour incident group ID (`INC-YYYYMM-NNNNN`) |
| `reporting_month` | `VARCHAR` | Source register month (`YYYY-MM`) |
| `reg_dt` / `reg_date` | `TIMESTAMP` / `DATE` | Cleaned registration timestamp/date (Sept 2026 normalized `+05:30`) |
| `close_dt` | `TIMESTAMP` | Closure timestamp (`NULL` if open) |
| `resolved_dt` | `TIMESTAMP` | Raw resolved timestamp (observed anomaly documented in `DEC-01`) |
| `sla_stop_dt` | `TIMESTAMP` | Active SLA stop timestamp per `SLA_CLOCK_STOP` |
| `sla_due_dt` | `TIMESTAMP` | Target SLA deadline timestamp |
| `category` | `VARCHAR` | Canonical complaint category (`LEAKAGE`, `NO WATER`, etc.) |
| `zone_name` / `zone_group` | `VARCHAR` | Canonical zone (`ZONE 1`–`ZONE 12`, `ZONE 7A`/`7B`, `UNALLOCATED`) |
| `locality` | `VARCHAR` | Normalized locality name |
| `status` | `VARCHAR` | Normalized status (`CLOSED`, `OPEN`, `IN PROGRESS`, `REOPENED`) |
| `primary_source` / `all_sources` | `VARCHAR` | First intake channel and pipe-delimited all channels (`channel_count`) |
| `time_allowed_hrs` / `clock_type` | `INTEGER` / `VARCHAR` | Applicable target by registration date (`LEAKAGE`: 48h `WORKING` < `2026-04-01`, 24h `WORKING` >= `2026-04-01`; others from `KJSL_complaints_targets.csv`) |
| `sla_resolution_hours` | `DOUBLE` | Elapsed clock hours (`WORKING` or `24X7`), clamped at `0.0` if `sla_stop_dt < reg_dt` |
| `has_resolved_before_reg_anomaly` | `BOOLEAN` | Audit flag when raw `RESOLVED_DT` or reconstructed `CLOSE_DT - 3d` precedes `REG_DT` |
| `is_resolved`, `is_within_sla`, `is_late`, `is_overdue` | `BOOLEAN` | Resolution and SLA outcome flags |
| `age_hours` / `ageing_bucket` | `DOUBLE` / `VARCHAR` | Open age as of `AS_OF_TIMESTAMP` (`0-24h`, `24-48h`, `48-72h`, `3-7d`, `>7d`) |

## 2. `fact_incidents`
| Column | Type | Description |
| :--- | :--- | :--- |
| `incident_id` | `VARCHAR` | Primary incident identifier |
| `category`, `zone_name`, `zone_group`, `locality` | `VARCHAR` | Grouping dimensions |
| `first_reg_dt` / `last_reg_dt` | `TIMESTAMP` | Earliest and latest complaint registration in cluster |
| `complaint_count`, `required_resolved_count`, `resolved_complaint_count`, `pending_complaint_count` | `INTEGER` | Constituent counts and `CEIL(0.90 * complaint_count)` resolution threshold |
| `is_burst_main` | `BOOLEAN` | `TRUE` when `complaint_count >= 2` |
| `incident_status` | `VARCHAR` | `RESOLVED` or `OPEN` per `INCIDENT_RESOLUTION_RULE` (`DEC-02`, default `>= 90%`) |
| `duration_hours` | `DOUBLE` | Incident SLA duration hours |

## 3. `fact_tanker_requests`
Non-complaint service requests (`TANKER REQUEST`, `1,249` rows, excluded from SLA figures per `DEC-05`), retained separately by zone (`comp_no`, `reporting_month`, `zone_name`, `zone_group`, `raw_zone`, `locality`, `raw_status`, `raw_source`).

## 4. `daily_service_metrics`
Grain: `(metric_date, reporting_month, zone_name, category)` with `complaints_opened`, `complaints_resolved`, `opening_backlog`, `closing_backlog`, and `overdue_complaints`.

## 5. Audit, Regulatory & Core Measures
- `ingestion_log`: Per-run file checksum, timestamps, `rows_read`, `rows_loaded`, `rows_rejected`, `status`.
- `data_quality_log`: Per-run rejected counts by `reason_code` (`EXCLUDED_BILLING`, `EXCLUDED_TANKER_REQUEST`, `DUPLICATE_RECORD`, `CLOSE_BEFORE_OPEN`, `TEST_RECORD`, `INVALID_DATE`, `INVALID_CATEGORY`, `INVALID_STATUS`, `INVALID_STRUCTURE`).
- `monthly_regulatory_snapshots`: Immutable filed monthly return rows keyed by `(reporting_month, category)`.
- `monthly_regulatory_zone_snapshots`: Immutable filed zone-level monthly return rows keyed by `(reporting_month, zone_name, category)`.
- `dim_category`, `dim_zone`, `dim_calendar`: Star-schema dimension tables built from `sql/dimension_tables.sql`.
- Core KPI single-definition module: `src/analytics/measures.py` (defines Volume, Median time to close, P90 time to close, Open backlog, and Share closed within time allowed once each).
