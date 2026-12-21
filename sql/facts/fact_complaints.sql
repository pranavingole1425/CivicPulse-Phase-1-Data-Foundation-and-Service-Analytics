-- ==============================================================================
-- Table: fact_complaints
-- Holds: Validated, deduplicated, PII-free service complaints with cleaned IST
--        timestamps, registration-date SLA targets, working/24x7 elapsed hours,
--        open ageing buckets, and incident linkage.
-- Grain: One row per unique deduplicated complaint (comp_no).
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
