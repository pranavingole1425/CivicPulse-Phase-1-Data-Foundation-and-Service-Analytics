-- ==============================================================================
-- Table: dim_category
-- Holds: Canonical water & sewer complaint categories with default contract SLA
--        time-allowed targets and clock types from KJSL_complaints_targets.csv.
--        (Note: Historical LEAKAGE rule of 48h WORKING before 2026-04-01 and
--        24h WORKING from 2026-04-01 onwards is applied per complaint in
--        fact_complaints.time_allowed_hrs.)
-- Grain: One row per canonical complaint category (category_name).
-- ==============================================================================

CREATE OR REPLACE TABLE dim_category AS
SELECT
    ROW_NUMBER() OVER (ORDER BY COMP_TYPE) AS category_id,
    UPPER(TRIM(COMP_TYPE)) AS category_name,
    CAST(TIME_ALLOWED_HRS AS INTEGER) AS time_allowed_hrs,
    UPPER(TRIM(CLOCK)) AS clock_type
FROM read_csv_auto('{targets_csv}', header = TRUE);
