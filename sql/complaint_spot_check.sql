-- ==============================================================================
-- CivicPulse Phase 1 - Complaint Spot-Check Audit Query
-- Allows independent verification of raw timestamps, reconstructed RESOLVED
-- timestamps, historical 48h/24h SLA targets, working/24x7 hours, and outcome.
-- ==============================================================================

-- 1. Late Leakage Complaints (Verified Across Pre-Apr 48h & Apr+ 24h Regimes)
SELECT
    comp_no,
    incident_id,
    reporting_month,
    zone_name,
    zone_group,
    reg_dt,
    close_dt,
    resolved_dt,
    sla_stop_dt AS reconstructed_resolved_dt,
    CASE
        WHEN reg_dt < TIMESTAMP '2026-04-01 00:00:00' THEN 'CLOSE_DT - 3 days'
        ELSE 'RESOLVED_DT'
    END AS reconstruction_rule,
    time_allowed_hrs,
    clock_type,
    ROUND(sla_resolution_hours, 2) AS sla_hours,
    is_within_sla,
    is_late,
    has_resolved_before_reg_anomaly,
    status
FROM fact_complaints
WHERE category = 'LEAKAGE'
  AND is_late IS TRUE
ORDER BY sla_resolution_hours DESC, comp_no
LIMIT 15;

-- 2. Pre-April vs Post-April Boundary Spot Check
SELECT
    comp_no,
    reporting_month,
    category,
    zone_name,
    reg_dt,
    close_dt,
    resolved_dt,
    sla_stop_dt AS reconstructed_resolved_dt,
    time_allowed_hrs,
    clock_type,
    ROUND(sla_resolution_hours, 2) AS sla_hours,
    is_within_sla,
    is_late,
    has_resolved_before_reg_anomaly
FROM fact_complaints
WHERE comp_no IN ('KJ120312', 'KJ122324', 'KJ131644', 'KJ158393', 'KJ161021')
   OR (is_resolved AND NOT has_resolved_before_reg_anomaly AND category = 'LEAKAGE')
ORDER BY reg_dt
LIMIT 15;
