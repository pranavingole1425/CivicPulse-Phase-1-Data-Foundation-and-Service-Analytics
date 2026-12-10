"""Reusable SLA, working-hours, and historical timestamp calculation helpers.

Single source of truth shared by complaint transformation (`transform.py`) and
incident resolution (`incident_metrics.py`) so SLA math is never duplicated.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

APRIL_2026_CUTOFF: datetime = datetime(2026, 4, 1, 0, 0, 0)
HISTORICAL_LEAKAGE_HOURS_PRE_APR: int = 48
HISTORICAL_LEAKAGE_HOURS_FROM_APR: int = 24


def parse_hhmm(hhmm: str) -> time:
    """Parse an `HH:MM` string into a `datetime.time`."""
    parts = hhmm.strip().split(":")
    return time(int(parts[0]), int(parts[1]))


def _count_mid_working_days(
    first_mid_date: date,
    mid_days: int,
    holidays: frozenset[date],
) -> int:
    """Count Mon–Sat working days across `mid_days` consecutive days in O(1) time."""
    if mid_days <= 0:
        return 0
    full_weeks, rem = divmod(mid_days, 7)
    workdays = full_weeks * 6
    if rem:
        start_wd = first_mid_date.weekday()
        sunday_offset = (6 - start_wd) % 7
        workdays += rem - 1 if sunday_offset < rem else rem
    if holidays:
        last_mid_date = first_mid_date + timedelta(days=mid_days - 1)
        workdays -= sum(
            1 for h in holidays if first_mid_date <= h <= last_mid_date and h.weekday() < 6
        )
    return max(0, workdays)


def calculate_working_hours(
    start_dt: datetime,
    end_dt: datetime,
    work_start: time = time(10, 0),
    work_end: time = time(17, 30),
    holidays: frozenset[date] = frozenset(),
) -> float:
    """Compute elapsed working hours between `start_dt` and `end_dt` in O(1) calendar time.

    Working schedule (BRD Rule 3): Monday–Saturday (`weekday() < 6`),
    10:00 AM to 5:30 PM (7.5 hours/day), excluding supplied public holidays.
    """
    if end_dt <= start_dt:
        return 0.0

    start_date = start_dt.date()
    end_date = end_dt.date()

    if start_date == end_date:
        if start_date.weekday() >= 6 or start_date in holidays:
            return 0.0
        overlap_start = max(start_dt, datetime.combine(start_date, work_start))
        overlap_end = min(end_dt, datetime.combine(start_date, work_end))
        return max(0.0, (overlap_end - overlap_start).total_seconds()) / 3600.0

    total_seconds = 0.0
    if start_date.weekday() < 6 and start_date not in holidays:
        day_start = max(start_dt, datetime.combine(start_date, work_start))
        day_end = datetime.combine(start_date, work_end)
        if day_end > day_start:
            total_seconds += (day_end - day_start).total_seconds()

    mid_days = (end_date - start_date).days - 1
    if mid_days > 0:
        daily_seconds = max(
            0.0,
            (
                datetime.combine(start_date, work_end) - datetime.combine(start_date, work_start)
            ).total_seconds(),
        )
        total_seconds += (
            _count_mid_working_days(start_date + timedelta(days=1), mid_days, holidays)
            * daily_seconds
        )

    if end_date.weekday() < 6 and end_date not in holidays:
        day_start = datetime.combine(end_date, work_start)
        day_end = min(end_dt, datetime.combine(end_date, work_end))
        if day_end > day_start:
            total_seconds += (day_end - day_start).total_seconds()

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
    if remaining_seconds <= 0:
        return reg_dt

    cur_date = reg_dt.date()
    if cur_date.weekday() < 6 and cur_date not in holidays:
        day_start = max(reg_dt, datetime.combine(cur_date, work_start))
        day_end = datetime.combine(cur_date, work_end)
        if day_end > day_start:
            available = (day_end - day_start).total_seconds()
            if remaining_seconds <= available:
                return day_start + timedelta(seconds=remaining_seconds)
            remaining_seconds -= available
    cur_date += timedelta(days=1)

    daily_seconds = (
        datetime.combine(cur_date, work_end) - datetime.combine(cur_date, work_start)
    ).total_seconds()
    if not holidays and daily_seconds > 0:
        weekly_seconds = 6.0 * daily_seconds
        if remaining_seconds > weekly_seconds:
            full_weeks = int((remaining_seconds - 1e-9) // weekly_seconds)
            if full_weeks > 0:
                cur_date += timedelta(days=full_weeks * 7)
                remaining_seconds -= full_weeks * weekly_seconds

    while remaining_seconds > 0:
        if cur_date.weekday() < 6 and cur_date not in holidays:
            day_start = datetime.combine(cur_date, work_start)
            day_end = datetime.combine(cur_date, work_end)
            if day_end > day_start:
                available = (day_end - day_start).total_seconds()
                if remaining_seconds <= available:
                    return day_start + timedelta(seconds=remaining_seconds)
                remaining_seconds -= available
        cur_date += timedelta(days=1)

    return reg_dt


def compute_resolved_timestamp(
    reg_dt: datetime,
    close_dt: datetime | None,
    resolved_dt: datetime | None,
) -> datetime | None:
    """Determine the complaint resolution timestamp per confirmed client rule.

    - Before 2026-04-01 (`reg_dt < 2026-04-01`): `CLOSE_DT - 3 calendar days`
      (because CLOSED was auto-applied 3 days after resolution and `RESOLVED_DT`
      was absent in raw registers before April 2026).
    - From 2026-04-01 onwards (`reg_dt >= 2026-04-01`): `RESOLVED_DT` directly.
      Never silently substitutes `CLOSE_DT` if `RESOLVED_DT` is missing.
    """
    if reg_dt < APRIL_2026_CUTOFF:
        return (close_dt - timedelta(days=3)) if close_dt is not None else None
    return resolved_dt


def resolve_applicable_sla_target(
    category: str,
    reg_dt: datetime,
    target_map: dict[str, tuple[int, str]],
) -> tuple[int | None, str]:
    """Select `(time_allowed_hrs, clock_type)` based on `reg_dt` and targets table.

    Applies confirmed historical Leakage SLA change:
    - LEAKAGE registered before 2026-04-01 -> 48 hours (`WORKING` clock)
    - LEAKAGE registered from 2026-04-01 onwards -> 24 hours (`WORKING` clock)
    """
    target_info = target_map.get(category)
    if category == "LEAKAGE":
        clock = (
            target_info[1] if (target_info and target_info[1] in {"WORKING", "24X7"}) else "WORKING"
        )
        hrs = (
            HISTORICAL_LEAKAGE_HOURS_PRE_APR
            if reg_dt < APRIL_2026_CUTOFF
            else HISTORICAL_LEAKAGE_HOURS_FROM_APR
        )
        return hrs, clock

    if target_info is not None:
        return target_info[0], target_info[1]
    return None, "NONE"


def evaluate_sla_outcome(
    start_dt: datetime,
    stop_dt: datetime | None,
    time_allowed_hrs: int | float | None,
    clock_type: str,
    work_start: time = time(10, 0),
    work_end: time = time(17, 30),
    holidays: frozenset[date] = frozenset(),
) -> tuple[float | None, float | None, bool | None, bool | None]:
    """Evaluate `(sla_hours, raw_hours, is_within_sla, is_late)` using a single rule."""
    if stop_dt is None:
        return None, None, None, None

    raw_hrs = (stop_dt - start_dt).total_seconds() / 3600.0
    if clock_type == "WORKING":
        sla_hrs = calculate_working_hours(
            start_dt,
            stop_dt,
            work_start=work_start,
            work_end=work_end,
            holidays=holidays,
        )
    else:
        sla_hrs = max(0.0, raw_hrs)

    if time_allowed_hrs is not None:
        within = sla_hrs <= float(time_allowed_hrs) + 1e-9
        late = not within
    else:
        within = None
        late = None

    return round(sla_hrs, 4), round(raw_hrs, 4), within, late
