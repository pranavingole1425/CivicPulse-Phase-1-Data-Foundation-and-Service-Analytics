-- ==============================================================================
-- Table: dim_zone
-- Holds: Canonical KJSL service zones, their parent zone_group (for Zone 7A/7B
--        rollup comparisons), and an explicit UNALLOCATED flag for blank zones.
-- Grain: One row per distinct canonical service zone (zone_name).
-- ==============================================================================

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
