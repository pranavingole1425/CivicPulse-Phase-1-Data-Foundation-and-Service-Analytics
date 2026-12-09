"""Weekly Complaint Status Report matching `KJSL_report_formats.pdf` (Page 1).

Columns:
    Zone | Brought fwd | Registered | Resolved | Pending | Beyond time | Remarks
Burst mains (multi-complaint incidents) are automatically noted in Remarks.
All figures are computed directly from the central DuckDB warehouse.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from pathlib import Path

import pandas as pd
from fpdf import FPDF, XPos, YPos

from src.database.connection import duckdb_connection
from src.utils.config import Settings, get_settings


def generate_weekly_report(
    week_ending: date | str,
    db_path: Path | None = None,
) -> pd.DataFrame:
    """Generate the Weekly Complaint Status table for the 7 days ending `week_ending`."""
    end_date = (
        datetime.strptime(week_ending, "%Y-%m-%d").date()
        if isinstance(week_ending, str)
        else week_ending
    )
    start_date = end_date - timedelta(days=6)
    target = db_path or get_settings().duckdb_path

    with duckdb_connection(db_path=target, read_only=True) as conn:
        df = conn.execute(
            """
            WITH all_zones AS (
                SELECT DISTINCT zone_name
                FROM fact_complaints
            ),
            weekly_agg AS (
                SELECT
                    zone_name,
                    COUNT(*) FILTER (
                        WHERE reg_date < CAST(? AS DATE)
                          AND (sla_stop_date IS NULL OR sla_stop_date >= CAST(? AS DATE))
                    )::INTEGER AS brought_fwd,
                    COUNT(*) FILTER (
                        WHERE reg_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
                    )::INTEGER AS registered,
                    COUNT(*) FILTER (
                        WHERE sla_stop_date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
                    )::INTEGER AS resolved,
                    COUNT(*) FILTER (
                        WHERE reg_date <= CAST(? AS DATE)
                          AND (sla_stop_date IS NULL OR sla_stop_date > CAST(? AS DATE))
                    )::INTEGER AS pending,
                    COUNT(*) FILTER (
                        WHERE reg_date <= CAST(? AS DATE)
                          AND (sla_stop_date IS NULL OR sla_stop_date > CAST(? AS DATE))
                          AND sla_due_dt IS NOT NULL
                          AND sla_due_dt <= (
                              CAST(? AS TIMESTAMP) + INTERVAL '23 hours 59 minutes 59 seconds'
                          )
                    )::INTEGER AS beyond_time
                FROM fact_complaints
                GROUP BY zone_name
            ),
            burst_remarks AS (
                SELECT
                    zone_name,
                    COUNT(*) FILTER (WHERE complaint_count >= 2) AS burst_incidents,
                    COALESCE(SUM(complaint_count) FILTER (WHERE complaint_count >= 2), 0)
                        AS burst_complaints,
                    MAX(complaint_count) FILTER (WHERE complaint_count >= 2) AS max_cluster
                FROM fact_incidents
                WHERE CAST(first_reg_dt AS DATE) BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
                GROUP BY zone_name
            )
            SELECT
                z.zone_name AS "Zone",
                COALESCE(w.brought_fwd, 0)::INTEGER AS "Brought fwd",
                COALESCE(w.registered, 0)::INTEGER AS "Registered",
                COALESCE(w.resolved, 0)::INTEGER AS "Resolved",
                COALESCE(w.pending, 0)::INTEGER AS "Pending",
                COALESCE(w.beyond_time, 0)::INTEGER AS "Beyond time",
                CASE
                    WHEN COALESCE(b.burst_incidents, 0) > 0 THEN
                        'Burst main / multi-complaint clusters: '
                        || CAST(b.burst_incidents AS VARCHAR)
                        || ' incident(s) ('
                        || CAST(b.burst_complaints AS VARCHAR)
                        || ' complaints; max='
                        || CAST(b.max_cluster AS VARCHAR)
                        || ')'
                    ELSE ''
                END AS "Remarks"
            FROM all_zones AS z
            LEFT JOIN weekly_agg AS w ON w.zone_name = z.zone_name
            LEFT JOIN burst_remarks AS b ON b.zone_name = z.zone_name
            ORDER BY
                CASE WHEN z.zone_name = 'UNALLOCATED' THEN 999 ELSE 0 END,
                z.zone_name
            """,
            [
                start_date,
                start_date,
                start_date,
                end_date,
                start_date,
                end_date,
                end_date,
                end_date,
                end_date,
                end_date,
                end_date,
                start_date,
                end_date,
            ],
        ).df()
    return df


def export_weekly_report_pdf(df: pd.DataFrame, week_ending: str, output_path: Path) -> Path:
    """Export Weekly Complaint Status table to PDF matching `KJSL_report_formats.pdf` Page 1."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF(orientation="L", unit="mm", format="A4")
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 13)
    pdf.cell(0, 8, "KSHIPRA JAL SEVA LIMITED", new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.set_font("Helvetica", "", 8)
    pdf.cell(
        0,
        5,
        "Registered Office: Jal Bhavan, Dewas Road, Ujjain 456010",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
        align="C",
    )
    pdf.ln(2)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(0, 7, "WEEKLY COMPLAINT STATUS", new_x=XPos.LMARGIN, new_y=YPos.NEXT, align="C")
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(
        0,
        6,
        f"Week ending: {week_ending}    |    Prepared on: {datetime.now().strftime('%Y-%m-%d')}",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(2)

    col_widths = [32, 26, 26, 24, 24, 26, 118]
    headers = ["Zone", "Brought fwd", "Registered", "Resolved", "Pending", "Beyond time", "Remarks"]
    pdf.set_font("Helvetica", "B", 8)
    for w, h in zip(col_widths, headers, strict=True):
        pdf.cell(w, 7, h, border=1, align="C")
    pdf.ln()

    pdf.set_font("Helvetica", "", 8)
    for row in df.itertuples(index=False):
        vals = [
            str(row[0]),
            str(int(row[1])),
            str(int(row[2])),
            str(int(row[3])),
            str(int(row[4])),
            str(int(row[5])),
            str(row[6])[:68],
        ]
        for idx, (w, val) in enumerate(zip(col_widths, vals, strict=True)):
            align = "L" if idx in (0, 6) else "R"
            pdf.cell(w, 6, val, border=1, align=align)
        pdf.ln()

    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 8)
    pdf.cell(
        0,
        5,
        "Figures by complaint. Burst mains to be noted in remarks.",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.output(str(output_path))
    return output_path


def export_weekly_report_bundle(
    week_ending: date | str,
    settings: Settings | None = None,
) -> dict[str, Path]:
    """Export Weekly Complaint Status report as CSV, Excel, and PDF."""
    cfg = settings or get_settings()
    out_dir = cfg.reports_dir / "management"
    out_dir.mkdir(parents=True, exist_ok=True)

    week_str = (
        week_ending.strftime("%Y-%m-%d") if isinstance(week_ending, date) else str(week_ending)
    )
    df = generate_weekly_report(week_str, db_path=cfg.duckdb_path)

    csv_path = out_dir / f"weekly_complaint_status_{week_str}.csv"
    xlsx_path = out_dir / f"weekly_complaint_status_{week_str}.xlsx"
    pdf_path = out_dir / f"weekly_complaint_status_{week_str}.pdf"

    df.to_csv(csv_path, index=False)
    df.to_excel(xlsx_path, index=False, engine="openpyxl")
    export_weekly_report_pdf(df, week_str, pdf_path)

    return {"csv": csv_path, "xlsx": xlsx_path, "pdf": pdf_path}
