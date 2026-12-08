"""Row-level data validation, normalization, and quarantine module for CivicPulse.

Validates raw monthly complaint DataFrames against Pandera schemas and BRD rules:
- Removes personal data (`CONSUMER`, `MOBILE`) from all validated and rejected outputs.
- Rejects `TEST` rows BEFORE `COMP_NO` deduplication so test twins never shadow
  genuine complaints.
- Sets aside invalid, excluded, and duplicate rows with explicit reason codes rather
  than silently dropping or silently correcting them.
- Enforces `rows_read == len(validated_df) + len(rejected_df)`.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from src.utils.config import Settings, get_settings
from src.validation.schemas import (
    CATEGORY_ALIASES,
    CONTRACT_CATEGORIES,
    LOCALITY_ALIASES,
    OPEN_STATUSES,
    RESOLVED_STATUSES,
    SUPPORTED_DT_FORMATS,
    VALID_STATUSES,
    ZONE_ALIASES,
    ValidatedComplaintSchema,
    build_raw_structure_schema,
)


def parse_timestamp(raw_value: Any) -> datetime | None:
    """Parse supported KJSL timestamp formats into a naive local `datetime`."""
    if raw_value is None or (isinstance(raw_value, float) and pd.isna(raw_value)):
        return None
    text = str(raw_value).strip()
    if not text or text.lower() in {"nan", "nat", "none"}:
        return None
    for fmt in SUPPORTED_DT_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def normalize_category(raw_category: Any) -> str | None:
    """Map raw category spelling variants to canonical category names."""
    if raw_category is None:
        return None
    cleaned = str(raw_category).strip().upper()
    if not cleaned:
        return None
    return CATEGORY_ALIASES.get(cleaned)


def normalize_zone(raw_zone: Any, rollup_zone7: bool = False) -> tuple[str, str]:
    """Normalize raw zone names into `(zone_name, zone_group)`.

    Blank zones map to `UNALLOCATED` (never dropped, per BRD Rule 5).
    `ZONE 7A` and `ZONE 7B` map to `zone_group = ZONE 7`.
    """
    cleaned = "" if raw_zone is None else str(raw_zone).strip().upper()
    canonical = ZONE_ALIASES.get(cleaned)
    if canonical is None:
        # Handle unmapped whitespace variants like 'Zone  11'
        compact = " ".join(cleaned.split())
        canonical = ZONE_ALIASES.get(compact, compact or "UNALLOCATED")

    zone_group = "ZONE 7" if canonical in {"ZONE 7", "ZONE 7A", "ZONE 7B"} else canonical
    zone_name = zone_group if (rollup_zone7 and zone_group == "ZONE 7") else canonical
    return zone_name, zone_group


def normalize_locality(raw_locality: Any) -> str:
    """Normalize free-text locality strings for reliable incident grouping."""
    cleaned = "" if raw_locality is None else " ".join(str(raw_locality).strip().split())
    if not cleaned:
        return "Unknown"
    return LOCALITY_ALIASES.get(cleaned.upper(), cleaned.title())


def normalize_status(raw_status: Any) -> str | None:
    """Normalize status casing (`open` -> `OPEN`, `closed` -> `CLOSED`, etc.)."""
    if raw_status is None:
        return None
    cleaned = " ".join(str(raw_status).strip().upper().split())
    return cleaned if cleaned in VALID_STATUSES else None


def _build_rejected_record(
    row: dict[str, Any],
    reporting_month: str,
    source_file: str,
    row_number: int,
    reason_code: str,
    reason_detail: str,
) -> dict[str, Any]:
    """Construct a PII-free rejected record dictionary."""
    return {
        "comp_no": str(row.get("COMP_NO") or "").strip(),
        "reporting_month": reporting_month,
        "source_file": source_file,
        "row_number": row_number,
        "reason_code": reason_code,
        "reason_detail": reason_detail,
        "raw_reg_dt": str(row.get("REG_DT") or "").strip(),
        "raw_close_dt": str(row.get("CLOSE_DT") or "").strip(),
        "raw_resolved_dt": str(row.get("RESOLVED_DT") or "").strip(),
        "raw_comp_type": str(row.get("COMP_TYPE") or "").strip(),
        "raw_zone": str(row.get("ZONE") or "").strip(),
        "raw_status": str(row.get("STATUS") or "").strip(),
        "raw_source": str(row.get("SOURCE") or "").strip(),
        "raw_locality": str(row.get("LOCALITY") or "").strip(),
    }


def _summarize_rejections(rejected_df: pd.DataFrame) -> pd.DataFrame:
    """Aggregate rejection counts and up to 3 sample COMP_NOs per reason code."""
    if rejected_df.empty:
        return pd.DataFrame(columns=["reason_code", "row_count", "sample_comp_nos"])

    rows: list[dict[str, Any]] = []
    for reason_code, group in rejected_df.groupby("reason_code", sort=True):
        samples = [c for c in group["comp_no"].dropna().astype(str).tolist() if c][:3]
        rows.append(
            {
                "reason_code": str(reason_code),
                "row_count": int(len(group)),
                "sample_comp_nos": ", ".join(samples),
            }
        )
    return pd.DataFrame(rows).sort_values("row_count", ascending=False).reset_index(drop=True)


def validate_monthly_dataframe(
    raw_df: pd.DataFrame,
    reporting_month: str,
    source_file: str,
    settings: Settings | None = None,
    existing_comp_nos: set[str] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Validate and clean a single monthly complaint DataFrame.

    Returns:
        `(validated_df, rejected_df, quality_summary_df)` with zero personal data
        (`CONSUMER`, `MOBILE` are never propagated).
    """
    cfg = settings or get_settings()
    raw_schema = build_raw_structure_schema()
    raw_schema.validate(raw_df)

    allowed_categories = set(CONTRACT_CATEGORIES)
    if cfg.include_tanker_requests:
        allowed_categories.add("TANKER REQUEST")

    apply_sept_tz = cfg.normalize_september_utc_offset and reporting_month.strip() == "2026-09"
    tz_delta = timedelta(hours=5, minutes=30)

    seen_external = set(existing_comp_nos or ())
    accepted_by_comp_no: dict[str, dict[str, Any]] = {}
    rejected_rows: list[dict[str, Any]] = []

    records = raw_df.fillna("").to_dict(orient="records")
    for idx, row in enumerate(records, start=1):
        comp_no = str(row.get("COMP_NO") or "").strip()
        raw_source = str(row.get("SOURCE") or "").strip()
        raw_comp_type = str(row.get("COMP_TYPE") or "").strip()
        raw_status = str(row.get("STATUS") or "").strip()

        if not comp_no or not raw_source or not raw_comp_type or not raw_status:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "INVALID_STRUCTURE",
                    "Blank COMP_NO, COMP_TYPE, STATUS, or SOURCE.",
                )
            )
            continue

        norm_cat = normalize_category(raw_comp_type)
        if norm_cat == "TEST":
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "TEST_RECORD",
                    "Marked as TEST entry (BRD Rule 6); excluded before deduplication.",
                )
            )
            continue

        if norm_cat == "BILLING":
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "EXCLUDED_BILLING",
                    "Billing dispute out of scope (BRD Section 5.2 & Rule 4).",
                )
            )
            continue

        if norm_cat == "TANKER REQUEST" and not cfg.include_tanker_requests:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "EXCLUDED_TANKER_REQUEST",
                    "Tanker request excluded pending client Open Point 5 decision.",
                )
            )
            continue

        if norm_cat is None or norm_cat not in allowed_categories:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "INVALID_CATEGORY",
                    f"Unrecognized complaint category '{raw_comp_type}'.",
                )
            )
            continue

        norm_stat = normalize_status(raw_status)
        if norm_stat is None:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "INVALID_STATUS",
                    f"Unrecognized status '{raw_status}'.",
                )
            )
            continue

        raw_reg_str = str(row.get("REG_DT") or "").strip()
        raw_close_str = str(row.get("CLOSE_DT") or "").strip()
        raw_resolved_str = str(row.get("RESOLVED_DT") or "").strip()

        reg_dt = parse_timestamp(raw_reg_str)
        close_dt = parse_timestamp(raw_close_str)
        resolved_dt = parse_timestamp(raw_resolved_str)

        if reg_dt is None:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "INVALID_DATE",
                    f"Missing or unparseable REG_DT '{raw_reg_str}'.",
                )
            )
            continue

        if raw_close_str and close_dt is None:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "INVALID_DATE",
                    f"Unparseable CLOSE_DT '{raw_close_str}'.",
                )
            )
            continue

        if raw_resolved_str and resolved_dt is None:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "INVALID_DATE",
                    f"Unparseable RESOLVED_DT '{raw_resolved_str}'.",
                )
            )
            continue

        if close_dt is not None and close_dt < reg_dt:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "CLOSE_BEFORE_OPEN",
                    f"CLOSE_DT ({close_dt}) is earlier than REG_DT ({reg_dt}).",
                )
            )
            continue

        if norm_stat in RESOLVED_STATUSES and close_dt is None:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "CLOSE_BEFORE_OPEN",
                    f"Status is {norm_stat} but CLOSE_DT is blank.",
                )
            )
            continue

        if norm_stat in OPEN_STATUSES and close_dt is not None:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "CLOSE_BEFORE_OPEN",
                    f"Status is {norm_stat} but CLOSE_DT is populated.",
                )
            )
            continue

        # Deduplicate multi-channel / duplicate COMP_NO entries
        if comp_no in seen_external:
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "DUPLICATE_RECORD",
                    f"COMP_NO '{comp_no}' already loaded in another month.",
                )
            )
            continue

        if comp_no in accepted_by_comp_no:
            existing_rec = accepted_by_comp_no[comp_no]
            sources = existing_rec["_sources_list"]
            if raw_source.upper() not in sources:
                sources.append(raw_source.upper())
            existing_rec["all_sources"] = " | ".join(sources)
            existing_rec["channel_count"] = len(sources)
            rejected_rows.append(
                _build_rejected_record(
                    row,
                    reporting_month,
                    source_file,
                    idx,
                    "DUPLICATE_RECORD",
                    f"Duplicate/multi-channel entry for COMP_NO '{comp_no}' (source={raw_source}).",
                )
            )
            continue

        if apply_sept_tz:
            reg_dt = reg_dt + tz_delta
            if close_dt is not None:
                close_dt = close_dt + tz_delta
            if resolved_dt is not None:
                resolved_dt = resolved_dt + tz_delta

        zone_name, zone_group = normalize_zone(
            row.get("ZONE"), rollup_zone7=cfg.rollup_zone7_subzones
        )
        locality = normalize_locality(row.get("LOCALITY"))
        resolved_before_reg = resolved_dt is not None and resolved_dt < reg_dt

        accepted_by_comp_no[comp_no] = {
            "comp_no": comp_no,
            "reporting_month": reporting_month,
            "reg_month": reg_dt.strftime("%Y-%m"),
            "source_file": source_file,
            "reg_dt": reg_dt,
            "close_dt": close_dt,
            "resolved_dt": resolved_dt,
            "category": norm_cat,
            "raw_category": raw_comp_type,
            "zone_name": zone_name,
            "zone_group": zone_group,
            "raw_zone": str(row.get("ZONE") or "").strip(),
            "locality": locality,
            "status": norm_stat,
            "primary_source": raw_source.upper(),
            "all_sources": raw_source.upper(),
            "channel_count": 1,
            "is_tz_adjusted": apply_sept_tz,
            "tz_adjustment_note": "UTC_TO_IST_PLUS_0530" if apply_sept_tz else "",
            "has_resolved_before_reg_anomaly": resolved_before_reg,
            "_sources_list": [raw_source.upper()],
        }

    validated_records = list(accepted_by_comp_no.values())
    for rec in validated_records:
        rec.pop("_sources_list", None)

    validated_df = pd.DataFrame(validated_records)
    if validated_df.empty:
        validated_df = pd.DataFrame(
            columns=[
                "comp_no",
                "reporting_month",
                "reg_month",
                "source_file",
                "reg_dt",
                "close_dt",
                "resolved_dt",
                "category",
                "raw_category",
                "zone_name",
                "zone_group",
                "raw_zone",
                "locality",
                "status",
                "primary_source",
                "all_sources",
                "channel_count",
                "is_tz_adjusted",
                "tz_adjustment_note",
                "has_resolved_before_reg_anomaly",
            ]
        )
    else:
        validated_df["reg_dt"] = pd.to_datetime(validated_df["reg_dt"])
        validated_df["close_dt"] = pd.to_datetime(validated_df["close_dt"])
        validated_df["resolved_dt"] = pd.to_datetime(validated_df["resolved_dt"])
        ValidatedComplaintSchema.validate(validated_df)

    rejected_df = pd.DataFrame(rejected_rows)
    if rejected_df.empty:
        rejected_df = pd.DataFrame(
            columns=[
                "comp_no",
                "reporting_month",
                "source_file",
                "row_number",
                "reason_code",
                "reason_detail",
                "raw_reg_dt",
                "raw_close_dt",
                "raw_resolved_dt",
                "raw_comp_type",
                "raw_zone",
                "raw_status",
                "raw_source",
                "raw_locality",
            ]
        )

    quality_summary_df = _summarize_rejections(rejected_df)
    return validated_df, rejected_df, quality_summary_df
