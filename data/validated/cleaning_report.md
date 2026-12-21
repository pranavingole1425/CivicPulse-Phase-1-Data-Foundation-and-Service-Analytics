# CivicPulse – Per-CSV Cleaning Manifest & Quality Report

- **Files Cleaned Individually:** 13 (12 monthly registers + SLA targets)
- **Monthly Raw Rows Read:** 31,845
- **Cleaned Validated Complaint Rows:** 26,634 (83.6%)
- **Quarantined / Excluded Rows:** 5,211 (includes 1,249 tanker requests)
- **Field Normalizations Applied:** categories=7,440, zones=2,121, localities=5,352, statuses=2,119
- **PII Protection:** `CONSUMER` and `MOBILE` stripped from every cleaned CSV.

## Per-File Cleaning Summary
| File | Month | Raw Rows | Cleaned Rows | Rejected Rows | Tanker Rows | Cat Norm | Zone Norm | Loc Norm | Status Norm | TZ Shift |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `KJSL_complaints_targets.csv` | ALL | 6 | 6 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| `KJSL_complaints_2025_11.csv` | 2025-11 | 2,101 | 1,751 | 350 | 85 | 511 | 133 | 355 | 132 | 0 |
| `KJSL_complaints_2025_12.csv` | 2025-12 | 2,034 | 1,695 | 339 | 76 | 489 | 148 | 312 | 136 | 0 |
| `KJSL_complaints_2026_01.csv` | 2026-01 | 2,253 | 1,871 | 382 | 90 | 537 | 139 | 392 | 147 | 0 |
| `KJSL_complaints_2026_02.csv` | 2026-02 | 2,201 | 1,838 | 363 | 86 | 513 | 153 | 395 | 139 | 0 |
| `KJSL_complaints_2026_03.csv` | 2026-03 | 2,050 | 1,736 | 314 | 87 | 473 | 141 | 350 | 116 | 0 |
| `KJSL_complaints_2026_04.csv` | 2026-04 | 2,506 | 2,111 | 395 | 92 | 580 | 174 | 420 | 164 | 0 |
| `KJSL_complaints_2026_05.csv` | 2026-05 | 2,895 | 2,382 | 513 | 132 | 678 | 172 | 468 | 199 | 0 |
| `KJSL_complaints_2026_06.csv` | 2026-06 | 2,903 | 2,430 | 473 | 109 | 677 | 206 | 457 | 201 | 0 |
| `KJSL_complaints_2026_07.csv` | 2026-07 | 3,407 | 2,840 | 567 | 135 | 770 | 234 | 595 | 243 | 0 |
| `KJSL_complaints_2026_08.csv` | 2026-08 | 3,699 | 3,095 | 604 | 146 | 882 | 231 | 625 | 247 | 0 |
| `KJSL_complaints_2026_09.csv` | 2026-09 | 3,484 | 2,957 | 527 | 121 | 776 | 242 | 599 | 236 | 2,957 |
| `KJSL_complaints_2026_10.csv` | 2026-10 | 2,312 | 1,928 | 384 | 90 | 554 | 148 | 384 | 159 | 0 |
