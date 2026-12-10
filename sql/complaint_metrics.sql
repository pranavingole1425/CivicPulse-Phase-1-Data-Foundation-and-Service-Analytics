-- ==============================================================================
-- CivicPulse Phase 1 - Complaint-Level Metrics (Independently Executable in DuckDB)
-- Measures: Registered, Resolved, Pending, Within-SLA, Late, Median, P90, SLA %
-- Uses confirmed RESOLVED clock stop (CLOSE_DT - 3d < 2026-04-01, RESOLVED_DT >= 2026-04-01)
-- and historical Leakage SLA (48h < 2026-04-01, 24h >= 2026-04-01).
-- ==============================================================================

-- 1. 12-Month Overall Complaint-Level Performance
SELECT
    'Complaint Level' AS measure_level,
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
FROM fact_complaints;

-- 2. Monthly Complaint-Level Performance
SELECT
    'Complaint Level' AS measure_level,
    reporting_month,
    COUNT(*)::INTEGER AS registered_complaints,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved)::INTEGER AS pending_complaints,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_complaints,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS sla_compliance_pct,
    ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2) AS median_resolution_hours,
    ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2)
        AS p90_resolution_hours
FROM fact_complaints
GROUP BY reporting_month
ORDER BY reporting_month;

-- 3. Zone-Wise Complaint-Level Performance (Zone 7 pre-Apr, Zone 7A/7B separate Apr+)
SELECT
    'Complaint Level' AS measure_level,
    zone_name AS zone,
    COUNT(*)::INTEGER AS registered_complaints,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved)::INTEGER AS pending_complaints,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_complaints,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS sla_compliance_pct,
    ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2) AS median_resolution_hours,
    ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2)
        AS p90_resolution_hours
FROM fact_complaints
GROUP BY zone_name
ORDER BY sla_compliance_pct ASC, late_complaints DESC, zone;

-- 4. Separate Count of Non-Complaint Tanker Requests by Zone (Requested by Mr. Parmar)
SELECT
    zone_name AS zone,
    COUNT(*)::INTEGER AS tanker_requests,
    COUNT(DISTINCT reporting_month)::INTEGER AS months_reported,
    ROUND(100.0 * COUNT(*) / NULLIF(SUM(COUNT(*)) OVER (), 0), 1) AS share_pct
FROM fact_tanker_requests
GROUP BY zone_name
ORDER BY tanker_requests DESC, zone;
