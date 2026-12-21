-- ==============================================================================
-- CivicPulse Phase 1 - Daily Service Metrics Table (Reference Copy)
-- Canonical per-table SQL script executed by src/database/create_tables.py:
--   - sql/daily/daily_service_metrics.sql
-- Builds: daily_service_metrics
-- ==============================================================================
-- Grain: (metric_date, zone_name, category)
-- Measures:
--   - complaints_opened: registered on metric_date
--   - complaints_resolved: resolved/stopped on metric_date
--   - opening_backlog: open entering metric_date (cumulative opened - resolved before metric_date)
--   - closing_backlog: open at end of metric_date (opening_backlog + opened - resolved)
--   - overdue_complaints: open at end of metric_date whose sla_due_dt <= end of metric_date
-- ==============================================================================

CREATE OR REPLACE TABLE daily_service_metrics AS
WITH zone_cat_grid AS (
    SELECT DISTINCT
        zone_name,
        zone_group,
        category
    FROM fact_complaints
),
spine AS (
    SELECT
        cal.calendar_date AS metric_date,
        cal.year_month AS reporting_month,
        zc.zone_name,
        zc.zone_group,
        zc.category
    FROM dim_calendar AS cal
    CROSS JOIN zone_cat_grid AS zc
),
opened_agg AS (
    SELECT
        reg_date AS metric_date,
        zone_name,
        category,
        COUNT(*)::INTEGER AS complaints_opened
    FROM fact_complaints
    GROUP BY reg_date, zone_name, category
),
resolved_agg AS (
    SELECT
        sla_stop_date AS metric_date,
        zone_name,
        category,
        COUNT(*)::INTEGER AS complaints_resolved
    FROM fact_complaints
    WHERE sla_stop_date IS NOT NULL
    GROUP BY sla_stop_date, zone_name, category
),
overdue_events AS (
    -- Enter EOD overdue state on due_date if still open at end of due_date
    SELECT
        GREATEST(reg_date, CAST(sla_due_dt AS DATE)) AS metric_date,
        zone_name,
        category,
        1 AS delta
    FROM fact_complaints
    WHERE sla_due_dt IS NOT NULL
      AND (
          sla_stop_date IS NULL
          OR sla_stop_date > GREATEST(reg_date, CAST(sla_due_dt AS DATE))
      )
    UNION ALL
    -- Exit EOD overdue state on sla_stop_date
    SELECT
        sla_stop_date AS metric_date,
        zone_name,
        category,
        -1 AS delta
    FROM fact_complaints
    WHERE sla_due_dt IS NOT NULL
      AND sla_stop_date IS NOT NULL
      AND sla_stop_date > GREATEST(reg_date, CAST(sla_due_dt AS DATE))
),
overdue_agg AS (
    SELECT
        metric_date,
        zone_name,
        category,
        SUM(delta)::INTEGER AS overdue_delta
    FROM overdue_events
    GROUP BY metric_date, zone_name, category
),
daily_joined AS (
    SELECT
        s.metric_date,
        s.reporting_month,
        s.zone_name,
        s.zone_group,
        s.category,
        COALESCE(o.complaints_opened, 0)::INTEGER AS complaints_opened,
        COALESCE(r.complaints_resolved, 0)::INTEGER AS complaints_resolved,
        COALESCE(ov.overdue_delta, 0)::INTEGER AS overdue_delta
    FROM spine AS s
    LEFT JOIN opened_agg AS o
        ON o.metric_date = s.metric_date
       AND o.zone_name = s.zone_name
       AND o.category = s.category
    LEFT JOIN resolved_agg AS r
        ON r.metric_date = s.metric_date
       AND r.zone_name = s.zone_name
       AND r.category = s.category
    LEFT JOIN overdue_agg AS ov
        ON ov.metric_date = s.metric_date
       AND ov.zone_name = s.zone_name
       AND ov.category = s.category
),
cumulative AS (
    SELECT
        metric_date,
        reporting_month,
        zone_name,
        zone_group,
        category,
        complaints_opened,
        complaints_resolved,
        SUM(complaints_opened) OVER (
            PARTITION BY zone_name, category
            ORDER BY metric_date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )::INTEGER AS cum_opened,
        SUM(complaints_resolved) OVER (
            PARTITION BY zone_name, category
            ORDER BY metric_date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )::INTEGER AS cum_resolved,
        SUM(overdue_delta) OVER (
            PARTITION BY zone_name, category
            ORDER BY metric_date
            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
        )::INTEGER AS overdue_complaints
    FROM daily_joined
)
SELECT
    metric_date,
    reporting_month,
    zone_name,
    zone_group,
    category,
    complaints_opened,
    complaints_resolved,
    ((cum_opened - complaints_opened) - (cum_resolved - complaints_resolved))::INTEGER
        AS opening_backlog,
    (cum_opened - cum_resolved)::INTEGER AS closing_backlog,
    GREATEST(overdue_complaints, 0)::INTEGER AS overdue_complaints
FROM cumulative
ORDER BY metric_date, zone_name, category;
