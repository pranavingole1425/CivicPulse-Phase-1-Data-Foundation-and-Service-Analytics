-- ==============================================================================
-- CivicPulse Phase 1 - Separate Complaint-Level & Incident-Level Views
-- Builds: vw_complaint_level_metrics, vw_incident_level_metrics,
--         vw_complaint_incident_mapping
-- ==============================================================================

CREATE OR REPLACE VIEW vw_complaint_level_metrics AS
SELECT
    'Complaint Level' AS measure_level,
    reporting_month,
    category,
    zone_name,
    zone_group,
    time_allowed_hrs,
    clock_type,
    COUNT(*)::INTEGER AS registered_complaints,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved)::INTEGER AS pending_complaints,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_complaints,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
    COUNT(*) FILTER (WHERE is_overdue)::INTEGER AS overdue_complaints,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS sla_compliance_pct,
    ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2) AS median_resolution_hours,
    ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2)
        AS p90_resolution_hours
FROM fact_complaints
GROUP BY reporting_month, category, zone_name, zone_group, time_allowed_hrs, clock_type;

CREATE OR REPLACE VIEW vw_incident_level_metrics AS
SELECT
    'Incident Level (90% Threshold)' AS measure_level,
    reporting_month,
    category,
    zone_name,
    zone_group,
    time_allowed_hrs,
    clock_type,
    COUNT(*)::INTEGER AS total_incidents,
    COALESCE(SUM(complaint_count), 0)::INTEGER AS associated_complaints,
    COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER AS resolved_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'OPEN')::INTEGER AS open_incidents,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
    COUNT(*) FILTER (WHERE is_overdue)::INTEGER AS overdue_incidents,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0),
        1
    ) AS incident_sla_compliance_pct,
    ROUND(MEDIAN(duration_hours) FILTER (WHERE incident_status = 'RESOLVED'), 2)
        AS median_resolution_hours,
    ROUND(QUANTILE_CONT(duration_hours, 0.90) FILTER (WHERE incident_status = 'RESOLVED'), 2)
        AS p90_resolution_hours
FROM fact_incidents
GROUP BY reporting_month, category, zone_name, zone_group, time_allowed_hrs, clock_type;

CREATE OR REPLACE VIEW vw_complaint_incident_mapping AS
SELECT
    c.comp_no,
    c.incident_id,
    c.reporting_month,
    c.category,
    c.zone_name,
    c.zone_group,
    c.locality,
    c.reg_dt,
    c.close_dt,
    c.resolved_dt,
    c.sla_stop_dt AS reconstructed_resolved_dt,
    c.time_allowed_hrs AS complaint_sla_hrs,
    c.clock_type,
    c.sla_resolution_hours AS complaint_sla_hours,
    c.is_resolved AS complaint_is_resolved,
    c.is_within_sla AS complaint_is_within_sla,
    c.has_resolved_before_reg_anomaly,
    i.complaint_count AS incident_complaint_count,
    i.required_resolved_count,
    i.resolved_complaint_count,
    i.resolved_pct AS incident_resolved_pct,
    i.incident_status,
    i.incident_stop_dt,
    i.duration_hours AS incident_sla_hours,
    i.time_allowed_hrs AS incident_sla_target_hrs,
    i.is_within_sla AS incident_is_within_sla
FROM fact_complaints AS c
INNER JOIN fact_incidents AS i
    ON i.incident_id = c.incident_id;
