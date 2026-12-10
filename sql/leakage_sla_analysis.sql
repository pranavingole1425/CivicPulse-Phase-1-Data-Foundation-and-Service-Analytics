-- ==============================================================================
-- CivicPulse Phase 1 - Historical Leakage SLA Analysis (Complaint & Incident Level)
-- Historical SLA rule:
--   - Registration date < 2026-04-01 : 48 hours (WORKING clock Mon-Sat 10:00-17:30)
--   - Registration date >= 2026-04-01: 24 hours (WORKING clock Mon-Sat 10:00-17:30)
-- ==============================================================================

-- 1. Complaint-Level Historical Period Split (48h vs 24h)
SELECT
    'Complaint Level' AS measure_level,
    CASE
        WHEN reg_dt < TIMESTAMP '2026-04-01 00:00:00' THEN 'Pre-Apr 2026 (48h WORKING SLA)'
        ELSE 'Apr 2026+ (24h WORKING SLA)'
    END AS sla_regime,
    time_allowed_hrs,
    COUNT(*)::INTEGER AS total_leakage,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_leakage,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_repairs,
    COUNT(*) FILTER (WHERE NOT is_resolved)::INTEGER AS pending_leakage,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS leakage_sla_pct
FROM fact_complaints
WHERE category = 'LEAKAGE'
GROUP BY sla_regime, time_allowed_hrs
ORDER BY time_allowed_hrs DESC;

-- 2. Complaint-Level Zone Ranking (Late Leakage Repairs - Zone 7 pre-Apr, Zone 7A/7B separate Apr+)
SELECT
    'Complaint Level' AS measure_level,
    ROW_NUMBER() OVER (
        ORDER BY
            COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                1
            ) ASC
    )::INTEGER AS miss_rank,
    zone_name AS zone,
    COUNT(*)::INTEGER AS total_leakage,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_leakage,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_repairs,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS leakage_sla_pct
FROM fact_complaints
WHERE category = 'LEAKAGE'
GROUP BY zone_name
ORDER BY late_repairs DESC, leakage_sla_pct ASC, zone;

-- 3. Incident-Level Zone Ranking (90% Threshold, Historical 48h / 24h Leakage SLA)
SELECT
    'Incident Level (90% Threshold)' AS measure_level,
    ROW_NUMBER() OVER (
        ORDER BY
            COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                / NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0),
                1
            ) ASC
    )::INTEGER AS miss_rank,
    zone_name AS zone,
    COUNT(*)::INTEGER AS total_leakage_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER AS resolved_incidents,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_leakage_incidents,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0),
        1
    ) AS incident_leakage_sla_pct
FROM fact_incidents
WHERE category = 'LEAKAGE'
GROUP BY zone_name
ORDER BY late_leakage_incidents DESC, incident_leakage_sla_pct ASC, zone;

-- 4. Monthly Zone-Wise Complaint-Level Leakage Trend
SELECT
    'Complaint Level' AS measure_level,
    reporting_month,
    zone_name AS zone,
    MAX(time_allowed_hrs)::INTEGER AS applicable_sla_hrs,
    COUNT(*)::INTEGER AS total_leakage,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_leakage,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_repairs,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS leakage_sla_pct
FROM fact_complaints
WHERE category = 'LEAKAGE'
GROUP BY reporting_month, zone_name
ORDER BY reporting_month, zone;
