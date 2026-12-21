-- ==============================================================================
-- CivicPulse Phase 1 - Fact Tables (Combined Reference Copy)
-- Canonical per-table SQL scripts executed by src/database/create_tables.py:
--   - sql/facts/fact_complaints.sql
--   - sql/facts/fact_incidents.sql
--   - sql/facts/fact_tanker_requests.sql
-- Builds: fact_complaints, fact_incidents, fact_tanker_requests
-- ==============================================================================

CREATE OR REPLACE TABLE fact_complaints AS
SELECT
    c.comp_no,
    c.incident_id,
    c.reporting_month,
    c.reg_month,
    c.source_file,
    CAST(c.reg_dt AS TIMESTAMP) AS reg_dt,
    CAST(c.reg_dt AS DATE) AS reg_date,
    CAST(c.close_dt AS TIMESTAMP) AS close_dt,
    CAST(c.resolved_dt AS TIMESTAMP) AS resolved_dt,
    CAST(c.sla_stop_dt AS TIMESTAMP) AS sla_stop_dt,
    -- Clamp backlog event date >= reg_date so reconstructed RESOLVED_DT < REG_DT
    -- anomalies never create negative daily/weekly backlog balances.
    CASE
        WHEN c.sla_stop_dt IS NOT NULL
            THEN GREATEST(CAST(c.reg_dt AS DATE), CAST(c.sla_stop_dt AS DATE))
        ELSE NULL
    END AS sla_stop_date,
    CAST(c.sla_due_dt AS TIMESTAMP) AS sla_due_dt,
    c.category,
    c.raw_category,
    c.zone_name,
    c.zone_group,
    c.locality,
    c.status,
    c.primary_source,
    c.all_sources,
    CAST(c.channel_count AS INTEGER) AS channel_count,
    CAST(c.time_allowed_hrs AS INTEGER) AS time_allowed_hrs,
    c.clock_type,
    CAST(c.sla_resolution_hours AS DOUBLE) AS sla_resolution_hours,
    CAST(c.raw_resolution_hours AS DOUBLE) AS raw_resolution_hours,
    CAST(c.is_resolved AS BOOLEAN) AS is_resolved,
    CAST(c.is_within_sla AS BOOLEAN) AS is_within_sla,
    CAST(c.is_late AS BOOLEAN) AS is_late,
    CAST(c.is_overdue AS BOOLEAN) AS is_overdue,
    CAST(c.age_hours AS DOUBLE) AS age_hours,
    c.ageing_bucket,
    CAST(c.is_tz_adjusted AS BOOLEAN) AS is_tz_adjusted,
    c.tz_adjustment_note,
    CAST(c.has_resolved_before_reg_anomaly AS BOOLEAN) AS has_resolved_before_reg_anomaly,
    c.sla_clock_stop_rule,
    CAST(c.as_of_timestamp AS TIMESTAMP) AS as_of_timestamp
FROM read_parquet('{fact_complaints_parquet}') AS c;

CREATE OR REPLACE TABLE fact_incidents AS
SELECT
    i.incident_id,
    i.reporting_month,
    i.category,
    i.zone_name,
    i.zone_group,
    i.locality,
    CAST(i.first_reg_dt AS TIMESTAMP) AS first_reg_dt,
    CAST(i.last_reg_dt AS TIMESTAMP) AS last_reg_dt,
    CAST(i.complaint_count AS INTEGER) AS complaint_count,
    CAST(i.required_resolved_count AS INTEGER) AS required_resolved_count,
    CAST(i.resolved_complaint_count AS INTEGER) AS resolved_complaint_count,
    CAST(i.pending_complaint_count AS INTEGER) AS pending_complaint_count,
    CAST(i.resolved_pct AS DOUBLE) AS resolved_pct,
    CAST(i.is_burst_main AS BOOLEAN) AS is_burst_main,
    i.incident_status,
    CAST(i.incident_stop_dt AS TIMESTAMP) AS incident_stop_dt,
    CAST(i.duration_hours AS DOUBLE) AS duration_hours,
    CAST(i.raw_elapsed_hours AS DOUBLE) AS raw_elapsed_hours,
    CAST(i.time_allowed_hrs AS INTEGER) AS time_allowed_hrs,
    i.clock_type,
    CAST(i.is_within_sla AS BOOLEAN) AS is_within_sla,
    CAST(i.is_late AS BOOLEAN) AS is_late,
    CAST(i.is_overdue AS BOOLEAN) AS is_overdue,
    i.resolution_rule_applied
FROM read_parquet('{fact_incidents_parquet}') AS i;

-- Separate non-complaint service request table for Mr. Parmar (excluded from SLA figures)
CREATE OR REPLACE TABLE fact_tanker_requests AS
SELECT
    t.comp_no,
    t.reporting_month,
    t.zone_name,
    t.zone_group,
    t.raw_zone,
    t.locality,
    t.raw_status,
    t.raw_source
FROM read_parquet('{fact_tanker_requests_parquet}') AS t;
