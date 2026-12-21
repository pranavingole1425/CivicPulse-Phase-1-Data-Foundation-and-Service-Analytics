# CivicPulse Phase 1 – Management Findings Report

**ZONE 4** misses the leak repair target most often (**48 late repairs** out of 962 resolved leaks, **95.0%** on time), followed by **ZONE 9** (**21 late** out of 440, **95.2%**) and **ZONE 7B** after the April 2026 zone split (**15 late** out of 372, **96.0%**). Over the twelve months from November 2025 to October 2026, leak repair performance got **worse** by **2.0 percentage points**: on-time repairs fell from **99.1%** in the first six months (Nov 2025 – Apr 2026, when five of the six months carried a 48-working-hour target) to **97.1%** in the second six months (May 2026 – Oct 2026, entirely under the tighter 24-working-hour target), reaching its lowest month in **July 2026 (96.1%)**.

- **Client:** Kshipra Jal Seva Limited (KJSL), Ujjain
- **Prepared by:** LogicVeda Technologies – Data Science & Analytics
- **Dataset Period:** November 2025 – October 2026 (12 Monthly Register Exports)
- **Heading Order Note:** Follows the 10-section management report order implemented in [src/reporting/findings_report.py](../src/reporting/findings_report.py) per BRD Section 13 (`KshipraJalSeva-BRD-v1.0.pdf` and `KJSL_report_formats.pdf` are external Documents not stored inside this repository).
- **Confirmed SLA Clock Rule (`resolved_dt_client`):** SLA time stops at **resolution**, not administrative closure (`CLOSE_DT`, +3 days auto-close). Before `2026-04-01`, resolution is reconstructed as `CLOSE_DT - 3 calendar days`; from `2026-04-01` onwards, `RESOLVED_DT` is used directly without falling back to `CLOSE_DT`.
- **Regulatory Lock Notice:** Final regulator snapshot sign-off remains pending written confirmation from **Sunita Joshi** on duplicates/exclusions, `CONTAMINATED WATER` clock (`24X7` vs `WORKING`), public holiday list, and blank zones (`UNALLOCATED`).

---

## 1. Executive Summary

Across all 12 monthly exports (**31,845** raw rows read), **26,634** validated non-billing, non-tanker service complaints were loaded into DuckDB (`fact_complaints`) and grouped into **25,024** distinct 6-hour service incidents (`fact_incidents`, including **1,512** multi-complaint burst clusters evaluated at the client-confirmed **>= 90%** resolution threshold). Overall complaint-level SLA compliance across **23,982** resolved complaints is **97.8%** (**23,464** within SLA, **518** late; median **0.00 hrs**, P90 **0.65 hrs**). Overall incident-level SLA compliance across **22,387** resolved incidents is **97.7%** (**21,874** within SLA, **513** late; median **0.00 hrs**, P90 **2.53 hrs**). Separately, **1,249** tanker service requests are excluded from complaints and SLA denominators and reported by zone for Mr. Parmar.

---

## 2. Client's Main Question

> **"Which zones miss the leak repair target most often, and is it getting better or worse over the twelve months?"**

1. **Worst Zones (Both Complaint Level & Incident Level):** **ZONE 4** misses the leak repair target most often (**48 late** complaints / **95.0%** SLA; **46 late** incidents / **94.5%** SLA), followed by **ZONE 9** (**21 late** complaints / **95.2%** SLA; **21 late** incidents / **94.9%** SLA) and **ZONE 7B** (**15 late** complaints / **96.0%** SLA; **15 late** incidents / **95.5%** SLA).
2. **12-Month Direction:** Performance got **worse** (**-2.0 percentage points**): **99.1%** in H1 (`2025-11` to `2026-04`: **31** late out of **3,324** resolved) versus **97.1%** in H2 (`2026-05` to `2026-10`: **140** late out of **4,811** resolved), hitting its lowest point in **2026-07 (96.1%)**. Note that the SLA target tightened from **48 working hours** to **24 working hours** on **1 April 2026**.

---

## 3. Key Findings

- **Highest operational volume:** Leakage accounts for **9,058** registered complaints (**8,135** resolved, **171** late, **97.9%** overall SLA).
- **SLA Regime Shift (`2026-04-01`):**

| SLA Regime | Target (hrs) | Total Leakage | Resolved | Late Repairs | SLA % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Pre-Apr 2026 (`48h WORKING`, `CLOSE_DT - 3d`) | 48 | 3,038 | 2,739 | 17 | 99.4% |
| Apr 2026+ (`24h WORKING`, `RESOLVED_DT`) | 24 | 6,020 | 5,396 | 154 | 97.1% |

- **Zone 7 Split (`DEC-04`):** `ZONE 7` (pre-Apr 2026) recorded **397** leaks (**363** resolved, **1** late, **99.7%** SLA). From April 2026 onwards, `ZONE 7A` recorded **371** leaks (**329** resolved, **8** late, **97.6%** SLA) and `ZONE 7B` recorded **413** leaks (**372** resolved, **15** late, **96.0%** SLA).
- **Open Backlog (`2026-11-01 00:00:00`):** **2,652** open complaints (**2,635** overdue, **99.4%**) and **2,637** open incidents (**2,620** overdue, **99.4%**).

---

## 4. Worst-Performing Zones (Leakage Repair Ranking)

*Top 5 worst zones plus split Zone 7 reference (full 15-row rankings available in [reports/management/KJSL_Management_Findings_Report.md](../reports/management/KJSL_Management_Findings_Report.md) and `sql/leakage_sla_analysis.sql`).*

| Miss Rank | Zone | Complaint Total | Complaint Resolved | Complaint Late | Complaint SLA % | Incident Total | Incident Late (90% Rule) | Incident SLA % |
| :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | **ZONE 4** | 1,061 | 962 | 48 | 95.0% | 941 | 46 | 94.5% |
| 2 | **ZONE 9** | 497 | 440 | 21 | 95.2% | 469 | 21 | 94.9% |
| 3 | **ZONE 7B** *(Apr+)* | 413 | 372 | 15 | 96.0% | 373 | 15 | 95.5% |
| 4 | **ZONE 2** | 650 | 579 | 13 | 97.8% | 600 | 13 | 97.5% |
| 5 | **ZONE 3** | 768 | 700 | 11 | 98.4% | 696 | 11 | 98.2% |
| 7 | **ZONE 7A** *(Apr+)* | 371 | 329 | 8 | 97.6% | 354 | 8 | 97.4% |
| 15 | **ZONE 7** *(Pre-Apr)* | 397 | 363 | 1 | 99.7% | 360 | 1 | 99.7% |

- **Chart 1:** [chart_01_zone_leakage_misses.html](../reports/management/charts/chart_01_zone_leakage_misses.html) — Late Leakage Repairs by Zone (Nov 2025 – Oct 2026)

---

## 5. Twelve-Month Trend Analysis

| Month | SLA Target (hrs) | Total Leakage | Resolved | Late | SLA % |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 2025-11 | 48 | 601 | 546 | 3 | 99.5% |
| 2025-12 | 48 | 581 | 524 | 5 | 99.0% |
| 2026-01 | 48 | 650 | 592 | 2 | 99.7% |
| 2026-02 | 48 | 644 | 565 | 2 | 99.6% |
| 2026-03 | 48 | 562 | 512 | 5 | 99.0% |
| 2026-04 | 24 | 667 | 585 | 14 | 97.6% |
| 2026-05 | 24 | 776 | 701 | 21 | 97.0% |
| 2026-06 | 24 | 848 | 753 | 21 | 97.2% |
| 2026-07 | 24 | 941 | 844 | 33 | **96.1%** |
| 2026-08 | 24 | 1,103 | 994 | 29 | 97.1% |
| 2026-09 | 24 | 1,001 | 899 | 15 | 98.3% |
| 2026-10 | 24 | 684 | 620 | 21 | 96.6% |

- **Chart 2:** [chart_02_leakage_12m_trend.html](../reports/management/charts/chart_02_leakage_12m_trend.html) — 12-Month Leakage SLA Compliance Trend (48h Pre-Apr vs 24h Apr+)
- **Chart 4:** [chart_04_monthly_outcomes.html](../reports/management/charts/chart_04_monthly_outcomes.html) — Monthly Resolution Outcomes (Within Time, Late, Pending)

---

## 6. SLA Performance by Category (Plus Tanker Requests)

| Category | Clock | Complaint Registered | Complaint Resolved | Complaint Late | Complaint SLA % | Incident Total | Incident Late | Incident SLA % |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `METER FAULT` | WORKING (72h) | 611 | 549 | 37 | 93.3% | 606 | 37 | 93.2% |
| `CONTAMINATED WATER`* | 24X7 (24h) | 1,537 | 1,385 | 48 | 96.5% | 1,509 | 48 | 96.5% |
| `NO WATER` | 24X7 (12h) | 7,291 | 6,597 | 155 | 97.7% | 6,792 | 153 | 97.5% |
| `LEAKAGE` | WORKING (48h→24h) | 9,058 | 8,135 | 171 | 97.9% | 8,295 | 169 | 97.7% |
| `LOW PRESSURE` | WORKING (48h) | 4,392 | 3,948 | 81 | 97.9% | 4,213 | 81 | 97.9% |
| `SEWER OVERFLOW` | 24X7 (8h) | 3,745 | 3,368 | 26 | 99.2% | 3,609 | 25 | 99.2% |

*\*`CONTAMINATED WATER` clock (`24X7` vs `WORKING`) pending written confirmation from Sunita Joshi (`DEC-03`).*

**Separate Tanker Request Count (Excluded from SLA):** **1,249** tanker requests across 15 zone buckets led by `ZONE 4` (**148**, 11.8%), `ZONE 3` (**127**, 10.2%), and `ZONE 1` (**109**, 8.7%), stored separately in `fact_tanker_requests` for Mr. Parmar (`DEC-05`).

- **Chart 3:** [chart_03_sla_by_category.html](../reports/management/charts/chart_03_sla_by_category.html) — SLA Compliance (%) by Complaint Category

---

## 7. Incident Analysis (`>= 90%` Resolution Threshold)

- **25,024** incidents group **26,634** complaints (same category, zone, locality within 6 hours).
- **1,512** multi-complaint burst incidents cover **3,122** complaints.
- Under the client-confirmed **>= 90%** rule (`CEIL(0.90 * complaint_count)`), **22,387** incidents are resolved (**2,637** open), with **97.7%** incident-level SLA compliance (**21,874** within SLA, **513** late; median **0.00 hrs**, P90 **2.53 hrs**).
- **Chart 5:** [chart_05_incidents_by_zone.html](../reports/management/charts/chart_05_incidents_by_zone.html) — Multi-Complaint (Burst) Incidents by Zone

---

## 8. Data Quality, Confirmed Adjustments, and Limitations

- **Exact Row Reconciliation:** **31,845** raw rows read = **26,634** loaded + **5,211** quarantined/excluded (`0` diff): `EXCLUDED_BILLING` (**2,876**), `EXCLUDED_TANKER_REQUEST` (**1,249**), `DUPLICATE_RECORD` (**680**), `CLOSE_BEFORE_OPEN` (**304**), `TEST_RECORD` (**102**).
- **Limitations (no invented causes):**
  1. Pipe age, diameter, valve state, pressure logs, crew size, and maintenance history are **not present** in the register.
  2. **21,358** resolved complaints have raw `RESOLVED_DT` (Apr–Oct 2026) or reconstructed `CLOSE_DT - 3d` (Nov 2025–Mar 2026) earlier than `REG_DT`; durations are clamped at `0.0` hrs and flagged via `has_resolved_before_reg_anomaly`.
  3. **2,957** September 2026 rows were shifted `+05:30` from UTC to IST without modifying raw CSVs (`DEC-06`).
  4. **1,045** blank-zone complaints are retained as `UNALLOCATED` pending Sunita Joshi (`DEC-04`).
  5. Public holiday list (`DEC-07`), `CONTAMINATED WATER` clock (`DEC-03`), and duplicates/exclusions lock (`DEC-08`) remain pending written confirmation from Sunita Joshi.
- **Chart 6:** [chart_06_data_quality.html](../reports/management/charts/chart_06_data_quality.html) — Data Quality Quarantined / Excluded Rows by Reason Code

---

## 9. Recommendations (Maximum 3)

1. **Prioritize Leakage Dispatch & Daily Overdue Triage in ZONE 4, ZONE 9, and ZONE 7B:** Review overdue (`>24h` working-hour) leakage queues daily in **ZONE 4** (95.0%, 48 late), **ZONE 9** (95.2%, 21 late), and **ZONE 7B** (96.0%, 15 late vs 97.6% in ZONE 7A).
2. **Close the Four Open Sunita Joshi Sign-Offs & Fix `RESOLVED_DT` Capture:** Obtain written confirmation on public holidays, `CONTAMINATED WATER` clock, `UNALLOCATED` zones, and duplicate/exclusion lock before freezing regulator returns, and update field closure logging so `RESOLVED_DT` captures actual repair completion instead of `CLOSE_DT - 72h`.
3. **Add Peak-Season Repair Capacity & Asset Logging:** Plan surge crew capacity ahead of monsoon peak months (July–August reached **941** and **1,103** leakage complaints) and link repeat 6-hour burst incidents to pipe-segment and pressure records in Phase 2.

---

## 10. Conclusion

Across **31,845** register rows, **ZONE 4** (48 late, 95.0%), **ZONE 9** (21 late, 95.2%), and **ZONE 7B** (15 late, 96.0%) miss leakage repair targets most frequently, and overall leakage compliance moved from **99.1%** in H1 to **97.1%** in H2 (**-2.0 pp**) following the April 2026 shift from 48 to 24 working hours.

---

## Number Traceability (Stored Queries & Dashboard)

| Report Section | Stored SQL Query | Dashboard Page |
| :--- | :--- | :--- |
| Sections 1, 3, 7 (Overall Complaint & Incident KPIs) | [sql/analytics/kpi_verification.sql](../sql/analytics/kpi_verification.sql), [docs/client_review_verification.md](../docs/client_review_verification.md) | `executive_overview.py`, `sla_performance.py` |
| Sections 2, 4, 5 (Zone Ranking, Regime Shift, 12-Month Trend) | [sql/leakage_sla_analysis.sql](../sql/leakage_sla_analysis.sql), [sql/zone_performance.sql](../sql/zone_performance.sql) | `executive_overview.py` (Tab 3), `zone_performance.py` |
| Section 6 (Category SLA & Tanker Requests) | [sql/complaint_metrics.sql](../sql/complaint_metrics.sql), [sql/incident_metrics.sql](../sql/incident_metrics.sql) | `sla_performance.py`, `zone_performance.py` |
| Section 8 (Reconciliation & Quarantine Breakdown) | [reports/data_quality/data_quality_note.md](../reports/data_quality/data_quality_note.md), [sql/analytics/kpi_verification.sql](../sql/analytics/kpi_verification.sql) | `executive_overview.py` (Tab 5) |
