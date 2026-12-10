"""Transformation module for CivicPulse.

Joins validated complaints with contract SLA targets and historical rules:
- Confirmed SLA clock stop (`resolved_dt_client`): `CLOSE_DT - 3 calendar days` before
  2026-04-01; `RESOLVED_DT` directly from 2026-04-01 onwards (never substituting `CLOSE_DT`).
- Confirmed historical Leakage SLA: 48h `WORKING` (< 2026-04-01) -> 24h `WORKING` (>= 2026-04-01).
- Configurable `CONTAMINATED WATER` clock (default `24X7` pending Sunita Joshi confirmation).
- Configurable 6-hour incident grouping with confirmed `>= 90%` resolution threshold.
- Separate PII-free `fact_tanker_requests.parquet` output for Mr. Parmar's zone counts.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, time
from pathlib import Path

import pandas as pd

from src.analytics.incident_metrics import assign_incidents
from src.ingestion.load_data import load_targets
from src.transformation.sla_calculator import (
    calculate_working_hours,
    compute_resolved_timestamp,
    compute_sla_due_timestamp,
    evaluate_sla_outcome,
    parse_hhmm,
    resolve_applicable_sla_target,
)
from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger
from src.validation.validate_data import normalize_locality, normalize_zone

logger = get_logger(__name__)

_parse_hhmm = parse_hhmm


def load_public_holidays(holidays_file: Path | None) -> frozenset[date]:
    """Load optional client public holiday dates (`YYYY-MM-DD`) from CSV."""
    if holidays_file is None or not holidays_file.is_file():
        return frozenset()

    holidays: set[date] = set()
    with holidays_file.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.reader(fh)
        for row in reader:
            if not row:
                continue
            val = row[0].strip()
            if not val or val.lower() in {"date", "holiday_date"}:
                continue
            holidays.add(datetime.strptime(val, "%Y-%m-%d").date())
    return frozenset(holidays)


def _select_sla_stop_dt(
    reg_dt: datetime,
    close_dt: datetime | None,
    resolved_dt: datetime | None,
    clock_stop_rule: str,
) -> datetime | None:
    """Resolve SLA clock stop timestamp according to the configured rule."""
    if clock_stop_rule == "resolved_dt_client":
        return compute_resolved_timestamp(reg_dt=reg_dt, close_dt=close_dt, resolved_dt=resolved_dt)
    if clock_stop_rule == "close_dt":
        return close_dt
    if clock_stop_rule == "resolved_dt":
        return resolved_dt
    if clock_stop_rule == "resolved_dt_if_valid_else_close_dt":
        if resolved_dt is not None and resolved_dt >= reg_dt:
            return resolved_dt
        return close_dt
    raise ValueError(f"Unsupported sla_clock_stop rule: {clock_stop_rule!r}")


def _build_tanker_requests_frame(cfg: Settings) -> pd.DataFrame:
    """Extract and normalize excluded `TANKER REQUEST` records into a PII-free frame."""
    columns = [
        "comp_no",
        "reporting_month",
        "zone_name",
        "zone_group",
        "raw_zone",
        "locality",
        "raw_status",
        "raw_source",
    ]
    rejected_path = cfg.data_rejected_dir / "rejected_records.parquet"
    if not rejected_path.is_file():
        return pd.DataFrame(columns=columns)

    rej_df = pd.read_parquet(rejected_path)
    if rej_df.empty or "reason_code" not in rej_df.columns:
        return pd.DataFrame(columns=columns)

    tanker_df = rej_df[rej_df["reason_code"] == "EXCLUDED_TANKER_REQUEST"].copy()
    if tanker_df.empty:
        return pd.DataFrame(columns=columns)

    rows: list[dict[str, str]] = []
    for row in tanker_df.itertuples(index=False):
        raw_zone = str(getattr(row, "raw_zone", "") or "").strip()
        zone_name, zone_group = normalize_zone(raw_zone, rollup_zone7=cfg.rollup_zone7_subzones)
        rows.append(
            {
                "comp_no": str(getattr(row, "comp_no", "") or "").strip(),
                "reporting_month": str(getattr(row, "reporting_month", "") or "").strip(),
                "zone_name": zone_name,
                "zone_group": zone_group,
                "raw_zone": raw_zone,
                "locality": normalize_locality(getattr(row, "raw_locality", "")),
                "raw_status": str(getattr(row, "raw_status", "") or "").strip().upper(),
                "raw_source": str(getattr(row, "raw_source", "") or "").strip().upper(),
            }
        )
    return pd.DataFrame(rows, columns=columns)


def transform_complaints(
    settings: Settings | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Transform `validated_complaints.parquet` into fact Parquets."""
    cfg = settings or get_settings()
    cfg.ensure_directories()

    validated_path = cfg.data_processed_dir / "validated_complaints.parquet"
    if not validated_path.is_file():
        raise FileNotFoundError(
            f"Validated Parquet not found at '{validated_path}'. Run ingestion first."
        )

    df = pd.read_parquet(validated_path)
    targets_df = load_targets(cfg.targets_file)
    holidays = load_public_holidays(cfg.holidays_file)
    work_start: time = parse_hhmm(cfg.working_hours_start)
    work_end: time = parse_hhmm(cfg.working_hours_end)

    target_map: dict[str, tuple[int, str]] = {
        str(r.COMP_TYPE): (int(r.TIME_ALLOWED_HRS), str(r.CLOCK))
        for r in targets_df.itertuples(index=False)
    }

    if cfg.as_of_timestamp:
        as_of_ts = datetime.strptime(cfg.as_of_timestamp, "%Y-%m-%d %H:%M:%S")
    elif not df.empty:
        as_of_ts = pd.Timestamp(df["reg_dt"].max()).to_pydatetime() + timedelta_one_second()
    else:
        as_of_ts = datetime.now()

    tanker_df = _build_tanker_requests_frame(cfg)
    tanker_df.to_parquet(cfg.data_processed_dir / "fact_tanker_requests.parquet", index=False)

    if df.empty:
        fact_complaints, fact_incidents = assign_incidents(
            df,
            window_hours=cfg.incident_window_hours,
            resolution_rule=cfg.incident_resolution_rule,
            resolution_threshold=cfg.incident_resolution_threshold,
            as_of_ts=as_of_ts,
            work_start=work_start,
            work_end=work_end,
            holidays=holidays,
        )
        fact_complaints.to_parquet(cfg.data_processed_dir / "fact_complaints.parquet", index=False)
        fact_incidents.to_parquet(cfg.data_processed_dir / "fact_incidents.parquet", index=False)
        return fact_complaints, fact_incidents

    sla_stop_dts: list[datetime | None] = []
    time_allowed_list: list[int | None] = []
    clock_types: list[str] = []
    sla_due_dts: list[datetime | None] = []
    sla_res_hours: list[float | None] = []
    raw_res_hours: list[float | None] = []
    is_resolved_flags: list[bool] = []
    is_within_sla_flags: list[bool | None] = []
    is_late_flags: list[bool | None] = []
    is_overdue_flags: list[bool] = []
    age_hours_list: list[float] = []
    ageing_buckets: list[str] = []
    anomaly_flags: list[bool] = []

    for row in df.itertuples(index=False):
        reg_dt = pd.Timestamp(row.reg_dt).to_pydatetime()
        close_dt = pd.Timestamp(row.close_dt).to_pydatetime() if pd.notna(row.close_dt) else None
        resolved_dt = (
            pd.Timestamp(row.resolved_dt).to_pydatetime() if pd.notna(row.resolved_dt) else None
        )
        cat = str(row.category)

        target_hrs, clock_type = resolve_applicable_sla_target(cat, reg_dt, target_map)
        if cat == "CONTAMINATED WATER" and target_hrs is not None:
            clock_type = cfg.contaminated_water_clock

        stop_dt = _select_sla_stop_dt(reg_dt, close_dt, resolved_dt, cfg.sla_clock_stop)

        sla_stop_dts.append(stop_dt)
        time_allowed_list.append(target_hrs)
        clock_types.append(clock_type)

        if target_hrs is not None and clock_type in {"WORKING", "24X7"}:
            due_dt = compute_sla_due_timestamp(
                reg_dt=reg_dt,
                time_allowed_hrs=float(target_hrs),
                clock_type=clock_type,
                work_start=work_start,
                work_end=work_end,
                holidays=holidays,
            )
        else:
            due_dt = None
        sla_due_dts.append(due_dt)

        has_anomaly = bool(stop_dt is not None and stop_dt < reg_dt) or bool(
            getattr(row, "has_resolved_before_reg_anomaly", False)
        )
        anomaly_flags.append(has_anomaly)

        # In resolved_dt_client mode (or valid >= reg_dt stops), a present stop_dt is resolved
        treat_as_resolved = stop_dt is not None and (
            stop_dt >= reg_dt or cfg.sla_clock_stop == "resolved_dt_client"
        )

        if treat_as_resolved and stop_dt is not None:
            is_res = True
            sla_hrs, raw_hrs, within, late = evaluate_sla_outcome(
                start_dt=reg_dt,
                stop_dt=stop_dt,
                time_allowed_hrs=target_hrs,
                clock_type=clock_type,
                work_start=work_start,
                work_end=work_end,
                holidays=holidays,
            )
            is_overdue = False
            age_hrs = max(0.0, float(raw_hrs or 0.0))
        else:
            is_res = False
            raw_hrs = None
            sla_hrs = None
            within = None
            late = None
            age_hrs = max(0.0, (as_of_ts - reg_dt).total_seconds() / 3600.0)
            is_overdue = (as_of_ts > due_dt) if due_dt is not None else False

        if age_hrs <= 24.0:
            bucket = "0-24h"
        elif age_hrs <= 48.0:
            bucket = "24-48h"
        elif age_hrs <= 72.0:
            bucket = "48-72h"
        elif age_hrs <= 168.0:
            bucket = "3-7d"
        else:
            bucket = ">7d"

        is_resolved_flags.append(is_res)
        raw_res_hours.append(raw_hrs)
        sla_res_hours.append(sla_hrs)
        is_within_sla_flags.append(within)
        is_late_flags.append(late)
        is_overdue_flags.append(is_overdue)
        age_hours_list.append(round(age_hrs, 2))
        ageing_buckets.append(bucket)

    transformed = df.copy()
    transformed["sla_stop_dt"] = pd.to_datetime(sla_stop_dts)
    transformed["time_allowed_hrs"] = pd.Series(time_allowed_list, dtype="Int64")
    transformed["clock_type"] = clock_types
    transformed["sla_due_dt"] = pd.to_datetime(sla_due_dts)
    transformed["sla_resolution_hours"] = pd.Series(sla_res_hours, dtype="float64")
    transformed["raw_resolution_hours"] = pd.Series(raw_res_hours, dtype="float64")
    transformed["is_resolved"] = is_resolved_flags
    transformed["is_within_sla"] = pd.Series(is_within_sla_flags, dtype="boolean")
    transformed["is_late"] = pd.Series(is_late_flags, dtype="boolean")
    transformed["is_overdue"] = is_overdue_flags
    transformed["age_hours"] = age_hours_list
    transformed["ageing_bucket"] = ageing_buckets
    transformed["has_resolved_before_reg_anomaly"] = anomaly_flags
    transformed["sla_clock_stop_rule"] = cfg.sla_clock_stop
    transformed["as_of_timestamp"] = as_of_ts

    fact_complaints, fact_incidents = assign_incidents(
        transformed,
        window_hours=cfg.incident_window_hours,
        resolution_rule=cfg.incident_resolution_rule,
        resolution_threshold=cfg.incident_resolution_threshold,
        as_of_ts=as_of_ts,
        work_start=work_start,
        work_end=work_end,
        holidays=holidays,
    )

    fact_complaints_path = cfg.data_processed_dir / "fact_complaints.parquet"
    fact_incidents_path = cfg.data_processed_dir / "fact_incidents.parquet"
    fact_complaints.to_parquet(fact_complaints_path, index=False)
    fact_incidents.to_parquet(fact_incidents_path, index=False)

    logger.info(
        "Transformed %d complaints into %d incidents and %d tanker requests (SLA stop rule=%s).",
        len(fact_complaints),
        len(fact_incidents),
        len(tanker_df),
        cfg.sla_clock_stop,
    )
    return fact_complaints, fact_incidents


def timedelta_one_second():
    """Return a 1-second timedelta for default `as_of_timestamp` bounds."""
    from datetime import timedelta

    return timedelta(seconds=1)


__all__ = [
    "calculate_working_hours",
    "compute_resolved_timestamp",
    "compute_sla_due_timestamp",
    "evaluate_sla_outcome",
    "load_public_holidays",
    "resolve_applicable_sla_target",
    "transform_complaints",
]
