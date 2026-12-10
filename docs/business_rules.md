# CivicPulse Phase 1 – Business Rules Specification

This document consolidates confirmed KJSL client rules from `KshipraJalSeva-BRD-v1.0.pdf`, `KJSL_complaints_targets.csv`, and Ms. Rekha Chouhan's written clarifications, alongside configurable items pending written confirmation from Sunita Joshi.

1. **Reporting Month Assignment (BRD 11.1):** A complaint belongs to the month (`YYYY-MM`) in which it was registered (`REG_DT` after confirmed September `+05:30` IST normalization).
2. **SLA Clock Start (BRD 11.2 & 11.9):** SLA time starts at `REG_DT`. Reopened complaints retain their original `REG_DT`.
3. **Confirmed SLA Clock Stop Endpoint (`resolved_dt_client`):**
   - **Pre-April 2026 (`reg_dt < 2026-04-01`):** `RESOLVED_DT` is absent, so resolution is computed as **`CLOSE_DT - 3 calendar days`** (stated explicitly in reports).
   - **April 2026 Onwards (`reg_dt >= 2026-04-01`):** **`RESOLVED_DT`** is used directly without falling back to `CLOSE_DT`.
   - Note: Because `RESOLVED_DT` in Apr–Oct 2026 exports reflects `CLOSE_DT - 72h`, resolved complaints with `RESOLVED_DT < REG_DT` (`16,450`+ rows) are flagged (`has_resolved_before_reg_anomaly=True`) and evaluated with `0.0` elapsed SLA hours.
4. **SLA Targets (Confirmed Transition + Contract Targets):**
   - `LEAKAGE`: **48 hours** (`WORKING` clock) for complaints registered **before `2026-04-01`**; **24 hours** (`WORKING` clock) from **`2026-04-01` onwards**.
   - `NO WATER`: **12 hours** (`24X7` clock)
   - `LOW PRESSURE`: **48 hours** (`WORKING` clock)
   - `SEWER OVERFLOW`: **8 hours** (`24X7` clock)
   - `CONTAMINATED WATER`: **24 hours** (`CONTAMINATED_WATER_CLOCK=24X7` default per `KJSL_complaints_targets.csv`; configurable pending Sunita Joshi confirmation)
   - `METER FAULT`: **72 hours** (`WORKING` clock)
5. **Working Hours Clock (BRD 7.6 & 11.3):**
   - Working days: **Monday to Saturday** (Sunday excluded), **10:00 AM to 5:30 PM** (`7.5` hours/day).
   - Public holidays: Excluded when supplied via `HOLIDAYS_FILE` (**Pending Sunita Joshi**).
6. **Zone 7 Split & Blank Zones (BRD 11.5 & Client Confirmation):**
   - Report **`ZONE 7`** as one zone prior to `2026-04-01`, and report **`ZONE 7A`** and **`ZONE 7B`** **separately** from `2026-04-01` onwards (`ROLLUP_ZONE7_SUBZONES=false`, zone outputs grouped by `zone_name`).
   - Blank `ZONE` values (`1,269` rows) are never dropped and are retained under **`UNALLOCATED`** (**Pending Sunita Joshi confirmation**).
7. **Tanker Requests & Scope Exclusions (BRD 5.2, 11.4, 11.6 & Client Confirmation):**
   - **`TANKER REQUEST`** (`1,249` rows): **Confirmed NOT complaints** — excluded from all SLA figures and complaint totals (`EXCLUDED_TANKER_REQUEST`), and reported separately by zone in `fact_tanker_requests` for Mr. Parmar.
   - `BILLING`: Out of scope (`EXCLUDED_BILLING`).
   - `TEST`: Non-genuine records (`TEST_RECORD`), rejected **before** `COMP_NO` deduplication so genuine twin complaints are preserved.
   - Duplicates / exclusions lock: Written confirmation from Sunita Joshi pending before locking final regulator figures.
8. **September 2026 UTC-to-IST Shift (Confirmed):** Add `+05:30` IST to all September 2026 timestamps during cleaning without altering raw CSV files.
9. **Incident Grouping & `90%` Resolution Threshold (BRD 7.5 & Client Confirmation):** Same canonical category, `zone_name`, and `locality` within 6 hours form one incident; an incident is **`RESOLVED`** when **`>= 90%`** (`CEIL(0.90 * complaint_count)`) of its constituent complaints are resolved, evaluated at that threshold-crossing resolution timestamp.
10. **Percentage Rounding & Zero PII:** Dashboard displays 1 decimal place; Monthly Regulator Return displays whole numbers (`Registered` denominator). Raw CSVs are immutable and `CONSUMER`/`MOBILE` never leave `data/raw/`.
