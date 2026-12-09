# CivicPulse Phase 1 – Client Review & Acceptance Verification Guide

**Client:** Kshipra Jal Seva Limited (KJSL), Ujjain  
**Reviewer:** Rekha Chouhan (Head of Customer Services, KJSL)  
**Reference BRD:** `KshipraJalSeva-BRD-v1.0.pdf` (`LV/DEL/BRD/2026-121`, Section 12 – Acceptance)  
**Warehouse:** `data/warehouse/civicpulse.duckdb` (built cleanly from `data/raw/*.csv` via `python run_pipeline.py --all`)

This guide answers the three client verification checks directly with runnable SQL queries, file-by-file ingestion reconciliation, idempotent reload verification, and spot-checkable complaint records (`COMP_NO`) so you can verify every figure independently at the review.

---

## Quick Way to Run Any SQL Query Yourself

From the repository root, run any query below in read-only mode against the DuckDB warehouse:

```powershell
# Windows (PowerShell)
.\.venv\Scripts\python.exe -c "import duckdb; c=duckdb.connect('data/warehouse/civicpulse.duckdb', read_only=True); print(c.execute('''<PASTE SQL HERE>''').fetchdf().to_string(index=False))"
```

```bash
# Linux / macOS
.venv/bin/python -c "import duckdb; c=duckdb.connect('data/warehouse/civicpulse.duckdb', read_only=True); print(c.execute('''<PASTE SQL HERE>''').fetchdf().to_string(index=False))"
```

All canonical verification queries are also stored in [sql/analytics/kpi_verification.sql](../sql/analytics/kpi_verification.sql).

---

## Check 1 — Three Review Figures Reproduced by Self-Service SQL Queries

### Figure 1: 12-Month Overall Complaints & SLA Compliance (`fact_complaints`)
- **Reported Figures (Provisional, `SLA_CLOCK_STOP=close_dt`, Open Point 1):**
  - **Total / Registered Complaints:** `26,634` (`23,982` resolved, `2,652` open)
  - **Within SLA / Late:** `18,168` within SLA, `5,814` late → **`75.8%` SLA compliance**
  - **Resolution Time:** **`7.5` hours** median, **`35.78` hours** P90

```sql
SELECT
    COUNT(*) AS total_complaints,
    COUNT(*) FILTER (WHERE is_resolved) AS resolved_complaints,
    COUNT(*) FILTER (WHERE NOT is_resolved) AS open_complaints,
    COUNT(*) FILTER (WHERE is_within_sla IS TRUE) AS within_sla_count,
    COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_resolved_count,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS sla_compliance_pct,
    ROUND(
        MEDIAN(sla_resolution_hours) FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL),
        2
    ) AS median_resolution_hours,
    ROUND(
        QUANTILE_CONT(sla_resolution_hours, 0.90)
            FILTER (WHERE is_resolved AND sla_resolution_hours IS NOT NULL),
        2
    ) AS p90_resolution_hours
FROM fact_complaints;
```

### Figure 2: 12-Month 6-Hour Incident Clustering (`fact_incidents`)
- **Reported Figures (6-hour same-category, same-zone, same-locality window):**
  - **Total Incidents:** `25,024` (covering all `26,634` complaints)
  - **Multi-Complaint Burst Incidents (`>= 2` complaints):** `1,512` incidents (`3,122` complaints)
  - **Incident SLA Compliance:** **`74.7%`**

```sql
SELECT
    COUNT(*) AS total_incidents,
    SUM(complaint_count) AS total_associated_complaints,
    COUNT(*) FILTER (WHERE complaint_count > 1) AS multi_complaint_incidents,
    SUM(complaint_count) FILTER (WHERE complaint_count > 1) AS complaints_in_multi_incidents,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_within_sla IS NOT NULL), 0),
        1
    ) AS incident_sla_compliance_pct
FROM fact_incidents;
```

### Figure 3: October 2026 Monthly Regulator Return (`monthly_regulatory_snapshots`)
- **Reported Figures (immutable filed snapshot, whole-number % per `KJSL_report_formats.pdf`):**

| Category | Registered | Within Time | Late | Pending | % Within Time |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `CONTAMINATED WATER` | 94 | 52 | 25 | 17 | **55** |
| `LEAKAGE` | 684 | 526 | 59 | 99 | **77** |
| `LOW PRESSURE` | 315 | 260 | 6 | 49 | **83** |
| `METER FAULT` | 41 | 29 | 3 | 9 | **71** |
| `NO WATER` | 524 | 265 | 194 | 65 | **51** |
| `SEWER OVERFLOW` | 270 | 118 | 120 | 32 | **44** |

```sql
SELECT category, registered, within_time, late, pending, pct_within_time
FROM monthly_regulatory_snapshots
WHERE reporting_month = '2026-10'
ORDER BY category;
```

---

## Check 2 — Idempotent Reload Proof & File-by-File Reconciliation

### 2.1 File-by-File Reconciliation (`rows_read == rows_loaded + rows_rejected`)
Every monthly CSV export reconciles exactly with `0` unaccounted rows (`ingestion_log`, `WHERE status = 'SUCCESS'`):

| Month | Source CSV | Rows Read | Rows Loaded | Rows Set Aside | Diff |
| :--- | :--- | ---: | ---: | ---: | ---: |
| `2025-11` | `KJSL_complaints_2025_11.csv` | 2,101 | 1,751 | 350 | **0** |
| `2025-12` | `KJSL_complaints_2025_12.csv` | 2,034 | 1,695 | 339 | **0** |
| `2026-01` | `KJSL_complaints_2026_01.csv` | 2,253 | 1,871 | 382 | **0** |
| `2026-02` | `KJSL_complaints_2026_02.csv` | 2,201 | 1,838 | 363 | **0** |
| `2026-03` | `KJSL_complaints_2026_03.csv` | 2,050 | 1,736 | 314 | **0** |
| `2026-04` | `KJSL_complaints_2026_04.csv` | 2,506 | 2,111 | 395 | **0** |
| `2026-05` | `KJSL_complaints_2026_05.csv` | 2,895 | 2,382 | 513 | **0** |
| `2026-06` | `KJSL_complaints_2026_06.csv` | 2,903 | 2,430 | 473 | **0** |
| `2026-07` | `KJSL_complaints_2026_07.csv` | 3,407 | 2,840 | 567 | **0** |
| `2026-08` | `KJSL_complaints_2026_08.csv` | 3,699 | 3,095 | 604 | **0** |
| `2026-09` | `KJSL_complaints_2026_09.csv` | 3,484 | 2,957 | 527 | **0** |
| `2026-10` | `KJSL_complaints_2026_10.csv` | 2,312 | 1,928 | 384 | **0** |
| **Total** | **12 monthly files** | **31,845** | **26,634** | **5,211** | **0** |

**SQL query to verify reconciliation in `ingestion_log`:**
```sql
SELECT
    reporting_month,
    file_name,
    rows_read,
    rows_loaded,
    rows_rejected,
    rows_read - (rows_loaded + rows_rejected) AS diff,
    status
FROM ingestion_log
WHERE status = 'SUCCESS'
QUALIFY ROW_NUMBER() OVER (PARTITION BY reporting_month ORDER BY completed_at DESC) = 1
ORDER BY reporting_month;
```

### 2.2 Loading Any Month Twice Keeps Counts Unchanged
Each ingested file's SHA-256 checksum is stored in `ingestion_log`. Reloading an already-loaded file skips processing (`status = 'SKIPPED_ALREADY_LOADED'`) with `0` new rows added or overwritten:

```powershell
# 1. Check count before reload (26,634 total; 1,928 for 2026-10)
.\.venv\Scripts\python.exe -c "import duckdb; c=duckdb.connect('data/warehouse/civicpulse.duckdb', read_only=True); print(c.execute(\"SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE reporting_month='2026-10') AS oct_rows FROM fact_complaints\").fetchdf())"

# 2. Load 2026-10 again
.\.venv\Scripts\python.exe run_pipeline.py --month 2026-10

# 3. Verify counts are unchanged and latest ingestion_log entry is SKIPPED_ALREADY_LOADED
.\.venv\Scripts\python.exe -c "import duckdb; c=duckdb.connect('data/warehouse/civicpulse.duckdb', read_only=True); print(c.execute(\"SELECT COUNT(*) AS total, COUNT(*) FILTER (WHERE reporting_month='2026-10') AS oct_rows FROM fact_complaints\").fetchdf()); print(c.execute(\"SELECT reporting_month, status, rows_read, rows_loaded, rows_rejected FROM ingestion_log ORDER BY completed_at DESC LIMIT 1\").fetchdf())"
```

---

## Check 3 — Late Leak Repairs by Zone & Sample Spot-Check Verification

### 3.1 Which Zones Miss the Leak Repair Target Most Often (`LEAKAGE`, 24h `WORKING` Clock)
Under the contract target (`KJSL_complaints_targets.csv`: `LEAKAGE` = `24` hours, `WORKING` clock `Mon–Sat 10:00–17:30`), **Zone 4** misses the leak repair target most often (`183` late repairs, `81.0%` SLA), followed by **Zone 7** (`114` late repairs across `ZONE 7` / `7A` / `7B`, `89.3%` SLA) and **Zone 9** (`72` late repairs, `83.6%` SLA):

| Miss Rank | Zone | Total Leakage | Resolved Leakage | Late Repairs | Leakage SLA % |
| :---: | :--- | ---: | ---: | ---: | ---: |
| 1 | **ZONE 4** | 1,061 | 962 | **183** | **81.0%** |
| 2 | **ZONE 7** *(group)* | 1,181 | 1,064 | **114** | **89.3%** |
| 3 | **ZONE 9** | 497 | 440 | **72** | **83.6%** |
| 4 | **ZONE 3** | 768 | 700 | **62** | **91.1%** |
| 5 | **ZONE 10** | 738 | 652 | **60** | **90.8%** |
| 6 | **ZONE 12** | 680 | 614 | **58** | **90.6%** |
| 7 | **ZONE 1** | 664 | 598 | **55** | **90.8%** |
| 8 | **ZONE 8** | 703 | 630 | **53** | **91.6%** |
| 9 | **ZONE 11** | 614 | 559 | **49** | **91.2%** |
| 10 | **ZONE 2** | 650 | 579 | **49** | **91.5%** |
| 11 | **ZONE 6** | 609 | 536 | **43** | **92.0%** |
| 12 | **ZONE 5** | 522 | 468 | **36** | **92.3%** |
| 13 | **UNALLOCATED** | 371 | 333 | **34** | **89.8%** |

*(Zone 7 sub-zone detail: `ZONE 7` = `397` total / `36` late / `90.1%`; `ZONE 7A` = `371` / `33` late / `90.0%`; `ZONE 7B` = `413` / `45` late / `87.9%`.)*

**SQL query to reproduce Zone Leakage Ranking:**
```sql
SELECT
    ROW_NUMBER() OVER (
        ORDER BY
            COUNT(*) FILTER (WHERE is_late IS TRUE) DESC,
            ROUND(
                100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
                / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
                1
            ) ASC
    ) AS miss_rank,
    zone_group AS zone,
    COUNT(*) AS total_leakage,
    COUNT(*) FILTER (WHERE is_resolved) AS resolved_leakage,
    COUNT(*) FILTER (WHERE is_late IS TRUE) AS late_repairs,
    ROUND(
        100.0 * COUNT(*) FILTER (WHERE is_within_sla IS TRUE)
        / NULLIF(COUNT(*) FILTER (WHERE is_resolved AND is_within_sla IS NOT NULL), 0),
        1
    ) AS leakage_sla_pct
FROM fact_complaints
WHERE category = 'LEAKAGE'
GROUP BY zone_group
ORDER BY late_repairs DESC, leakage_sla_pct ASC;
```

### 3.2 Spot-Check Sample & Query for Client-Chosen `COMP_NO`s
Example late `LEAKAGE` complaints from `fact_complaints` (each exceeding the `24` working-hour limit):

| `comp_no` | Month | Zone | `reg_dt` | `sla_stop_dt` | Allowed (`WORKING`) | Working Hrs | Late? |
| :--- | :--- | :--- | :--- | :--- | :---: | ---: | :---: |
| `KJ131644` | `2026-06` | `ZONE 4` | `2026-06-01 17:42:00` | `2026-06-30 16:40:00` | 24h | 186.67 | `True` |
| `KJ130114` | `2026-05` | `ZONE 10` | `2026-05-11 09:00:00` | `2026-06-03 19:34:00` | 24h | 157.50 | `True` |
| `KJ143525` | `2026-08` | `ZONE 4` | `2026-08-16 13:36:00` | `2026-09-08 14:31:00` | 24h | 147.02 | `True` |
| `KJ158393` | `2026-10` | `ZONE 4` | `2026-10-03 17:23:00` | `2026-10-27 13:08:00` | 24h | 145.75 | `True` |
| `KJ141870` | `2026-07` | `ZONE 4` | `2026-07-23 07:52:00` | `2026-08-13 13:17:00` | 24h | 138.28 | `True` |

At the review, replace the `COMP_NO` list below with any complaints you select to inspect their timestamps, working-hour calculation, and `is_within_sla` / `is_late` outcome:

```sql
SELECT
    comp_no,
    reporting_month,
    zone_name,
    zone_group,
    reg_dt,
    sla_stop_dt,
    time_allowed_hrs,
    clock_type,
    ROUND(sla_resolution_hours, 2) AS working_hrs,
    is_within_sla,
    is_late,
    status
FROM fact_complaints
WHERE comp_no IN ('KJ131644', 'KJ130114', 'KJ143525', 'KJ158393', 'KJ141870')
ORDER BY comp_no;
```
