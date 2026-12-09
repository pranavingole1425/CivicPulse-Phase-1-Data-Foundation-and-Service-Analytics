# CivicPulse Phase 1 – Day 3 Confirmation & First List of Questions to Client

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Client Contact:** Rekha Chouhan (Head of Customer Services, KJSL) via Team Workspace  
**Reference BRD:** `KshipraJalSeva-BRD-v1.0.pdf` (`LV/DEL/BRD/2026-121`, v1.0, dated 24 November 2026) & `KJSL_report_formats.pdf`  
**BRD Milestone:** Day 3 (`27 Nov 2026`) – Confirm BRD read and submit first list of questions

---

## Confirmation Statement

The LogicVeda project team confirms that we have read and reviewed **Service Analytics Platform for Kshipra Jal Seva Limited, Ujjain (`LV/DEL/BRD/2026-121`, v1.0)** and the accompanying report format layouts (`KJSL_report_formats.pdf`).

---

## First List of Questions for Client Clarification

### 1. SLA & Business Rule Open Points (BRD Section 15)

1. **SLA Clock Stop (`RESOLVED_DT` vs. `CLOSE_DT` — Open Point 1, RC / SJ, due 1 Dec):**
   - In the supplied 12-month files, `RESOLVED_DT` is blank across Nov 2025 – Mar 2026 (`10,639` rows), and from Apr – Oct 2026 `RESOLVED_DT` appears as `CLOSE_DT - 72 hours` (falling earlier than `REG_DT` on ~86% of resolved rows, `16,450` rows), whereas `CLOSE_DT` is populated across all 12 months.
   - **Question:** Should the SLA clock stop at `CLOSE_DT` across all months, or should `RESOLVED_DT` be used where valid? If `CLOSE_DT` is used, should the 3-day auto-close window mentioned in Section 3 be accounted for or kept as recorded?
2. **Incident Resolution Definition (Open Point 2, MP / SJ, due 2 Dec):**
   - **Question:** For multi-complaint incidents grouped within the 6-hour same-type, same-zone, same-locality window, should an incident count as resolved when the **last** constituent complaint is resolved (R17) or when the **first** complaint is resolved?
3. **Historical SLA Targets (Open Point 3, SJ, due 2 Dec):**
   - **Question:** Did any of the time-allowed limits or clock types in `KJSL_complaints_targets.csv` (`LEAKAGE` 24h `WORKING`, `NO WATER` 12h `24X7`, `LOW PRESSURE` 48h `WORKING`, `SEWER OVERFLOW` 8h `24X7`, `CONTAMINATED WATER` 24h `24X7`, `METER FAULT` 72h `WORKING`) change at any point during Nov 2025 – Oct 2026? If so, please share the prior targets and effective dates.
4. **Non-Consumer / Blank Zones & Zone 7 Sub-Zones (Open Point 4, AV, due 4 Dec):**
   - Roughly 4% of rows (`1,269` rows) have a blank `ZONE`, and starting April 2026, `ZONE 7` appears split into `ZONE 7A` and `ZONE 7B` (alongside mixed short/long zone naming such as `Z-01` / `Zone 1`).
   - **Question:** Should blank zones remain under `"Unallocated"` as stated in Rule 5, and should `ZONE 7A` and `ZONE 7B` be reported separately or rolled up under `ZONE 7`?
5. **`TANKER REQUEST` Records (Open Point 5, MP, due 4 Dec):**
   - The files contain `1,249` `TANKER REQUEST` rows, which do not appear in `KJSL_complaints_targets.csv`.
   - **Question:** Are `TANKER REQUEST` entries considered service complaints for SLA/dashboard reporting (and if yes, what is their allowed time and clock type), or should they be excluded alongside `BILLING` disputes?
6. **September 2026 Timestamp Offset (Open Point 6, AV, due before loading):**
   - In `KJSL_complaints_2026_09.csv`, timestamps are shifted by `-05:30` compared to the other 11 months (the morning entry peak shifts from `09:00` to `03:00`, night entries jump to `55.2%`, and `REG_DT` starts at `2026-08-31 21:36:00`).
   - **Question:** Can you confirm that the September 2026 export was generated in UTC and should be normalized by `+05:30` (to IST) in code with an audit flag, without altering the raw file?

### 2. Data Cleaning, Holidays & Report Format Clarifications (BRD Sections 8, 9 & 14)

7. **Public Holiday Calendar (Section 14 / R21, SJ, due 28 Nov):**
   - **Question:** Please share the official list of public holiday dates for Nov 2025 – Oct 2026 (and Nov 2026 onward) to exclude from the `WORKING` clock (`Mon–Sat, 10:00–17:30`).
8. **Proposed Data Cleaning & Quarantine Rules (Section 8):**
   - We observed `102` `TEST` rows sharing a `COMP_NO` with valid complaints, `797` multi-channel/duplicate `COMP_NO` rows, and `372` rows where `CLOSE_DT < REG_DT`.
   - **Question:** Please confirm our proposed handling: (a) reject `TEST` rows before deduplication so genuine complaints sharing a `COMP_NO` are preserved; (b) retain one record per genuine duplicate `COMP_NO` while preserving all source channels and quarantining extra rows; and (c) quarantine `CLOSE_DT < REG_DT` rows with an explicit reason code rather than modifying timestamps.
9. **Monthly Return Denominator & Pending Scope (`KJSL_report_formats.pdf` Page 2):**
   - In the sample Monthly Return layout (`Leakage`: `1,204` Registered = `871` Within time + `290` Late + `43` Pending, `% within time = 72`; `No water`: `966` Registered = `802` + `141` + `23`, `% within time = 83`), the figures satisfy `Registered = Within time + Late + Pending` and `% within time = Within time / Registered` (rounded to a whole number).
   - **Question:** Please confirm whether the regulator return should follow this exact cohort formula (complaints registered in that month, with `% within time = Within time / Registered`), rather than dividing only by resolved complaints (`Within time / (Within time + Late)`).

> **Tracking:** Client responses and provisional defaults are logged in [docs/decision_log.md](decision_log.md) (`DEC-01`–`DEC-11`).
