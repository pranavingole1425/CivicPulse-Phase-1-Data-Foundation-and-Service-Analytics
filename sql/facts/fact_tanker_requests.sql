-- ==============================================================================
-- Table: fact_tanker_requests
-- Holds: PII-free TANKER REQUEST service requests kept separate from complaints
--        and excluded from all SLA compliance metrics per client decision DEC-05.
-- Grain: One row per tanker request record (comp_no, reporting_month).
-- ==============================================================================

CREATE OR REPLACE TABLE fact_tanker_requests AS
SELECT
    t.comp_no,
    t.reporting_month,
    t.zone_name,
    t.zone_group,
    t.raw_zone,
    t.locality,
    t.raw_status,
    t.raw_source
FROM read_parquet('{fact_tanker_requests_parquet}') AS t;
