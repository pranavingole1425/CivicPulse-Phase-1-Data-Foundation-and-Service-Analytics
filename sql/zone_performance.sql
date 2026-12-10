-- ==============================================================================
-- CivicPulse Phase 1 - Zone Performance (Complaint Level & Incident Level)
-- ==============================================================================

-- 1. Complaint-Level Zone Performance (Worst SLA First)
SELECT
    'Complaint Level' AS measure_level,
    ROW_NUMBER() OVER (
        ORDER BY
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                1
            ) ASC,
            COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
            zone_name
    )::INTEGER AS rank_worst_first,
    zone_name AS zone,
    COUNT(*)::INTEGER AS total_complaints,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved)::INTEGER AS pending_complaints,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_resolved,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS sla_compliance_pct,
    COUNT(*) FILTER (WHERE category = 'LEAKAGE')::INTEGER AS total_leakage,
    COUNT(*) FILTER (WHERE category = 'LEAKAGE' AND is_late IS TRUE)::INTEGER AS late_leakage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE category = 'LEAKAGE' AND is_within_sla IS TRUE)
        / NULLIF(
            COUNT(*) FILTER (WHERE category = 'LEAKAGE' AND is_resolved AND is_within_sla IS NOT NULL),
            0
        ),
        1
    ) AS leakage_sla_pct
FROM fact_complaints
GROUP BY zone_name
ORDER BY sla_compliance_pct ASC, late_resolved DESC, zone;

-- 2. Incident-Level Zone Performance (90% Threshold, Worst SLA First)
SELECT
    'Incident Level (90% Threshold)' AS measure_level,
    ROW_NUMBER() OVER (
        ORDER BY
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                / NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0),
                1
            ) ASC,
            COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
            zone_name
    )::INTEGER AS rank_worst_first,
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
    ) AS incident_sla_compliance_pct
FROM fact_incidents
GROUP BY zone_name
ORDER BY incident_sla_compliance_pct ASC, late_incidents DESC, zone;
