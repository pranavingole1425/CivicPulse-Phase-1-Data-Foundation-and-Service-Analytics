-- ==============================================================================
-- Table: fact_incidents
-- Holds: 6-hour same-category, same-zone, same-locality complaint clusters
--        evaluated under the client-confirmed >= 90% resolution threshold
--        (CEIL(0.90 * complaint_count)).
-- Grain: One row per service incident cluster (incident_id).
-- ==============================================================================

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
