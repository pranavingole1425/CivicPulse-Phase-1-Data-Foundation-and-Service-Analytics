-- ==============================================================================
-- CivicPulse Phase 1 - Documented SQL KPI & Metric Verification Queries
-- Client: Kshipra Jal Seva Limited (KJSL), Ujjain
-- ==============================================================================
-- Reproduces every central complaint, SLA, backlog, incident, and zone leakage
-- dashboard figure directly from the DuckDB warehouse (BRD R8, R10, R28).
-- ==============================================================================

-- 1. Complaint-Level KPIs (Measures A-D: Total, Registered, Resolved, Open)
SELECT
    COUNT(*) AS total_complaints,
    COUNT(*) AS registered_complaints,
    COUNT(*) FILTER (WHERE is_resolved) AS resolved_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved) AS open_complaints,
    COUNT(*) FILTER (WHERE status = 'IN PROGRESS') AS in_progress_complaints,
    COUNT(*) FILTER (WHERE channel_count > 1) AS multi_channel_complaints
FROM fact_complaints;

-- 2. SLA Performance KPIs (Measures E-H: Median, P90, Compliance %, Late)
SELECT
    COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL) AS sla_evaluated_count,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla_count,
    COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_resolved_count,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS sla_compliance_pct,
    ROUND(
        MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL),
        2
    ) AS median_resolution_hours,
    ROUND(
        QUANTILE_CONT(sla_resolution_hours, 0.90)
            FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL),
        2
    ) AS p90_resolution_hours
FROM fact_complaints;

-- 3. Open Backlog, Overdue & Ageing Breakdown (Measures I-L)
SELECT
    COUNT(*) FILTER (WHERE NOT is_resolved) AS pending_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved) AS open_backlog,
    COUNT(*) FILTER (WHERE is_overdue) AS overdue_complaints,
    ROUND(MEDIAN(age_hours) FILTER (WHERE NOT is_resolved), 1) AS median_open_age_hours,
    ROUND(MAX(age_hours) FILTER (WHERE NOT is_resolved), 1) AS max_open_age_hours
FROM fact_complaints;

SELECT
    ageing_bucket,
    COUNT(*) AS open_complaints,
    COUNT(*) FILTER (WHERE is_overdue) AS overdue_complaints
FROM fact_complaints
WHERE NOT is_resolved
GROUP BY ageing_bucket
ORDER BY
    CASE ageing_bucket
        WHEN '0-24h' THEN 1
        WHEN '24-48h' THEN 2
        WHEN '48-72h' THEN 3
        WHEN '3-7d' THEN 4
        ELSE 5
    END;

-- 4. Incident-Level Measures (6-Hour Same-Category/Zone/Locality Clustering)
SELECT
    COUNT(*) AS total_incidents,
    COALESCE(SUM(complaint_count), 0) AS total_associated_complaints,
    COUNT(*) FILTER (WHERE complaint_count > 1) AS multi_complaint_incidents,
    COALESCE(SUM(complaint_count) FILTER (WHERE complaint_count > 1), 0)
        AS complaints_in_multi_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'RESOLVED') AS resolved_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'OPEN') AS open_incidents,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla_incidents,
    COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_incidents,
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

-- 5. Core Client Business Question: Zone Leakage Repair Target Miss Ranking (zone_group rollup)
-- (For the split Zone 7 / 7A / 7B operational view per DEC-04, see sql/zone_performance.sql.)
SELECT
    ROW_NUMBER() OVER (
        ORDER BY
            COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                1
            ) ASC
    ) AS miss_rank,
    zone_group AS zone,
    COUNT(*) AS total_leakage,
    COUNT(*) FILTER (WHERE is_resolved) AS resolved_leakage,
    COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_repairs,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS leakage_sla_pct
FROM fact_complaints
WHERE category = 'LEAKAGE'
GROUP BY zone_group
ORDER BY late_repairs DESC, leakage_sla_pct ASC;

-- 6. Daily Backlog Accounting Invariant Verification (Expected 0 mismatched rows)
SELECT
    COUNT(*) FILTER (
        WHERE opening_backlog + complaints_opened - complaints_resolved != closing_backlog
    ) AS backlog_balance_mismatches,
    COUNT(*) FILTER (WHERE overdue_complaints > closing_backlog) AS overdue_exceeds_closing
FROM daily_service_metrics;
