# CivicPulse – Exploratory Data Analysis (EDA) Report

- **Client:** Kshipra Jal Seva Limited (KJSL), Ujjain
- **Source Archive:** `KJSL_complaints_Nov25_Oct26.zip` (12 monthly CSVs + `KJSL_complaints_targets.csv`)
- **Total Raw Rows Profiled:** **31,845**
- **PII Handling:** `CONSUMER` and `MOBILE` were dropped immediately during profiling and are absent from all outputs.

---

## 1. Monthly File Inventory

| reporting_month | file_name | rows_read | non_empty_resolved_dt | blank_zone_rows |
| --- | --- | --- | --- | --- |
| 2025-11 | KJSL_complaints_2025_11.csv | 2,101 | 0 | 80 |
| 2025-12 | KJSL_complaints_2025_12.csv | 2,034 | 0 | 91 |
| 2026-01 | KJSL_complaints_2026_01.csv | 2,253 | 0 | 89 |
| 2026-02 | KJSL_complaints_2026_02.csv | 2,201 | 0 | 88 |
| 2026-03 | KJSL_complaints_2026_03.csv | 2,050 | 0 | 75 |
| 2026-04 | KJSL_complaints_2026_04.csv | 2,506 | 2,244 | 105 |
| 2026-05 | KJSL_complaints_2026_05.csv | 2,895 | 2,628 | 99 |
| 2026-06 | KJSL_complaints_2026_06.csv | 2,903 | 2,583 | 116 |
| 2026-07 | KJSL_complaints_2026_07.csv | 3,407 | 3,089 | 140 |
| 2026-08 | KJSL_complaints_2026_08.csv | 3,699 | 3,369 | 131 |
| 2026-09 | KJSL_complaints_2026_09.csv | 3,484 | 3,126 | 159 |
| 2026-10 | KJSL_complaints_2026_10.csv | 2,312 | 2,078 | 96 |

---

## 2. Official SLA Targets (`KJSL_complaints_targets.csv`)

| COMP_TYPE | TIME_ALLOWED_HRS | CLOCK |
| --- | --- | --- |
| LEAKAGE | 24 | WORKING |
| NO WATER | 12 | 24X7 |
| LOW PRESSURE | 48 | WORKING |
| SEWER OVERFLOW | 8 | 24X7 |
| CONTAMINATED WATER | 24 | 24X7 |
| METER FAULT | 72 | WORKING |

---

## 3. Date Format & Structural Anomalies

### `REG_DT` Timestamp Formats Observed
| reg_dt_format | row_count |
| --- | --- |
| %d-%m-%Y %H:%M | 22,421 |
| %d/%m/%y %I:%M %p | 6,258 |
| %Y-%m-%dT%H:%M:%S | 3,166 |

### Key Data Quality Findings
- **`CLOSE_DT < REG_DT`:** `357` rows have closure timestamps earlier than registration.
- **`RESOLVED_DT` Availability & Offset:** `RESOLVED_DT` is populated starting **April 2026** (`19,117` non-empty rows). Across those rows, `CLOSE_DT - RESOLVED_DT` is ~72 hours (3-day auto-close), making `RESOLVED_DT < REG_DT` in `16,450` rows.
- **September 2026 UTC Shift:** August 2026 top registration hours are `{9: 1128, 10: 245, 8: 229}` (peaking at 09:00 IST morning batch), whereas September 2026 peaks at `{3: 1027, 4: 226, 6: 205}` (an exact `-05:30` UTC shift).
- **Duplicate `COMP_NO` Entries:** `1,799` rows share `899` duplicated `COMP_NO` identifiers within monthly files (multi-channel and repeated submissions).
- **Blank `ZONE` Values:** `1,269` rows (~4.0%) have blank zones and map to `UNALLOCATED`.

---

## 4. Categorical Value Distributions

### Raw `COMP_TYPE` Values (21 variants)
| raw_comp_type | row_count |
| --- | --- |
| LEAKAGE | 6,597 |
| NO WATER | 5,251 |
| LOW PRESSURE | 3,172 |
| BILLING | 2,876 |
| SEWER OVERFLOW | 2,682 |
| CONTAMINATED WATER | 1,585 |
| TANKER REQUEST | 1,249 |
| No supply | 785 |
| No Water | 775 |
| NO WATER SUPPLY | 760 |
| Leakage - Main Line | 718 |
| LOW PR. | 711 |
| LEAKAGE. | 708 |
| Leak | 698 |
| Low Pressure | 672 |
| Leakage | 663 |
| METER FAULT | 629 |
| SEWERAGE OVERFLOW | 427 |
| Sewer Overflow | 398 |
| Chamber overflow | 387 |
| TEST | 102 |

### Raw `ZONE` Values (22 variants, including Zone 7A/7B from Apr 2026)
| raw_zone | row_count |
| --- | --- |
| ZONE 4 | 3,137 |
| ZONE 3 | 2,804 |
| ZONE 8 | 2,465 |
| ZONE 12 | 2,397 |
| ZONE 10 | 2,316 |
| ZONE 11 | 2,186 |
| ZONE 2 | 2,179 |
| ZONE 6 | 2,129 |
| ZONE 1 | 2,064 |
| ZONE 5 | 1,804 |
| ZONE 9 | 1,801 |
| ZONE 7B | 1,351 |
| ZONE 7 | 1,338 |
| ZONE 7A | 1,318 |
| (BLANK) | 1,269 |
| Zone 10 | 194 |
| Zone 1 | 191 |
| Z-10 | 183 |
| Zone 4 | 182 |
| Z-01 | 182 |
| Z-04 | 178 |
| ZONE-4 | 177 |

### Raw `STATUS` Values
| raw_status | row_count |
| --- | --- |
| CLOSED | 24,056 |
| RESOLVED | 2,378 |
| closed | 2,044 |
| OPEN | 1,759 |
| IN PROGRESS | 1,139 |
| resolved | 222 |
| open | 148 |
| in progress | 99 |

### Raw `SOURCE` Values
| raw_source | row_count |
| --- | --- |
| CM HELPLINE | 8,013 |
| APP | 8,000 |
| ZONE OFFICE | 7,928 |
| PHONE | 7,904 |

### Raw `LOCALITY` Values (10 variants)
| raw_locality | row_count |
| --- | --- |
| Dashera Maidan | 3,243 |
| Nana kheda | 3,229 |
| freeganj | 3,212 |
| Indore Road | 3,210 |
| Mahakal Marg | 3,193 |
| Rishi Nagar | 3,186 |
| Freeganj | 3,178 |
| Dewas Road | 3,162 |
| Vasant Vihar | 3,125 |
| Nanakheda | 3,107 |
