-- ==============================================================================
-- CivicPulse Phase 1 - Incident-Level Metrics (Independently Executable in DuckDB)
-- Applies 6-hour same-category/zone/locality grouping and >= 90% resolution threshold
-- (`required_resolved_count = CEIL(0.90 * complaint_count)`).
-- ==============================================================================

-- 1. 12-Month Overall Incident-Level Performance
SELECT
    'Incident Level (90% Threshold)' AS measure_level,
    COUNT(*)::INTEGER AS total_incidents,
    COALESCE(SUM(complaint_count), 0)::INTEGER AS associated_complaints,
    COUNT(*) FILTER (WHERE complaint_count > 1)::INTEGER AS multi_complaint_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER AS resolved_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'OPEN')::INTEGER AS open_incidents,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0),
        1
    ) AS incident_sla_compliance_pct,
    ROUND(MEDIAN(duration_hours) FILTER (WHERE incident_status = 'RESOLVED'), 2)
        AS median_resolution_hours,
    ROUND(QUANTILE_CONT(duration_hours, 0.90) FILTER (WHERE incident_status = 'RESOLVED'), 2)
        AS p90_resolution_hours
FROM fact_incidents;

-- 2. Monthly Incident-Level Trends
SELECT
    'Incident Level (90% Threshold)' AS measure_level,
    reporting_month,
    COUNT(*)::INTEGER AS total_incidents,
    COALESCE(SUM(complaint_count), 0)::INTEGER AS associated_complaints,
    COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER AS resolved_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'OPEN')::INTEGER AS open_incidents,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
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
GROUP BY reporting_month
ORDER BY reporting_month;

-- 3. Zone-Wise Incident-Level Performance (Zone 7 pre-Apr, Zone 7A/7B separate Apr+)
SELECT
    'Incident Level (90% Threshold)' AS measure_level,
    zone_name AS zone,
    COUNT(*)::INTEGER AS total_incidents,
    COALESCE(SUM(complaint_count), 0)::INTEGER AS associated_complaints,
    COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER AS resolved_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'OPEN')::INTEGER AS open_incidents,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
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
GROUP BY zone_name
ORDER BY incident_sla_compliance_pct ASC, late_incidents DESC, zone;
