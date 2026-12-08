"""Transformation module for CivicPulse.

Joins validated complaints with contract SLA targets, computes exact working-hours
and 24x7 elapsed resolution times, calculates deterministic `sla_due_dt` timestamps,
applies configurable Open Point rules, runs 6-hour incident grouping, and writes
processed Parquet datasets ready for DuckDB warehouse creation.
"""

from __future__ import annotations

import csv
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd

from src.analytics.incident_metrics import assign_incidents
from src.ingestion.load_data import load_targets
from src.utils.config import Settings, get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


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


def _parse_hhmm(hhmm: str) -> time:
    parts = hhmm.strip().split(":")
    return time(int(parts[0]), int(parts[1]))


def calculate_working_hours(
    start_dt: datetime,
    end_dt: datetime,
    work_start: time = time(10, 0),
    work_end: time = time(17, 30),
    holidays: frozenset[date] = frozenset(),
) -> float:
    """Compute elapsed working hours between `start_dt` and `end_dt`.

    Working schedule (BRD Rule 3): Monday–Saturday (`weekday() < 6`),
    10:00 AM to 5:30 PM (7.5 hours/day), excluding supplied public holidays.
    """
    if end_dt <= start_dt:
        return 0.0

    total_seconds = 0.0
    cur_date = start_dt.date()
    end_date = end_dt.date()

    while cur_date <= end_date:
        if cur_date.weekday() < 6 and cur_date not in holidays:
            day_start = datetime.combine(cur_date, work_start)
            day_end = datetime.combine(cur_date, work_end)
            overlap_start = max(start_dt, day_start)
            overlap_end = min(end_dt, day_end)
            if overlap_end > overlap_start:
                total_seconds += (overlap_end - overlap_start).total_seconds()
        cur_date += timedelta(days=1)

    return total_seconds / 3600.0


def compute_sla_due_timestamp(
    reg_dt: datetime,
    time_allowed_hrs: float,
    clock_type: str,
    work_start: time = time(10, 0),
    work_end: time = time(17, 30),
    holidays: frozenset[date] = frozenset(),
) -> datetime:
    """Calculate the exact deadline timestamp when `time_allowed_hrs` expires."""
    if clock_type == "24X7":
        return reg_dt + timedelta(hours=time_allowed_hrs)

    remaining_seconds = time_allowed_hrs * 3600.0
    cur_date = reg_dt.date()
    while remaining_seconds > 0:
        if cur_date.weekday() < 6 and cur_date not in holidays:
            day_start = max(reg_dt, datetime.combine(cur_date, work_start))
            day_end = datetime.combine(cur_date, work_end)
            if day_end > day_start:
                available = (day_end - day_start).total_seconds()
                if remaining_seconds <= available:
                    return day_start + timedelta(seconds=remaining_seconds)
                remaining_seconds -= available
        cur_date += timedelta(days=1)

    return reg_dt


def _select_sla_stop_dt(
    reg_dt: datetime,
    close_dt: datetime | None,
    resolved_dt: datetime | None,
    clock_stop_rule: str,
) -> datetime | None:
    """Resolve SLA clock stop timestamp according to configurable Open Point 1 rule."""
    if clock_stop_rule == "close_dt":
        return close_dt
    if clock_stop_rule == "resolved_dt":
        return resolved_dt
    if clock_stop_rule == "resolved_dt_if_valid_else_close_dt":
        if resolved_dt is not None and resolved_dt >= reg_dt:
            return resolved_dt
        return close_dt
    raise ValueError(f"Unsupported sla_clock_stop rule: {clock_stop_rule!r}")


def transform_complaints(
    settings: Settings | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Transform `validated_complaints.parquet` into `fact_complaints` and `fact_incidents` Parquets."""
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
    work_start = _parse_hhmm(cfg.working_hours_start)
    work_end = _parse_hhmm(cfg.working_hours_end)

    target_map: dict[str, tuple[int, str]] = {
        str(r.COMP_TYPE): (int(r.TIME_ALLOWED_HRS), str(r.CLOCK))
        for r in targets_df.itertuples(index=False)
    }

    if cfg.as_of_timestamp:
        as_of_ts = datetime.strptime(cfg.as_of_timestamp, "%Y-%m-%d %H:%M:%S")
    elif not df.empty:
        as_of_ts = pd.Timestamp(df["reg_dt"].max()).to_pydatetime() + timedelta(seconds=1)
    else:
        as_of_ts = datetime.now()

    if df.empty:
        fact_complaints, fact_incidents = assign_incidents(
            df,
            window_hours=cfg.incident_window_hours,
            resolution_rule=cfg.incident_resolution_rule,
            as_of_ts=as_of_ts,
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

    for row in df.itertuples(index=False):
        reg_dt = pd.Timestamp(row.reg_dt).to_pydatetime()
        close_dt = pd.Timestamp(row.close_dt).to_pydatetime() if pd.notna(row.close_dt) else None
        resolved_dt = (
            pd.Timestamp(row.resolved_dt).to_pydatetime() if pd.notna(row.resolved_dt) else None
        )
        cat = str(row.category)

        target_info = target_map.get(cat)
        target_hrs = target_info[0] if target_info else None
        clock_type = target_info[1] if target_info else "NONE"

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

        if stop_dt is not None and stop_dt >= reg_dt:
            is_res = True
            raw_hrs = (stop_dt - reg_dt).total_seconds() / 3600.0
            if clock_type == "24X7":
                sla_hrs = raw_hrs
            elif clock_type == "WORKING":
                sla_hrs = calculate_working_hours(
                    reg_dt, stop_dt, work_start=work_start, work_end=work_end, holidays=holidays
                )
            else:
                sla_hrs = raw_hrs

            if target_hrs is not None:
                within = sla_hrs <= float(target_hrs) + 1e-9
                late = not within
            else:
                within = None
                late = None

            is_overdue = False
            age_hrs = raw_hrs
        else:
            is_res = False
            raw_hrs = None
            sla_hrs = None
            within = None
            late = None

            # Pending / open complaint evaluated against `as_of_ts`
            age_hrs = max(0.0, (as_of_ts - reg_dt).total_seconds() / 3600.0)
            if due_dt is not None:
                is_overdue = as_of_ts > due_dt
            else:
                is_overdue = False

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
        raw_res_hours.append(round(raw_hrs, 4) if raw_hrs is not None else None)
        sla_res_hours.append(round(sla_hrs, 4) if sla_hrs is not None else None)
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
    transformed["sla_clock_stop_rule"] = cfg.sla_clock_stop
    transformed["as_of_timestamp"] = as_of_ts

    fact_complaints, fact_incidents = assign_incidents(
        transformed,
        window_hours=cfg.incident_window_hours,
        resolution_rule=cfg.incident_resolution_rule,
        as_of_ts=as_of_ts,
    )

    fact_complaints_path = cfg.data_processed_dir / "fact_complaints.parquet"
    fact_incidents_path = cfg.data_processed_dir / "fact_incidents.parquet"
    fact_complaints.to_parquet(fact_complaints_path, index=False)
    fact_incidents.to_parquet(fact_incidents_path, index=False)

    logger.info(
        "Transformed %d complaints into %d incidents (SLA stop rule=%s).",
        len(fact_complaints),
        len(fact_incidents),
        cfg.sla_clock_stop,
    )
    return fact_complaints, fact_incidents
