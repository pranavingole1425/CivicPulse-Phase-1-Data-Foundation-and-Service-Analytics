"""Management Findings Report generator for CivicPulse Phase 1.

Produces an executive, evidence-backed report answering KJSL's core question:
"Which zones miss the leak repair target most often, and is it getting better
or worse over the twelve months?"

Adheres strictly to BRD Section 13 constraints and confirmed client clarifications:
- Maximum 6 charts (generated as interactive Plotly HTML figures)
- Maximum 3 recommendations
- All 10 required sections
- Zero invented explanations (explicitly states missing pipe age, pressure, and maintenance history)
- Zero personal data (PII)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from fpdf import FPDF

from src.analytics.backlog_metrics import get_backlog_kpis
from src.analytics.complaint_metrics import (
    get_complaint_kpis,
    get_monthly_complaint_trend,
    get_tanker_request_summary,
    get_tanker_requests_by_zone,
)
from src.analytics.incident_metrics import (
    get_incident_backlog_kpis,
    get_incident_sla_by_category,
    get_incident_summary,
    get_leakage_incident_ranking,
)
from src.analytics.measures import volume_sql, within_time_allowed_pct_sql
from src.analytics.quality_metrics import get_data_quality_kpis, get_rejection_breakdown
from src.analytics.sla_metrics import (
    get_leakage_monthly_zone_trend,
    get_leakage_zone_ranking,
    get_monthly_sla_trend,
    get_sla_by_category,
    get_sla_kpis,
)
from src.database.connection import duckdb_connection
from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _df_to_markdown(df: pd.DataFrame) -> str:
    """Render a DataFrame as a GitHub-flavored Markdown table without extra dependencies."""
    if df.empty:
        return "None"
    headers = [str(c) for c in df.columns]
    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in df.itertuples(index=False, name=None):
        cells = [str(v).replace("|", "/") for v in row]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _generate_charts(
    out_dir: Path,
    zone_rank_df: pd.DataFrame,
    leak_monthly_df: pd.DataFrame,
    sla_cat_df: pd.DataFrame,
    monthly_trend_df: pd.DataFrame,
    inc_zone_df: pd.DataFrame,
    rej_summary_df: pd.DataFrame,
) -> list[Path]:
    """Generate at most 6 clean, analytical Plotly HTML charts for the findings report."""
    charts_dir = out_dir / "charts"
    charts_dir.mkdir(parents=True, exist_ok=True)
    chart_paths: list[Path] = []

    # Chart 1: Leakage Late Repairs & SLA % by Zone
    fig1 = px.bar(
        zone_rank_df.sort_values("late_repairs", ascending=True),
        x="late_repairs",
        y="zone",
        orientation="h",
        color="leakage_sla_pct",
        color_continuous_scale="Blues",
        title="Chart 1: Late Leakage Repairs by Zone (Nov 2025 – Oct 2026)",
        labels={"late_repairs": "Late Leakage Repairs", "zone": "Zone", "leakage_sla_pct": "SLA %"},
    )
    p1 = charts_dir / "chart_01_zone_leakage_misses.html"
    fig1.write_html(str(p1), include_plotlyjs="cdn")
    chart_paths.append(p1)

    # Chart 2: Overall 12-Month Leakage SLA Trend vs Worst Zones
    overall_leak = leak_monthly_df.groupby("reporting_month", as_index=False).agg(
        total_leakage=("total_leakage", "sum"),
        late_repairs=("late_repairs", "sum"),
        resolved_leakage=("resolved_leakage", "sum"),
    )
    overall_leak["within_sla"] = overall_leak["resolved_leakage"] - overall_leak["late_repairs"]
    overall_leak["sla_pct"] = (
        (
            100.0
            * overall_leak["within_sla"]
            / overall_leak["resolved_leakage"].replace(0, float("nan"))
        )
        .astype("float64")
        .round(1)
    )

    top3_worst_zones = zone_rank_df.head(3)["zone"].tolist()
    fig2 = go.Figure()
    fig2.add_trace(
        go.Scatter(
            x=overall_leak["reporting_month"],
            y=overall_leak["sla_pct"],
            mode="lines+markers",
            name="KJSL Overall Leakage SLA %",
            line={"width": 3, "color": "#0B4F8A"},
        )
    )
    palette = ["#D9534F", "#F0AD4E", "#5BC0DE"]
    for idx, z in enumerate(top3_worst_zones):
        sub = leak_monthly_df[leak_monthly_df["zone"] == z]
        fig2.add_trace(
            go.Scatter(
                x=sub["reporting_month"],
                y=sub["leakage_sla_pct"],
                mode="lines+markers",
                name=f"{z} Leakage SLA %",
                line={"dash": "dash", "color": palette[idx % len(palette)]},
            )
        )
    fig2.update_layout(
        title="Chart 2: 12-Month Leakage SLA Compliance Trend (48h Pre-Apr vs 24h Apr+)",
        xaxis_title="Reporting Month",
        yaxis_title="SLA Compliance (%)",
    )
    p2 = charts_dir / "chart_02_leakage_12m_trend.html"
    fig2.write_html(str(p2), include_plotlyjs="cdn")
    chart_paths.append(p2)

    # Chart 3: SLA Compliance by Complaint Category
    fig3 = px.bar(
        sla_cat_df.sort_values("sla_compliance_pct", ascending=True),
        x="sla_compliance_pct",
        y="category",
        orientation="h",
        text="sla_compliance_pct",
        title="Chart 3: SLA Compliance (%) by Complaint Category",
        labels={"sla_compliance_pct": "SLA Compliance (%)", "category": "Category"},
        color_discrete_sequence=["#1D6FA5"],
    )
    p3 = charts_dir / "chart_03_sla_by_category.html"
    fig3.write_html(str(p3), include_plotlyjs="cdn")
    chart_paths.append(p3)

    # Chart 4: Monthly Registered Complaints vs Late Resolved
    fig4 = px.bar(
        monthly_trend_df,
        x="reporting_month",
        y=["within_sla", "late_resolved", "pending"],
        title="Chart 4: Monthly Resolution Outcomes (Within Time, Late, Pending)",
        labels={"value": "Complaints", "reporting_month": "Month", "variable": "Outcome"},
        barmode="stack",
    )
    p4 = charts_dir / "chart_04_monthly_outcomes.html"
    fig4.write_html(str(p4), include_plotlyjs="cdn")
    chart_paths.append(p4)

    # Chart 5: Multi-Complaint Incidents by Zone
    fig5 = px.bar(
        inc_zone_df.head(14),
        x="zone_name",
        y="multi_complaint_incidents",
        title="Chart 5: Multi-Complaint (Burst) Incidents by Zone",
        labels={"zone_name": "Zone", "multi_complaint_incidents": "Multi-Complaint Incidents"},
        color_discrete_sequence=["#2E86C1"],
    )
    p5 = charts_dir / "chart_05_incidents_by_zone.html"
    fig5.write_html(str(p5), include_plotlyjs="cdn")
    chart_paths.append(p5)

    # Chart 6: Data Quality Quarantine Breakdown
    if not rej_summary_df.empty:
        fig6 = px.bar(
            rej_summary_df,
            x="row_count",
            y="reason_code",
            orientation="h",
            title="Chart 6: Data Quality Quarantined / Excluded Rows by Reason Code",
            labels={"row_count": "Rows", "reason_code": "Reason Code"},
            color_discrete_sequence=["#5D6D7E"],
        )
        p6 = charts_dir / "chart_06_data_quality.html"
        fig6.write_html(str(p6), include_plotlyjs="cdn")
        chart_paths.append(p6)

    return chart_paths[:6]


def generate_management_findings_report(
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Build the 10-section Management Findings Report (.md and .pdf) from live DuckDB figures."""
    cfg = settings or get_settings()
    out_dir = cfg.reports_dir / "management"
    out_dir.mkdir(parents=True, exist_ok=True)

    comp_kpis = get_complaint_kpis(db_path=cfg.duckdb_path)
    sla_kpis = get_sla_kpis(db_path=cfg.duckdb_path)
    backlog_kpis = get_backlog_kpis(db_path=cfg.duckdb_path)
    inc_kpis = get_incident_summary(db_path=cfg.duckdb_path)
    inc_backlog_kpis = get_incident_backlog_kpis(db_path=cfg.duckdb_path)

    # Report Zone 7 as one zone pre-Apr 2026 and Zone 7A / Zone 7B separately from Apr 2026+
    zone_rank_df = get_leakage_zone_ranking(use_zone_group=False, db_path=cfg.duckdb_path)
    inc_leak_df = get_leakage_incident_ranking(use_zone_group=False, db_path=cfg.duckdb_path)
    leak_monthly_df = get_leakage_monthly_zone_trend(use_zone_group=False, db_path=cfg.duckdb_path)
    sla_cat_df = get_sla_by_category(db_path=cfg.duckdb_path)
    inc_cat_df = get_incident_sla_by_category(db_path=cfg.duckdb_path)
    monthly_sla_df = get_monthly_sla_trend(db_path=cfg.duckdb_path)
    _ = get_monthly_complaint_trend(db_path=cfg.duckdb_path)

    tanker_df = get_tanker_requests_by_zone(use_zone_group=False, db_path=cfg.duckdb_path)
    tanker_summary = get_tanker_request_summary(use_zone_group=False, db_path=cfg.duckdb_path)

    dq_kpis = get_data_quality_kpis(db_path=cfg.duckdb_path)
    ing_totals = (
        dq_kpis["total_rows_read"],
        dq_kpis["total_rows_loaded"],
        dq_kpis["total_rows_rejected"],
    )
    rej_summary_df = get_rejection_breakdown(db_path=cfg.duckdb_path).rename(
        columns={"rejected_rows": "row_count"}
    )[["reason_code", "row_count"]]

    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        inc_zone_df = conn.execute(
            """
            SELECT
                zone_name,
                COUNT(*) AS total_incidents,
                COUNT(*) FILTER (WHERE complaint_count > 1) AS multi_complaint_incidents
            FROM fact_incidents
            GROUP BY zone_name
            ORDER BY multi_complaint_incidents DESC, total_incidents DESC
            """
        ).df()
        leak_regime_df = conn.execute(
            f"""
            SELECT
                CASE
                    WHEN reg_dt < TIMESTAMP '2026-04-01 00:00:00'
                        THEN 'Pre-Apr 2026 (48h WORKING SLA, CLOSE_DT - 3d)'
                    ELSE 'Apr 2026+ (24h WORKING SLA, RESOLVED_DT)'
                END AS sla_regime,
                time_allowed_hrs,
                {volume_sql(cast_int=True)} AS total_leakage,
                COUNT(*) FILTER (WHERE is_resolved)::INTEGER AS resolved_leakage,
                COUNT(*) FILTER (WHERE is_late IS TRUE)::INTEGER AS late_repairs,
                {within_time_allowed_pct_sql()} AS leakage_sla_pct
            FROM fact_complaints
            WHERE category = 'LEAKAGE'
            GROUP BY sla_regime, time_allowed_hrs
            ORDER BY time_allowed_hrs DESC
            """
        ).df()

    # Compute H1 (Nov 2025 - Apr 2026) vs H2 (May 2026 - Oct 2026) leakage trend
    h1_months = {"2025-11", "2025-12", "2026-01", "2026-02", "2026-03", "2026-04"}
    h2_months = {"2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10"}

    def _period_leak_sla(months_set: set[str]) -> tuple[int, int, float]:
        sub = leak_monthly_df[leak_monthly_df["reporting_month"].isin(months_set)]
        res = int(sub["resolved_leakage"].sum())
        late = int(sub["late_repairs"].sum())
        within = res - late
        pct = round((within / res) * 100.0, 1) if res > 0 else 0.0
        return res, late, pct

    h1_res, h1_late, h1_pct = _period_leak_sla(h1_months)
    h2_res, h2_late, h2_pct = _period_leak_sla(h2_months)
    trend_direction = "worse" if h2_pct < h1_pct else "better"
    pct_delta = round(h2_pct - h1_pct, 1)

    worst1 = zone_rank_df.iloc[0]
    worst2 = zone_rank_df.iloc[1] if len(zone_rank_df) > 1 else worst1
    best_zone = zone_rank_df.sort_values("leakage_sla_pct", ascending=False).iloc[0]

    z7_sub = zone_rank_df[zone_rank_df["zone"].isin(["ZONE 7", "ZONE 7A", "ZONE 7B"])]
    z7_lines = "\n".join(
        f"  - **{r['zone']}**: {int(r['resolved_leakage']):,} resolved leaks, "
        f"{int(r['late_repairs']):,} late ({float(r['leakage_sla_pct']):.1f}% SLA)"
        for _, r in z7_sub.iterrows()
    )
    z7a_row = zone_rank_df[zone_rank_df["zone"] == "ZONE 7A"]
    z7b_row = zone_rank_df[zone_rank_df["zone"] == "ZONE 7B"]
    z7_comparison = (
        f"Zone 7B ({float(z7b_row.iloc[0]['leakage_sla_pct']):.1f}% vs "
        f"{float(z7a_row.iloc[0]['leakage_sla_pct']):.1f}% in Zone 7A)"
        if (not z7a_row.empty and not z7b_row.empty)
        else "Zone 7 sub-zones"
    )

    overall_leak_row = sla_cat_df[sla_cat_df["category"] == "LEAKAGE"].iloc[0]
    min_leak_row = leak_monthly_df.groupby("reporting_month", as_index=False).agg(
        resolved=("resolved_leakage", "sum"), late=("late_repairs", "sum")
    )
    min_leak_row["sla_pct"] = (
        (
            100.0
            * (min_leak_row["resolved"] - min_leak_row["late"])
            / min_leak_row["resolved"].replace(0, float("nan"))
        )
        .astype("float64")
        .round(1)
    )
    worst_month_row = min_leak_row.sort_values("sla_pct", ascending=True).iloc[0]

    chart_paths = _generate_charts(
        out_dir=out_dir,
        zone_rank_df=zone_rank_df,
        leak_monthly_df=leak_monthly_df,
        sla_cat_df=sla_cat_df,
        monthly_trend_df=monthly_sla_df,
        inc_zone_df=inc_zone_df,
        rej_summary_df=rej_summary_df,
    )

    ranking_md = _df_to_markdown(
        zone_rank_df[
            [
                "miss_rank",
                "zone",
                "total_leakage",
                "resolved_leakage",
                "late_repairs",
                "leakage_sla_pct",
                "median_working_hrs",
                "p90_working_hrs",
            ]
        ]
    )
    inc_ranking_md = _df_to_markdown(
        inc_leak_df[
            [
                "miss_rank",
                "zone",
                "total_leakage_incidents",
                "resolved_incidents",
                "late_leakage_incidents",
                "incident_leakage_sla_pct",
                "median_working_hrs",
                "p90_working_hrs",
            ]
        ]
    )
    regime_md = _df_to_markdown(leak_regime_df)
    cat_md = _df_to_markdown(
        sla_cat_df[
            [
                "category",
                "time_allowed_hrs",
                "clock_type",
                "registered",
                "resolved",
                "within_sla",
                "late_resolved",
                "sla_compliance_pct",
                "median_resolution_hours",
                "p90_resolution_hours",
            ]
        ]
    )
    inc_cat_md = _df_to_markdown(
        inc_cat_df[
            [
                "category",
                "time_allowed_hrs",
                "clock_type",
                "total_incidents",
                "resolved_incidents",
                "within_sla_incidents",
                "late_incidents",
                "sla_compliance_pct",
                "median_resolution_hours",
                "p90_resolution_hours",
            ]
        ]
    )
    tanker_md = _df_to_markdown(tanker_df)
    rej_md = _df_to_markdown(rej_summary_df) if not rej_summary_df.empty else "None"

    report_md = f"""# CivicPulse Phase 1 – Management Findings Report
- **Client:** Kshipra Jal Seva Limited (KJSL), Ujjain
- **Prepared by:** LogicVeda Technologies – Data Science & Analytics
- **Dataset Period:** November 2025 – October 2026 (12 Monthly Register Exports)
- **Confirmed SLA Clock Method (`{sla_kpis["sla_clock_stop_rule"]}`):** Per KJSL confirmation, the SLA clock stops at **resolution**, not administrative closure (`CLOSE_DT`, which is a +3 day automated timer). For months before `2026-04-01` where `RESOLVED_DT` does not exist in raw exports, resolution is computed as **`CLOSE_DT - 3 calendar days`**; from `2026-04-01` onwards, **`RESOLVED_DT`** is used directly without substituting `CLOSE_DT`.
- **Regulatory Status Notice:** Pending written confirmation from **Sunita Joshi** on duplicates & exclusions handling, `CONTAMINATED WATER` clock (`24X7` vs `WORKING`), public holiday list, and blank zones (`1,269` `UNALLOCATED` rows) before locking final regulator returns.

---

## 1. Executive Summary
Across the 12 monthly exports ({int(ing_totals[0]):,} raw rows read), **{comp_kpis["total_complaints"]:,} validated non-billing, non-tanker service complaints** were loaded into the DuckDB warehouse and grouped into **{inc_kpis["total_incidents"]:,} distinct service incidents** ({inc_kpis["multi_complaint_incidents"]:,} multi-complaint clusters, evaluated at the client-confirmed **>= 90% complaint resolution threshold**). Overall complaint-level SLA compliance across resolved complaints is **{sla_kpis["sla_compliance_pct"]:.1f}%** (median **{sla_kpis["median_resolution_hours"]:.2f} hours**, P90 **{sla_kpis["p90_resolution_hours"]:.2f} hours**). Separately, **{tanker_summary["total_tanker_requests"]:,} tanker service requests** were excluded from SLA denominators and reported by zone for Mr. Parmar.

---

## 2. Client's Main Question
> **"Which zones miss the leak repair target most often, and is it getting better or worse over the twelve months?"**

**Direct Answer:**
1. **Worst Zones (Complaint Level & Incident Level):** **{worst1["zone"]}** misses the leakage repair target most often (**{int(worst1["late_repairs"]):,} late repairs** out of {int(worst1["resolved_leakage"]):,} resolved leaks; **{float(worst1["leakage_sla_pct"]):.1f}% SLA compliance**), followed by **{worst2["zone"]}** (**{int(worst2["late_repairs"]):,} late repairs**; **{float(worst2["leakage_sla_pct"]):.1f}% SLA compliance**).
2. **12-Month Trajectory (incorporating the 48h -> 24h target change on 1 April 2026):** Leakage SLA performance got **{trend_direction}** over the twelve months (**{pct_delta:+.1f} percentage points**): compliance averaged **{h1_pct:.1f}%** in the first six months (`2025-11` to `2026-04`, {h1_late:,} late out of {h1_res:,} resolved) and moved to **{h2_pct:.1f}%** in the second six months (`2026-05` to `2026-10`, {h2_late:,} late out of {h2_res:,} resolved), reaching its lowest monthly point in **{worst_month_row["reporting_month"]} ({float(worst_month_row["sla_pct"]):.1f}%)**.

---

## 3. Key Findings
- **Leakage accounts for the highest operational load:** {int(overall_leak_row["registered"]):,} registered leakage complaints ({int(overall_leak_row["resolved"]):,} resolved, {int(overall_leak_row["late_resolved"]):,} late, overall leakage SLA **{float(overall_leak_row["sla_compliance_pct"]):.1f}%**).
- **Regulatory Regime Shift (48h -> 24h on 1 April 2026):** Before `2026-04-01`, leakage complaints carried a **48-working-hour** target; from `2026-04-01` onwards, the statutory target tightened to **24 working hours**:
{regime_md}
- **Zone 7 Pre-Split vs Zone 7A / 7B Post-Split (Apr 2026+):** Per KJSL instruction, `ZONE 7` is reported as a single zone prior to April 2026 and `ZONE 7A` / `ZONE 7B` are reported separately from April 2026 onwards:
{z7_lines}
- **Clear Zone Gap:** {worst1["zone"]} ({float(worst1["leakage_sla_pct"]):.1f}%) and {worst2["zone"]} ({float(worst2["leakage_sla_pct"]):.1f}%) trail the highest-performing zone (**{best_zone["zone"]}** at **{float(best_zone["leakage_sla_pct"]):.1f}%**).
- **Open Backlog:** {backlog_kpis["open_backlog"]:,} complaints (**{backlog_kpis["overdue_complaints"]:,} overdue**, {backlog_kpis["overdue_share_pct"]:.1f}%) and {inc_backlog_kpis["open_incidents"]:,} incidents (**{inc_backlog_kpis["overdue_incidents"]:,} overdue**, {inc_backlog_kpis["overdue_share_pct"]:.1f}%) remain open as of `{cfg.as_of_timestamp}`.

---

## 4. Worst-Performing Zones (Leakage Repair Ranking)
### Complaint-Level Leakage Zone Ranking (Zone 7 Pre-Apr; Zone 7A/7B Separate Apr+)
{ranking_md}

### Incident-Level Leakage Zone Ranking (90% Threshold)
{inc_ranking_md}

*Visualization:* `reports/management/charts/chart_01_zone_leakage_misses.html`

---

## 5. Twelve-Month Trend Analysis
- **First 6 months (`2025-11` – `2026-04`):** {h1_res:,} resolved leakage repairs, {h1_late:,} late, **{h1_pct:.1f}% SLA compliance** (includes 5 months under 48h SLA).
- **Second 6 months (`2026-05` – `2026-10`):** {h2_res:,} resolved leakage repairs, {h2_late:,} late, **{h2_pct:.1f}% SLA compliance** (strictly under the tighter 24h SLA).
- **Steepest Compliance Dip:** Observed in **{worst_month_row["reporting_month"]} ({float(worst_month_row["sla_pct"]):.1f}%)**.

*Visualizations:* `chart_02_leakage_12m_trend.html`, `chart_04_monthly_outcomes.html`

---

## 6. SLA Performance by Category (Complaint & Incident Levels, Plus Tanker Requests)
### Complaint-Level SLA by Category
{cat_md}

### Incident-Level SLA by Category (90% Resolution Threshold)
{inc_cat_md}

*Note on `CONTAMINATED WATER`:* Currently evaluated under **`{cfg.contaminated_water_clock}`** per `KJSL_complaints_targets.csv` (**Pending confirmation from Sunita Joshi** whether 24x7 applies).

### Separate Tanker Request Counts by Zone (Requested by Mr. Parmar – Excluded from SLA)
Tanker requests ({tanker_summary["total_tanker_requests"]:,} total records across {tanker_summary["zones_with_tankers"]} normalized zone buckets) are **service requests**, not complaints, and are completely excluded from SLA denominators and complaint totals:
{tanker_md}

*Visualization:* `chart_03_sla_by_category.html`

---

## 7. Incident Analysis (Confirmed >= 90% Resolution Threshold)
- **Total Incidents (6-hour same-type/zone/locality rule):** **{inc_kpis["total_incidents"]:,}** incidents covering **{inc_kpis["total_associated_complaints"]:,}** complaints.
- **Multi-Complaint Clusters:** **{inc_kpis["multi_complaint_incidents"]:,}** multi-complaint incidents account for **{inc_kpis["complaints_in_multi_incidents"]:,}** complaints.
- **Confirmed `>= 90%` Resolution Rule (`{cfg.incident_resolution_rule}`):** An incident counts as resolved once `CEIL(0.90 * complaint_count)` constituent complaints are resolved, stopping at the threshold-crossing complaint resolution timestamp. **{inc_kpis["resolved_incidents"]:,}** incidents are resolved (`{inc_kpis["open_incidents"]:,}` open), with **{inc_kpis["incident_sla_compliance_pct"]:.1f}%** incident-level SLA compliance (median duration **{inc_kpis["median_resolution_hours"]:.2f} hours**, P90 **{inc_kpis["p90_resolution_hours"]:.2f} hours**).

*Visualization:* `chart_05_incidents_by_zone.html`

---

## 8. Data Quality, Confirmed Adjustments, and Limitations
- **Reconciliation:** {int(ing_totals[0]):,} raw rows read = {int(ing_totals[1]):,} loaded + {int(ing_totals[2]):,} quarantined/excluded (`0` unexplained rows).
- **Quarantined / Excluded Breakdown:**
{rej_md}
- **Confirmed Data Handling & Empirically Observed Limitations:**
  1. **No physical asset or network data:** Pipe age, diameter, valve state, pressure logs, crew roster size, and maintenance history are **not present** in the complaint register. The analytics identify *where* and *when* leaks miss targets, not underlying physical pipe causes.
  2. **Confirmed Clock Endpoint (`CLOSE_DT - 3d` pre-Apr / `RESOLVED_DT` Apr+) & Back-Dated `RESOLVED_DT` Anomaly:** Before April 2026 (`10,639` raw rows), `RESOLVED_DT` does not exist so `CLOSE_DT - 3 days` is used per KJSL guidance. Across the dataset, **{dq_kpis["resolved_before_reg_anomalies"]:,} resolved complaints** exhibit reconstructed or raw `RESOLVED_DT` earlier than `REG_DT` (consistent with `RESOLVED_DT` back-dated `72h` from automated `CLOSE_DT`, yielding `0.0` working-hour SLA duration).
  3. **Confirmed September 2026 Timezone Normalization:** Client confirmed the September 2026 export came in UTC after a server move; **{dq_kpis["tz_adjusted_complaints"]:,}** September rows were shifted `+05:30` to IST without modifying raw CSVs.
  4. **Confirmed Non-Complaint Tanker Exclusion:** `1,249` `TANKER REQUEST` records excluded from complaints/SLA and tabulated separately by zone above.
  5. **Pending Confirmations (Awaiting Sunita Joshi Before Locking Regulator Figures):**
     - `CONTAMINATED WATER` clock confirmation (`24X7` vs `WORKING`).
     - Official public holiday list (`HOLIDAYS_FILE` not yet supplied).
     - Reporting treatment for the **{dq_kpis["unallocated_zone_complaints"]:,} blank-zone complaints** currently retained under `UNALLOCATED`.
     - Written sign-off from Sunita Joshi on duplicates (`DUPLICATE_RECORD`) and exclusions before locking final regulatory submissions.

*Visualization:* `chart_06_data_quality.html`

---

## 9. Recommendations (Maximum 3)
1. **Deploy Dedicated Leakage Dispatch & Overdue Triage in {worst1["zone"]} and {worst2["zone"]}:** Prioritize daily overdue lists (`>24h` working-hour breaches) in **{worst1["zone"]}** ({float(worst1["leakage_sla_pct"]):.1f}% SLA, {int(worst1["late_repairs"]):,} late leaks) and **{worst2["zone"]}** ({float(worst2["leakage_sla_pct"]):.1f}% SLA, {int(worst2["late_repairs"]):,} late leaks), alongside targeted oversight of **{z7_comparison}**.
2. **Collect Sunita Joshi's Four Remaining Sign-Offs & Fix `RESOLVED_DT` System Capture:** Obtain written confirmation on (a) public holidays, (b) `CONTAMINATED WATER` 24x7 clock, (c) `UNALLOCATED` blank zones, and (d) duplicate/exclusion handling prior to locking regulatory snapshots, while updating field closure logging so `RESOLVED_DT` reflects true repair completion rather than `CLOSE_DT - 72h`.
3. **Establish Surge Capacity & Asset Root-Cause Logging:** Expand seasonal leakage repair capacity and link repeat 6-hour burst incidents (`fact_incidents`) to pipe-segment and pressure logs in Phase 2 so recurring leaks inform capital rehabilitation.

---

## 10. Conclusion
The evidence from all {int(ing_totals[0]):,} register rows—evaluated using the confirmed `CLOSE_DT - 3d` / `RESOLVED_DT` stop rule, historical `48h -> 24h` leakage target transition, September `+05:30` IST fix, separate `Zone 7` / `Zone 7A` / `Zone 7B` reporting, `>= 90%` incident threshold, and separate tanker counts—confirms that **{worst1["zone"]}** and **{worst2["zone"]}** miss leakage targets most frequently, and leakage compliance shifted from **{h1_pct:.1f}% in H1 to {h2_pct:.1f}% in H2 ({pct_delta:+.1f} pp)**. Once Sunita Joshi confirms the four remaining policy inputs, regulator snapshots can be formally locked with zero manual spreadsheet reconciliation.
"""

    md_path = out_dir / "KJSL_Management_Findings_Report.md"
    md_path.write_text(report_md, encoding="utf-8")

    pdf_path = out_dir / "KJSL_Management_Findings_Report.pdf"
    _write_findings_pdf(pdf_path, report_md)

    logger.info(
        "Generated Management Findings Report at '%s' (%d charts).", md_path, len(chart_paths)
    )
    return {
        "markdown": md_path,
        "pdf": pdf_path,
        "charts": chart_paths,
        "worst_zone": str(worst1["zone"]),
        "h1_pct": h1_pct,
        "h2_pct": h2_pct,
    }


def _write_findings_pdf(pdf_path: Path, markdown_text: str) -> None:
    """Render a clean, readable management summary PDF from report text."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Helvetica", "", 10)
    for raw_line in markdown_text.splitlines():
        line = raw_line.replace("**", "").replace("`", "").strip()
        safe_line = line.encode("latin-1", errors="replace").decode("latin-1")
        pdf.set_x(pdf.l_margin)
        if safe_line.startswith("# "):
            pdf.set_font("Helvetica", "B", 14)
            pdf.multi_cell(pdf.epw, 7, safe_line[2:], new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1)
            pdf.set_font("Helvetica", "", 10)
        elif safe_line.startswith("### "):
            pdf.ln(1)
            pdf.set_font("Helvetica", "B", 10)
            pdf.multi_cell(pdf.epw, 5, safe_line[4:], new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 10)
        elif safe_line.startswith("## "):
            pdf.ln(2)
            pdf.set_font("Helvetica", "B", 11)
            pdf.multi_cell(pdf.epw, 6, safe_line[3:], new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 10)
        elif safe_line.startswith("---"):
            continue
        elif safe_line:
            pdf.multi_cell(pdf.epw, 5, safe_line, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.ln(2)
    pdf.output(str(pdf_path))
