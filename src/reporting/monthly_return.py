"""Monthly Regulatory Return & Immutable Snapshot Reporting for CivicPulse.

Matches the layout in `KJSL_report_formats.pdf` (Page 2):
- Columns: Complaint type | Registered | Within time | Late | Pending | % within time
- Whole-number percentages per BRD Rule 8 (denominator = Registered, matching the
  PDF reference ratios 871/1204 = 72% and 802/966 = 83%).
- Immutable snapshots: once filed for a reporting month, subsequent monthly loads
  never alter or restate previously filed returns (BRD R23 & Acceptance Test #6).
"""

from __future__ import annotations

import calendar
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
from fpdf import FPDF, XPos, YPos

from src.database.connection import duckdb_connection
from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _month_end_timestamp(reporting_month: str) -> datetime:
    """Return `YYYY-MM-DD 23:59:59` for the last calendar day of `reporting_month`."""
    year_s, month_s = reporting_month.split("-")
    year, month = int(year_s), int(month_s)
    last_day = calendar.monthrange(year, month)[1]
    return datetime(year, month, last_day, 23, 59, 59)


def compute_monthly_return_from_db(
    reporting_month: str,
    db_path: Path | None = None,
) -> pd.DataFrame:
    """Compute the monthly regulator return as of month-end from `fact_complaints`."""
    cutoff = _month_end_timestamp(reporting_month)
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        df = conn.execute(
            """
            WITH month_rows AS (
                SELECT
                    category,
                    is_within_sla,
                    sla_stop_dt,
                    (sla_stop_dt IS NOT NULL AND sla_stop_dt <= CAST(? AS TIMESTAMP))
                        AS resolved_by_month_end
                FROM fact_complaints
                WHERE reporting_month = ?
            )
            SELECT
                category AS "Complaint type",
                COUNT(*)::INTEGER AS "Registered",
                COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS TRUE)::INTEGER
                    AS "Within time",
                COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS FALSE)::INTEGER
                    AS "Late",
                COUNT(*) FILTER (WHERE NOT resolved_by_month_end)::INTEGER AS "Pending",
                COALESCE(
                    ROUND(
                        100.0 * COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS TRUE)
                        / NULLIF(COUNT(*), 0),
                        0
                    )::INTEGER,
                    0
                ) AS "% within time"
            FROM month_rows
            GROUP BY category
            ORDER BY "Registered" DESC, "Complaint type"
            """,
            [cutoff, reporting_month],
        ).df()
    return df


def compute_monthly_zone_breakdown(
    reporting_month: str,
    db_path: Path | None = None,
) -> pd.DataFrame:
    """Compute the internal zone-wise version of the monthly return (BRD R24)."""
    cutoff = _month_end_timestamp(reporting_month)
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            """
            WITH month_rows AS (
                SELECT
                    zone_name,
                    category,
                    is_within_sla,
                    (sla_stop_dt IS NOT NULL AND sla_stop_dt <= CAST(? AS TIMESTAMP))
                        AS resolved_by_month_end
                FROM fact_complaints
                WHERE reporting_month = ?
            )
            SELECT
                zone_name AS "Zone",
                category AS "Complaint type",
                COUNT(*)::INTEGER AS "Registered",
                COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS TRUE)::INTEGER
                    AS "Within time",
                COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS FALSE)::INTEGER
                    AS "Late",
                COUNT(*) FILTER (WHERE NOT resolved_by_month_end)::INTEGER AS "Pending",
                COALESCE(
                    ROUND(
                        100.0 * COUNT(*) FILTER (WHERE resolved_by_month_end AND is_within_sla IS TRUE)
                        / NULLIF(COUNT(*), 0),
                        0
                    )::INTEGER,
                    0
                ) AS "% within time"
            FROM month_rows
            GROUP BY zone_name, category
            ORDER BY
                CASE WHEN zone_name = 'UNALLOCATED' THEN 999 ELSE 0 END,
                zone_name,
                "Registered" DESC
            """,
            [cutoff, reporting_month],
        ).df()


def snapshot_exists(reporting_month: str, db_path: Path | None = None) -> bool:
    """Return True if an immutable regulatory snapshot already exists for `reporting_month`."""
    target = db_path or get_settings().duckdb_path
    if not target.is_file():
        return False
    with duckdb_connection(db_path=target, read_only=True) as conn:
        row = conn.execute(
            """
            SELECT COUNT(*)
            FROM monthly_regulatory_snapshots
            WHERE reporting_month = ?
            """,
            [reporting_month],
        ).fetchone()
        return bool(row and row[0] > 0)


def file_monthly_snapshot(
    reporting_month: str,
    settings: Settings | None = None,
) -> tuple[pd.DataFrame, bool]:
    """File an immutable regulatory snapshot if not already filed.

    Never overwrites or restates an already-filed month (`created=False` when existing).
    Returns `(snapshot_df, created_now)`.
    """
    cfg = settings or get_settings()
    cfg.ensure_directories()
    snapshot_json = cfg.snapshots_dir / f"monthly_return_{reporting_month}.json"

    if snapshot_exists(reporting_month, db_path=cfg.duckdb_path):
        existing_df = get_monthly_snapshot(reporting_month, db_path=cfg.duckdb_path)
        if not snapshot_json.is_file() and not existing_df.empty:
            _write_snapshot_json(snapshot_json, reporting_month, existing_df, cfg.sla_clock_stop)
        return existing_df, False

    computed = compute_monthly_return_from_db(reporting_month, db_path=cfg.duckdb_path)
    if computed.empty:
        return computed, False

    filed_at = datetime.now()
    with duckdb_connection(db_path=cfg.duckdb_path, read_only=False) as conn:
        for row in computed.itertuples(index=False):
            conn.execute(
                """
                INSERT INTO monthly_regulatory_snapshots (
                    reporting_month, category, registered, within_time, late,
                    pending, pct_within_time, filed_at, snapshot_version, sla_clock_stop_rule
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
                ON CONFLICT (reporting_month, category) DO NOTHING
                """,
                [
                    reporting_month,
                    str(row[0]),
                    int(row[1]),
                    int(row[2]),
                    int(row[3]),
                    int(row[4]),
                    int(row[5]),
                    filed_at,
                    cfg.sla_clock_stop,
                ],
            )

    _write_snapshot_json(snapshot_json, reporting_month, computed, cfg.sla_clock_stop)
    logger.info("Filed immutable monthly regulatory snapshot for %s.", reporting_month)
    return computed, True


def _write_snapshot_json(
    path: Path,
    reporting_month: str,
    df: pd.DataFrame,
    sla_clock_stop: str,
) -> None:
    payload: dict[str, Any] = {
        "reporting_month": reporting_month,
        "licensee": "Kshipra Jal Seva Limited",
        "immutable": True,
        "sla_clock_stop_rule": sla_clock_stop,
        "rows": df.to_dict(orient="records"),
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def get_monthly_snapshot(
    reporting_month: str,
    db_path: Path | None = None,
) -> pd.DataFrame:
    """Retrieve the frozen regulatory snapshot for `reporting_month`."""
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            """
            SELECT
                category AS "Complaint type",
                registered AS "Registered",
                within_time AS "Within time",
                late AS "Late",
                pending AS "Pending",
                pct_within_time AS "% within time"
            FROM monthly_regulatory_snapshots
            WHERE reporting_month = ?
            ORDER BY registered DESC, category
            """,
            [reporting_month],
        ).df()


def list_filed_months(db_path: Path | None = None) -> pd.DataFrame:
    """List all filed regulatory snapshot months with filing timestamps."""
    target = db_path or get_settings().duckdb_path
    with duckdb_connection(db_path=target, read_only=True) as conn:
        return conn.execute(
            """
            SELECT
                reporting_month,
                SUM(registered)::INTEGER AS total_registered,
                SUM(within_time)::INTEGER AS total_within_time,
                SUM(late)::INTEGER AS total_late,
                SUM(pending)::INTEGER AS total_pending,
                COALESCE(
                    ROUND(100.0 * SUM(within_time) / NULLIF(SUM(registered), 0), 0)::INTEGER,
                    0
                ) AS overall_pct_within_time,
                MIN(filed_at) AS filed_at,
                MAX(sla_clock_stop_rule) AS sla_clock_stop_rule
            FROM monthly_regulatory_snapshots
            GROUP BY reporting_month
            ORDER BY reporting_month
            """
        ).df()


def file_all_available_snapshots(settings: Settings | None = None) -> list[str]:
    """File immutable snapshots for all months present in `fact_complaints`."""
    cfg = settings or get_settings()
    with duckdb_connection(db_path=cfg.duckdb_path, read_only=True) as conn:
        months = [
            r[0]
            for r in conn.execute(
                "SELECT DISTINCT reporting_month FROM fact_complaints ORDER BY reporting_month"
            ).fetchall()
        ]
    newly_filed: list[str] = []
    for m in months:
        _, created = file_monthly_snapshot(m, settings=cfg)
        if created:
            newly_filed.append(m)
    return newly_filed


def export_monthly_return_pdf(df: pd.DataFrame, reporting_month: str, output_path: Path) -> Path:
    """Render a PDF matching `KJSL_report_formats.pdf` Page 2."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = FPDF(orientation="P", unit="mm", format="A4")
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
    pdf.cell(
        0,
        7,
        "MONTHLY RETURN OF CONSUMER COMPLAINTS",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
        align="C",
    )
    pdf.set_font("Helvetica", "", 9)
    pdf.cell(
        0,
        6,
        f"Month: {reporting_month}    |    Licensee: Kshipra Jal Seva Limited",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.ln(2)

    col_widths = [55, 25, 28, 22, 24, 34]
    headers = ["Complaint type", "Registered", "Within time", "Late", "Pending", "% within time"]
    pdf.set_font("Helvetica", "B", 9)
    for w, h in zip(col_widths, headers, strict=True):
        pdf.cell(w, 7, h, border=1, align="C")
    pdf.ln()

    pdf.set_font("Helvetica", "", 9)
    for row in df.itertuples(index=False):
        vals = [
            str(row[0]),
            f"{int(row[1]):,}",
            f"{int(row[2]):,}",
            f"{int(row[3]):,}",
            f"{int(row[4]):,}",
            str(int(row[5])),
        ]
        for idx, (w, val) in enumerate(zip(col_widths, vals, strict=True)):
            align = "L" if idx == 0 else "R"
            pdf.cell(w, 6, val, border=1, align=align)
        pdf.ln()

    pdf.ln(4)
    pdf.set_font("Helvetica", "I", 8)
    pdf.cell(
        0,
        5,
        "To be filed by the 10th of the following month. Figures once filed are not to be revised.",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.cell(
        0,
        5,
        "Provisional SLA note: Clock endpoint configurable pending Open Point 1 confirmation.",
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    pdf.output(str(output_path))
    return output_path


def export_monthly_return_bundle(
    reporting_month: str,
    settings: Settings | None = None,
) -> dict[str, Path]:
    """Export monthly return (CSV, XLSX, PDF) and zone-wise internal CSV/XLSX."""
    cfg = settings or get_settings()
    reg_dir = cfg.reports_dir / "regulatory"
    reg_dir.mkdir(parents=True, exist_ok=True)

    snapshot_df, _ = file_monthly_snapshot(reporting_month, settings=cfg)
    zone_df = compute_monthly_zone_breakdown(reporting_month, db_path=cfg.duckdb_path)

    csv_path = reg_dir / f"monthly_return_{reporting_month}.csv"
    xlsx_path = reg_dir / f"monthly_return_{reporting_month}.xlsx"
    pdf_path = reg_dir / f"monthly_return_{reporting_month}.pdf"
    zone_csv_path = reg_dir / f"monthly_return_{reporting_month}_by_zone.csv"

    snapshot_df.to_csv(csv_path, index=False)
    zone_df.to_csv(zone_csv_path, index=False)
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        snapshot_df.to_excel(writer, sheet_name="Regulator Return", index=False)
        zone_df.to_excel(writer, sheet_name="Zone Breakdown", index=False)
    export_monthly_return_pdf(snapshot_df, reporting_month, pdf_path)

    return {
        "csv": csv_path,
        "xlsx": xlsx_path,
        "pdf": pdf_path,
        "zone_csv": zone_csv_path,
    }
