# CivicPulse Phase 1 – Client Review & Acceptance Verification Guide

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Reviewer:** Rekha Chouhan (Head of Customer Services, KJSL)  
**Reference BRD:** `KshipraJalSeva-BRD-v1.0.pdf` (`LV/DEL/BRD/2026-121`, Section 12 – Acceptance)  
**Warehouse:** `data/warehouse/civicpulse.duckdb` (rebuilt cleanly from `data/raw/*.csv` via `python run_pipeline.py --all`)

This guide incorporates all confirmed client clarifications and provides independently executable DuckDB SQL queries, spot-check tables, and file-by-file reconciliation so you can verify every figure at both **Complaint Level** and **Incident Level**.

---

## 1. Methodology & Status Distinction

### A. Confirmed Client Decisions
1. **Resolution Clock Stop (`RESOLVED`, not `CLOSED`):**
   - `CLOSED` is an automated status applied three calendar days after resolution.
   - **Before `2026-04-01`** (`reg_dt < 2026-04-01`): `RESOLVED_DT` is absent in the raw registers, so resolution timestamp is reconstructed as **`CLOSE_DT - 3 calendar days`**.
   - **From `2026-04-01` onwards** (`reg_dt >= 2026-04-01`): **`RESOLVED_DT`** is used directly. `CLOSE_DT` is never substituted if `RESOLVED_DT` is missing.
2. **Historical Leakage SLA Rule (Selected by Registration Date):**
   - `LEAKAGE` registered **before `2026-04-01`**: **48 hours** (`WORKING` clock).
   - `LEAKAGE` registered **from `2026-04-01` onwards**: **24 hours** (`WORKING` clock).
3. **Incident Resolution Rule (`>= 90%` Threshold):**
   - Complaints of the same canonical category, zone, and locality registered within **6 hours** form one incident (`fact_incidents`).
   - An incident is marked `RESOLVED` when at least **`90%` (ceiling)** of its constituent complaints are resolved (`required_resolved_count = CEIL(0.90 * complaint_count)`), using the timestamp of the complaint resolution that first crosses the 90% threshold.
4. **Dual-Level Reporting:** Every operational measure is reported separately at **Complaint Level** and **Incident Level** (core measure expressions defined once each in [src/analytics/measures.py](../src/analytics/measures.py)), while the **Monthly Regulator Return remains strictly complaint-based**.

### B. Agreed Core Measure Definitions (Single Module: `src/analytics/measures.py`)
| Measure | Function (`src/analytics/measures.py`) | Operational Definition | Regulator Return Variant | Agreement Status |
| :--- | :--- | :--- | :--- | :--- |
| **Volume** | `volume_sql()` | `COUNT(*)` deduplicated complaints (`fact_complaints`) or 6h clusters (`fact_incidents`); `BILLING`, `TEST`, `TANKER REQUEST` excluded | `Registered` per reporting month | Confirmed (`DEC-05`, `DEC-08` pending SJ lock) |
| **Median Time to Close** | `median_time_to_close_sql()` | `MEDIAN` elapsed SLA-clock hours across resolved records (`CLOSE_DT - 3d` < `2026-04-01`; `RESOLVED_DT` >= `2026-04-01`) | Not in monthly return layout | Confirmed clock stop (`DEC-01`) |
| **90th Percentile Time to Close (P90)** | `p90_time_to_close_sql()` | `QUANTILE_CONT(..., 0.90)` elapsed SLA-clock hours across resolved records | Not in monthly return layout | Confirmed clock stop (`DEC-01`) |
| **Open Backlog** | `open_backlog_sql()` | Unresolved count as of `2026-11-01 00:00:00` (`NOT is_resolved` or `incident_status = 'OPEN'`) | `Pending` as of month-end (`NOT resolved_by_month_end`) | Confirmed (`DEC-01`, `DEC-02`) |
| **Share Closed Within Time Allowed** | `within_time_allowed_pct_sql()` | `Within time / SLA-evaluated resolved × 100` (1 decimal; `LEAKAGE` 48h < `2026-04-01`, 24h >= `2026-04-01`) | `Within time / Registered × 100` (whole integer cohort formula) | `LEAKAGE` Confirmed (`DEC-03`); `CONTAMINATED WATER` clock & holidays pending SJ (`DEC-03`, `DEC-07`) |

### C. Existing BRD Requirements Preserved
- **Working Hours (`Rule 3` / `R19`):** Monday–Saturday, `10:00 AM` to `5:30 PM` (`7.5` hours/day) for `LEAKAGE`, `LOW PRESSURE`, and `METER FAULT`; `24X7` clock for `NO WATER`, `SEWER OVERFLOW`, and `CONTAMINATED WATER`.
- **Exclusions & Validation (`R4`–`R6`, `Rule 4`, `Rule 6`):** `BILLING` disputes (`2,876` rows) and `TEST` rows (`102` rows, evaluated before deduplication) are excluded; blank zones (`1,269` rows) are retained as `UNALLOCATED`; zero PII (`CONSUMER`, `MOBILE` stripped); `rows_read == rows_loaded + rows_rejected` enforced on every file.
- **Immutable Monthly Snapshots (`R23`):** Filed snapshots in `monthly_regulatory_snapshots` are never modified by subsequent monthly loads (e.g., loading November 2026+ does not alter October 2026).

### D. Technical Assumptions & Empirical Data Limitation
- **Raw `RESOLVED` Earlier-than-Registration Anomaly:** On **`21,358`** of the `23,982` resolved rows (`89.1%`), the raw `RESOLVED_DT` (Apr–Oct 2026) or reconstructed `CLOSE_DT - 3 days` (Nov 2025–Mar 2026) falls earlier than `REG_DT` in the source CSVs. Rather than silently overwriting timestamps or substituting `CLOSE_DT`, raw timestamps are preserved untouched, `has_resolved_before_reg_anomaly` flags these rows for audit, elapsed SLA durations are clamped at `0.0` hours, and effective backlog exit dates use `GREATEST(reg_date, sla_stop_date)` so daily/weekly backlog balances stay exact.
- **End-of-Period Snapshot Date (`AS_OF_TIMESTAMP`):** Open backlog ageing is evaluated as of `2026-11-01 00:00:00`.

### E. Remaining Unresolved Questions (Pending Client Input)
- **Public Holiday List (`R21` / `DEC-07`):** No client public holiday CSV has been supplied yet (`HOLIDAYS_FILE` unset); only Sundays are excluded from `WORKING` hours until supplied.
- **Zone 7A/7B Rollup (`DEC-04`) & `TANKER REQUEST` (`DEC-05`):** Preserved as `ZONE 7A`/`ZONE 7B` (with `zone_group = ZONE 7`) and `EXCLUDED_TANKER_REQUEST` (`1,249` rows) until formal sign-off.
- **Register `RESOLVED_DT` Capture Audit:** Recommend investigating why the 2019 complaint register records `RESOLVED_DT = CLOSE_DT - 72h` earlier than `REG_DT` on most complaints.

---

## 2. How to Run the SQL Verification Scripts Yourself

Run any standalone SQL file in [sql/](../sql/) read-only against `data/warehouse/civicpulse.duckdb`:

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -c "import duckdb; c=duckdb.connect('data/warehouse/civicpulse.duckdb', read_only=True); print(c.execute('''<PASTE SQL HERE>''').fetchdf().to_string(index=False))"
```

Available standalone scripts:
- [sql/complaint_metrics.sql](../sql/complaint_metrics.sql) — Complaint-level KPIs, monthly trends, zone ranking
- [sql/incident_metrics.sql](../sql/incident_metrics.sql) — Incident-level KPIs (`>= 90%` threshold), monthly trends, zone ranking
- [sql/leakage_sla_analysis.sql](../sql/leakage_sla_analysis.sql) — 48h vs 24h Leakage SLA across Complaint & Incident levels
- [sql/zone_performance.sql](../sql/zone_performance.sql) — Side-by-side Complaint-Level and Incident-Level zone rankings
- [sql/monthly_regulatory_return.sql](../sql/monthly_regulatory_return.sql) — October 2026 complaint-based regulatory return & reproducibility query
- [sql/complaint_spot_check.sql](../sql/complaint_spot_check.sql) — Complaint-level raw vs reconstructed timestamp audit
- [sql/incident_spot_check.sql](../sql/incident_spot_check.sql) — Incident 90% threshold & constituent complaint mapping audit

---

## 3. Three Independent Review Figures & Reproducibility Queries

### Figure 1 (Complaint Level): 12-Month Overall Performance (`fact_complaints`)
- **Registered Complaints:** `26,634` (`23,982` resolved, `2,652` pending)
- **Within SLA / Late:** `23,464` within SLA, `518` late → **`97.8%` SLA compliance**
- **Duration:** `0.00` hrs median, `0.65` hrs P90 *(reflecting clamped `resolved_timestamp < reg_dt` rows documented in Section 1D)*

```sql
SELECT
    'Complaint Level' AS measure_level,
    COUNT(*)::INTEGER AS registered_complaints,
    COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved)::INTEGER AS pending_complaints,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_complaints,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_complaints,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS sla_compliance_pct,
    ROUND(MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved), 2) AS median_resolution_hours,
    ROUND(QUANTILE_CONT(sla_resolution_hours, 0.90) FILTER (WHERE is_resolved), 2) AS p90_resolution_hours
FROM fact_complaints;
```

### Figure 2 (Incident Level): 12-Month 6-Hour Cluster Performance (`fact_incidents`, `>= 90%` Threshold)
- **Total Incidents:** `25,024` (associated complaints: `26,634`; multi-complaint clusters: `1,512`)
- **Resolved / Open:** `22,387` resolved incidents, `2,637` open incidents (`< 90%` resolved)
- **Within SLA / Late:** `21,874` within SLA, `513` late → **`97.7%` Incident SLA compliance** (`0.00` hrs median, `2.53` hrs P90)

```sql
SELECT
    'Incident Level (90% Threshold)' AS measure_level,
    COUNT(*)::INTEGER AS total_incidents,
    COALESCE(SUM(complaint_count), 0)::INTEGER AS associated_complaints,
    COUNT(*) FILTER (WHERE complaint_count > 1)::INTEGER AS multi_complaint_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'RESOLVED')::INTEGER AS resolved_incidents,
    COUNT(*) FILTER (WHERE incident_status = 'OPEN')::INTEGER AS open_incidents,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE)::INTEGER AS within_sla_incidents,
    COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_incidents,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0),
        1
    ) AS incident_sla_compliance_pct,
    ROUND(MEDIAN(duration_hours) FILTER (WHERE incident_status = 'RESOLVED'), 2) AS median_resolution_hours,
    ROUND(QUANTILE_CONT(duration_hours, 0.90) FILTER (WHERE incident_status = 'RESOLVED'), 2) AS p90_resolution_hours
FROM fact_incidents;
```

### Figure 3: October 2026 Regulatory Monthly Return (`monthly_regulatory_snapshots`, Complaint-Based)
| Complaint Type | Registered | Within Time | Late | Pending | Percentage Within Time |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `LEAKAGE` | 684 | 594 | 13 | 77 | **87** |
| `NO WATER` | 524 | 460 | 7 | 57 | **88** |
| `LOW PRESSURE` | 315 | 281 | 4 | 30 | **89** |
| `SEWER OVERFLOW` | 270 | 240 | 0 | 30 | **89** |
| `CONTAMINATED WATER` | 94 | 79 | 1 | 14 | **84** |
| `METER FAULT` | 41 | 30 | 2 | 9 | **73** |

```sql
SELECT
    category AS "Complaint Type",
    registered AS "Registered",
    within_time AS "Within Time",
    late AS "Late",
    pending AS "Pending",
    pct_within_time AS "Percentage Within Time"
FROM monthly_regulatory_snapshots
WHERE reporting_month = '2026-10'
ORDER BY registered DESC, category;
```

---

## 4. File-by-File Reconciliation & Duplicate Load Verification

Every monthly CSV satisfies `rows_read == rows_loaded + rows_rejected` (`31,845 == 26,634 + 5,211`, `0` diff across all 12 files), and reloading any month (`python run_pipeline.py --month 2026-10`) logs `status = 'SKIPPED_ALREADY_LOADED'` with `rows_loaded = 0` and unchanged warehouse counts (`26,634` complaints, `25,024` incidents):

```sql
SELECT reporting_month, file_name, rows_read, rows_loaded, rows_rejected,
       rows_read - (rows_loaded + rows_rejected) AS diff, status
FROM ingestion_log
WHERE status = 'SUCCESS'
ORDER BY reporting_month;
```

---

## 5. Recalculated Leakage Performance (48h Pre-Apr 2026 vs 24h Apr 2026+)

- **Pre-Apr 2026 (`48h WORKING` SLA):** `3,038` total leakage complaints, `2,739` resolved, `2,722` within SLA, `17` late, `299` pending → **`99.4%` SLA compliance**.
- **Apr 2026+ (`24h WORKING` SLA):** `6,020` total leakage complaints, `5,396` resolved, `5,242` within SLA, `154` late, `624` pending → **`97.1%` SLA compliance**.

### Complaint-Level vs Incident-Level Leakage Zone Rankings
| Miss Rank | Zone | Complaint Total | Complaint Late | Complaint SLA % | Incident Total | Incident Late (90% Rule) | Incident SLA % |
| :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | **ZONE 4** | 1,061 | **48** | **95.0%** | 941 | **46** | **94.5%** |
| 2 | **ZONE 7** *(group)* | 1,181 | **24** | **97.7%** | 1,087 | **24** | **97.5%** |
| 3 | **ZONE 9** | 497 | **21** | **95.2%** | 469 | **21** | **94.9%** |
| 4 | **ZONE 2** | 650 | **13** | **97.8%** | 600 | **13** | **97.5%** |
| 5 | **ZONE 3** | 768 | **11** | **98.4%** | 696 | **11** | **98.2%** |

> **Zone 7 Split Detail (`DEC-04`):** Under the confirmed split (`zone_name`), `ZONE 7` (pre-Apr 2026) has `397` leakage complaints (`1` late, `99.7%` SLA), `ZONE 7A` (Apr 2026+) has `371` (`8` late, `97.6%` SLA), and `ZONE 7B` (Apr 2026+) has `413` (`15` late, `96.0%` SLA).

---

## 6. Manual Spot-Check Verification (Complaints & Incidents)

Run [sql/complaint_spot_check.sql](../sql/complaint_spot_check.sql) or substitute any `COMP_NO` values below:
- **Pre-April 2026 (`CLOSE_DT - 3 days`, `48h WORKING` SLA):** e.g., `KJ104103` (`2025-11`, `ZONE 8`, `reg_dt = 2025-11-26 09:00`, `close_dt = 2025-12-13 07:13:54` → reconstructed `2025-12-10 07:13:54`, `90.00` working hrs, `Late`), `KJ119098` (`2026-03-31 10:44`, `close_dt = 2026-04-16 18:06` → reconstructed `2026-04-13 18:06`, `89.27` working hrs, `Late` against `48h`), `KJ100493` (`2025-11-06 09:03`, `close_dt = 2025-11-16 12:22` → reconstructed `2025-11-13 12:22`, `47.37` working hrs, `Within SLA` against `48h`).
- **April 2026+ (`RESOLVED_DT`, `24h WORKING` SLA):** e.g., `KJ131644` (`2026-06-01 17:42`, `resolved_dt = 2026-06-27 16:40`, `171.67` working hrs, `Late`), `KJ158393` (`2026-10-03 17:23`, `resolved_dt = 2026-10-24 13:08`, `130.75` working hrs, `Late`).
- **Incident 90% Threshold Spot Check ([sql/incident_spot_check.sql](../sql/incident_spot_check.sql)):** e.g., `INC-202601-01726` (`4/4` resolved = `100%`, `48h` target, `7.50` working hrs, `Within SLA`), `INC-202605-01977` (`3/4` resolved = `75% < 90%`, stays `OPEN`), `INC-202602-01527` (`2/4` resolved = `50% < 90%`, stays `OPEN`).

```sql
SELECT
    comp_no, incident_id, reporting_month, zone_name, reg_dt, close_dt, resolved_dt,
    sla_stop_dt AS reconstructed_resolved_dt, time_allowed_hrs, clock_type,
    ROUND(sla_resolution_hours, 2) AS sla_hours, is_within_sla, is_late,
    has_resolved_before_reg_anomaly
FROM fact_complaints
WHERE comp_no IN ('KJ104103', 'KJ119098', 'KJ100493', 'KJ131644', 'KJ158393')
ORDER BY reg_dt;
```
