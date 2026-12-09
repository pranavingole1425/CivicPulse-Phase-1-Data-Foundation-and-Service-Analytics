# CivicPulse Phase 1 – Release Notes (`v1.0.0`)

**Release Date:** December 2026  
**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Engineering Partner:** LogicVeda Technologies  

## Summary of Capabilities
- **Monthly Ingestion & Audit (`v1.0.0`)**: Processes all 12 monthly CSVs (`31,845` raw rows) in any order with SHA-256 idempotency, latest-run quality deduplication, and exact reconciliation (`26,634` loaded + `5,211` quarantined/excluded = `31,845` read).
- **PII-Free Validation & Quarantine**: Strips `CONSUMER` and `MOBILE` fields, rejects `TEST` twins before `COMP_NO` deduplication, preserves multi-channel `all_sources`, isolates `BILLING` and `TANKER REQUEST` exclusions, retains blank zones as `UNALLOCATED`, and normalizes September 2026 `-05:30` timestamps to IST (`DEC-06`).
- **DuckDB + Parquet Analytical Warehouse**: Materializes `fact_complaints` (`26,634` rows), `fact_incidents` (`25,024` incidents), `dim_category`, `dim_zone`, `dim_calendar`, and `daily_service_metrics` (`34,290` daily rows).
- **SLA & Leakage Findings**: Dynamically loads contract targets from `KJSL_complaints_targets.csv`, implements Mon–Sat 10:00–17:30 working-hours and 24x7 clocks, and answers KJSL's core leakage question with configurable Open Point toggles (`DEC-01`–`DEC-11`).
- **Regulatory & Weekly Reporting**: Produces immutable monthly snapshots (`monthly_regulatory_snapshots` and CSV/XLSX/PDF bundles for all 12 months), weekly status bundles (`weekly_complaint_status_2026-10-31.{csv,xlsx,pdf}`) with burst-main remarks, and the Management Findings Report (`6` interactive charts, `3` recommendations).
- **Responsive Streamlit Dashboard**: Delivers all 8 analytical pages plus the Mobile Zone Engineer Overdue View in a responsive blue-and-white enterprise layout with interactive sidebar and page-level filters.
- **Verification**: Audited against `KshipraJalSeva-BRD-v1.0.pdf` (`docs/brd_compliance_audit.md`), verified with Ruff lint/format, `scripts/check_database.py`, `docker compose config`, and all `50` automated Pytest checks (including zero-PII verification).
