-- ==============================================================================
-- CivicPulse Phase 1 - Dimension Tables (Combined Reference Copy)
-- Canonical per-table SQL scripts executed by src/database/create_tables.py:
--   - sql/dimensions/dim_category.sql
--   - sql/dimensions/dim_zone.sql
--   - sql/dimensions/dim_calendar.sql
-- Builds: dim_category, dim_zone, dim_calendar
-- ==============================================================================

CREATE OR REPLACE TABLE dim_category AS
SELECT
    ROW_NUMBER() OVER (ORDER BY COMP_TYPE) AS category_id,
    UPPER(TRIM(COMP_TYPE)) AS category_name,
    CAST(TIME_ALLOWED_HRS AS INTEGER) AS time_allowed_hrs,
    UPPER(TRIM(CLOCK)) AS clock_type
FROM read_csv_auto('{targets_csv}', header = TRUE);

CREATE OR REPLACE TABLE dim_zone AS
WITH distinct_zones AS (
    SELECT DISTINCT
        zone_name,
        zone_group
    FROM read_parquet('{fact_complaints_parquet}')
)
SELECT
    ROW_NUMBER() OVER (
        ORDER BY
            CASE WHEN zone_name = 'UNALLOCATED' THEN 999 ELSE 0 END,
            zone_name
    ) AS zone_id,
    zone_name,
    zone_group,
    (zone_name = 'UNALLOCATED') AS is_unallocated
FROM distinct_zones;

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
