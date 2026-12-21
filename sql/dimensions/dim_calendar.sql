-- ==============================================================================
-- Table: dim_calendar
-- Holds: Continuous daily calendar attributes spanning the earliest registration
--        date through the latest registration or resolution date in the register,
--        including standard Monday-Saturday working-day flag (Sundays excluded).
-- Grain: One row per calendar date (calendar_date).
-- ==============================================================================

CREATE OR REPLACE TABLE dim_calendar AS
WITH bounds AS (
    SELECT
        COALESCE(MIN(CAST(reg_dt AS DATE)), DATE '2025-11-01') AS min_date,
        COALESCE(
            GREATEST(
                MAX(CAST(reg_dt AS DATE)),
                COALESCE(MAX(CAST(sla_stop_dt AS DATE)), DATE '2026-10-31')
            ),
            DATE '2026-10-31'
        ) AS max_date
    FROM read_parquet('{fact_complaints_parquet}')
),
dates AS (
    SELECT UNNEST(GENERATE_SERIES(min_date, max_date, INTERVAL '1 day'))::DATE AS calendar_date
    FROM bounds
)
SELECT
    calendar_date,
    STRFTIME(calendar_date, '%Y-%m') AS year_month,
    EXTRACT(YEAR FROM calendar_date)::INTEGER AS year_num,
    EXTRACT(MONTH FROM calendar_date)::INTEGER AS month_num,
    EXTRACT(DAY FROM calendar_date)::INTEGER AS day_num,
    EXTRACT(ISODOW FROM calendar_date)::INTEGER AS iso_day_of_week,
    STRFTIME(calendar_date, '%A') AS day_name,
    (EXTRACT(ISODOW FROM calendar_date) <= 6) AS is_standard_working_day
FROM dates
ORDER BY calendar_date;
