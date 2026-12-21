# CivicPulse Phase 1 – Five Core Service Measures

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Client Contact for Agreement:** Rekha Chouhan (Head of Customer Services, KJSL) via Team Workspace  
**Authoritative Implementation:** [src/analytics/measures.py](../src/analytics/measures.py)

## Core Measure Definitions

1. **Volume:** Total deduplicated complaints (`fact_complaints`, excluding `BILLING`, `TEST`, and `TANKER REQUEST`) or 6-hour same-category/zone/locality incidents (`fact_incidents`) registered in the selected scope.
2. **Median Time to Close:** Middle (50th percentile) elapsed SLA-clock hours from `REG_DT` to the resolved timestamp (`CLOSE_DT - 3 calendar days` before `2026-04-01`; `RESOLVED_DT` from `2026-04-01` onwards) across resolved records.
3. **90th Percentile Time to Close (P90):** Continuous 90th percentile elapsed SLA-clock hours across resolved records, showing the upper tail of resolution times.
4. **Open Backlog:** Count of complaints (`NOT is_resolved`) or incidents (`incident_status = 'OPEN'`, `< 90%` constituent complaints resolved) still unresolved as of the snapshot timestamp (`2026-11-01 00:00:00`).
5. **Share Closed Within Time Allowed:** Percentage of SLA-evaluated resolved records closed within their registration-date target (`LEAKAGE`: 48h `WORKING` before `2026-04-01`, 24h `WORKING` from `2026-04-01` onwards); the monthly regulator return instead uses the whole-integer cohort formula `Within time / Registered × 100`.

## Client Agreement & Verification References

- **Written client replies:** Tracked in [docs/decision_log.md](decision_log.md) (`DEC-01`–`DEC-08`) and [docs/business_rules.md](business_rules.md).
  - **Confirmed by Rekha Chouhan (RC):** SLA clock stop at `RESOLVED` (`DEC-01`), incident `>= 90%` resolution threshold (`DEC-02`), `LEAKAGE` 48h → 24h shift (`DEC-03`), Zone 7A/7B split (`DEC-04`), `TANKER REQUEST` exclusion (`DEC-05`), and September 2026 `+05:30` IST shift (`DEC-06`).
  - **Pending written confirmation from Sunita Joshi (SJ):** `CONTAMINATED WATER` clock (`DEC-03`), blank zones (`DEC-04`), public holiday list (`DEC-07`), and final duplicates/exclusions lock for regulatory returns (`DEC-08`).
- **Verified review figures & stored SQL queries:** See [docs/client_review_verification.md](client_review_verification.md) (Section 3) and [sql/analytics/kpi_verification.sql](../sql/analytics/kpi_verification.sql).
