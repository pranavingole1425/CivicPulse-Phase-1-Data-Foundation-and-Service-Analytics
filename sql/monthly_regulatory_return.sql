-- ==============================================================================
-- CivicPulse Phase 1 - Monthly Regulatory Return (Complaint-Based, Immutable)
-- Matches KJSL_report_formats.pdf Page 2:
--   Complaint Type | Registered | Within Time | Late | Pending | Percentage Within Time
-- ==============================================================================

-- 1. October 2026 Filed Immutable Regulatory Return
SELECT
    category AS "Complaint Type",
    registered AS "Registered",
    within_time AS "Within Time",
    late AS "Late",
    pending AS "Pending",
    pct_within_time AS "Percentage Within Time"
FROM monthly_regulatory_snapshots
WHERE reporting_month = '2026-10'
ORDER BY registered DESC, category;

-- 2. Direct Reproducibility Query Over `fact_complaints` for October 2026
WITH oct_rows AS (
    SELECT
        category,
        is_within_sla,
        (sla_stop_dt IS NOT NULL AND sla_stop_dt <= TIMESTAMP '2026-10-31 23:59:59')
            AS resolved_by_month_end
    FROM fact_complaints
    WHERE reporting_month = '2026-10'
)
SELECT
    category AS "Complaint Type",
    COUNT(*)::INTEGER AS "Registered",
    COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS TRUE)::INTEGER
        AS "Within Time",
    COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS FALSE)::INTEGER
        AS "Late",
    COUNT(*) FILTER (WHERE NOT resolved_by_month_end)::INTEGER AS "Pending",
    COALESCE(
        ROUND(
            100.0 * COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS TRUE)
            / NULLIF(COUNT(*), 0),
            0
        )::INTEGER,
        0
    ) AS "Percentage Within Time"
FROM oct_rows
GROUP BY category
ORDER BY "Registered" DESC, "Complaint Type";
