-- ==============================================================================
-- CivicPulse Phase 1 - Incident Spot-Check Audit Query
-- Inspects multi-complaint incidents, 90% threshold counts, threshold stop
-- timestamps, SLA outcomes, and constituent complaint mappings (zero PII).
-- ==============================================================================

-- 1. Multi-Complaint Incident Audit Summary (Top 20 Largest Clusters)
SELECT
    incident_id,
    reporting_month,
    category,
    zone_name,
    zone_group,
    locality,
    first_reg_dt,
    last_reg_dt,
    complaint_count,
    required_resolved_count,
    resolved_complaint_count,
    pending_complaint_count,
    resolved_pct,
    incident_status,
    incident_stop_dt,
    time_allowed_hrs,
    clock_type,
    duration_hours,
    is_within_sla,
    is_late,
    resolution_rule_applied
FROM fact_incidents
WHERE complaint_count >= 2
ORDER BY complaint_count DESC, first_reg_dt DESC
LIMIT 20;

-- 2. Constituent Complaint Mapping for Spot-Checked Multi-Complaint Incidents
SELECT
    m.incident_id,
    m.comp_no,
    m.category,
    m.zone_name,
    m.locality,
    m.reg_dt,
    m.close_dt,
    m.resolved_dt,
    m.reconstructed_resolved_dt,
    m.complaint_is_resolved,
    m.incident_complaint_count,
    m.required_resolved_count,
    m.resolved_complaint_count,
    m.incident_resolved_pct,
    m.incident_status,
    m.incident_stop_dt,
    m.incident_sla_hours,
    m.incident_sla_target_hrs,
    m.incident_is_within_sla
FROM vw_complaint_incident_mapping AS m
WHERE m.incident_complaint_count >= 3
ORDER BY m.incident_complaint_count DESC, m.incident_id, m.reconstructed_resolved_dt NULLS LAST, m.reg_dt
LIMIT 50;
