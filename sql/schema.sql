-- ==============================================================================
-- CivicPulse Phase 1 - Warehouse Schema & Audit Tables DDL
-- Client: Kshipra Jal Seva Limited (KJSL), Ujjain
-- ==============================================================================
-- Operational audit tables and immutable regulatory snapshot storage.
-- Analytical dimension, fact, and daily tables are built from Parquet/CSV in:
--   - sql/dimension_tables.sql
--   - sql/fact_tables.sql
--   - sql/daily_metrics.sql
-- ==============================================================================

CREATE TABLE IF NOT EXISTS ingestion_log (
    run_id VARCHAR PRIMARY KEY,
    reporting_month VARCHAR NOT NULL,
    file_name VARCHAR NOT NULL,
    file_checksum VARCHAR NOT NULL,
    started_at TIMESTAMP NOT NULL,
    completed_at TIMESTAMP NOT NULL,
    duration_seconds DOUBLE NOT NULL,
    rows_read INTEGER NOT NULL,
    rows_loaded INTEGER NOT NULL,
    rows_rejected INTEGER NOT NULL,
    status VARCHAR NOT NULL,
    notes VARCHAR
);

CREATE TABLE IF NOT EXISTS data_quality_log (
    run_id VARCHAR NOT NULL,
    reporting_month VARCHAR NOT NULL,
    reason_code VARCHAR NOT NULL,
    row_count INTEGER NOT NULL,
    sample_comp_nos VARCHAR,
    logged_at TIMESTAMP NOT NULL,
    PRIMARY KEY (run_id, reason_code)
);

-- Immutable regulatory snapshots: once filed for a reporting_month,
-- subsequent monthly loads never overwrite or restate filed rows.
CREATE TABLE IF NOT EXISTS monthly_regulatory_snapshots (
    reporting_month VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    registered INTEGER NOT NULL,
    within_time INTEGER NOT NULL,
    late INTEGER NOT NULL,
    pending INTEGER NOT NULL,
    pct_within_time INTEGER NOT NULL,
    filed_at TIMESTAMP NOT NULL,
    snapshot_version INTEGER NOT NULL DEFAULT 1,
    sla_clock_stop_rule VARCHAR NOT NULL,
    PRIMARY KEY (reporting_month, category)
);

CREATE TABLE IF NOT EXISTS monthly_regulatory_zone_snapshots (
    reporting_month VARCHAR NOT NULL,
    zone_name VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    registered INTEGER NOT NULL,
    within_time INTEGER NOT NULL,
    late INTEGER NOT NULL,
    pending INTEGER NOT NULL,
    pct_within_time INTEGER NOT NULL,
    filed_at TIMESTAMP NOT NULL,
    snapshot_version INTEGER NOT NULL DEFAULT 1,
    sla_clock_stop_rule VARCHAR NOT NULL,
    PRIMARY KEY (reporting_month, zone_name, category)
);
