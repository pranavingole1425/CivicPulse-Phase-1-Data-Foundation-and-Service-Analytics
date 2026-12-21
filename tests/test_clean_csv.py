"""Tests for per-CSV cleaning, manifest generation, and operational insights."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest
from src.analytics.insights import (
    generate_executive_insights,
    get_channel_efficiency_insights,
    get_cleaning_manifest_summary,
    get_locality_hotspots,
    get_policy_and_seasonal_insights,
    get_time_window_insights,
    get_zone_category_hotspots,
)
from src.database.create_tables import build_warehouse
from src.ingestion.load_data import ingest_all_months
from src.transformation.transform import transform_complaints
from src.utils.config import Settings
from src.validation.clean_csv import clean_all_csvs, load_cleaned_monthly_csv


def _setup_raw_csvs(tmp_path: Path) -> Settings:
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\n leakage ,24, working \nNO WATER,12,24X7\n",
        encoding="utf-8",
    )

    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_C1",
                "REG_DT": "10-03-2026 10:00",
                "CLOSE_DT": "10-03-2026 14:00",
                "COMP_TYPE": "Leak",
                "ZONE": "Z-01",
                "STATUS": "closed",
                "SOURCE": "app",
                "CONSUMER": "PII Person 1",
                "MOBILE": "9876543210",
                "LOCALITY": "freeganj",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_C2",
                "REG_DT": "10-03-2026 11:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "TEST",
                "ZONE": "ZONE 4",
                "STATUS": "OPEN",
                "SOURCE": "CALL",
                "CONSUMER": "PII Person 2",
                "MOBILE": "9876543211",
                "LOCALITY": "Nana kheda",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_C3",
                "REG_DT": "10-03-2026 12:00",
                "CLOSE_DT": "10-03-2026 15:00",
                "COMP_TYPE": "TANKER REQUEST",
                "ZONE": "ZONE-4",
                "STATUS": "CLOSED",
                "SOURCE": "PHONE",
                "CONSUMER": "PII Person 3",
                "MOBILE": "9876543212",
                "LOCALITY": "Nana kheda",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_03.csv", index=False)

    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_C4",
                "REG_DT": "15-08-2026 09:00",
                "CLOSE_DT": "20-08-2026 16:00",
                "COMP_TYPE": "LEAKAGE.",
                "ZONE": "",
                "STATUS": "CLOSED",
                "SOURCE": "CM HELPLINE",
                "CONSUMER": "PII Person 4",
                "MOBILE": "9876543213",
                "LOCALITY": "Nana kheda",
                "RESOLVED_DT": "20-08-2026 16:00",
            },
            {
                "COMP_NO": "KJ_C1",
                "REG_DT": "15-08-2026 10:00",
                "CLOSE_DT": "15-08-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "PII Person 1",
                "MOBILE": "9876543210",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "15-08-2026 12:00",
            },
        ]
    ).to_csv(raw_dir / "KJSL_complaints_2026_08.csv", index=False)

    return Settings(
        app_env="testing",
        duckdb_path=tmp_path / "warehouse" / "clean_test.duckdb",
        data_raw_dir=raw_dir,
        data_staging_dir=tmp_path / "data" / "staging",
        data_validated_dir=tmp_path / "data" / "validated",
        data_rejected_dir=tmp_path / "data" / "rejected",
        data_processed_dir=tmp_path / "data" / "processed",
        parquet_dir=tmp_path / "data" / "processed",
        targets_file=targets,
        log_dir=tmp_path / "logs",
        app_log_file=tmp_path / "logs" / "app.log",
        ingestion_log_dir=tmp_path / "logs" / "ingestion",
        reports_dir=tmp_path / "reports",
        snapshots_dir=tmp_path / "reports" / "regulatory" / "snapshots",
    )


@pytest.mark.unit
def test_clean_all_csvs_separately_and_zero_pii(tmp_path: Path) -> None:
    """Verify every raw CSV is cleaned individually into `data/validated/` with zero PII."""
    cfg = _setup_raw_csvs(tmp_path)
    summary = clean_all_csvs(settings=cfg)

    assert summary["files_cleaned"] == 3  # targets + 2026_03 + 2026_08
    assert summary["monthly_files_cleaned"] == 2
    assert summary["total_raw_rows"] == 5
    assert summary["total_cleaned_rows"] == 2
    assert summary["total_rejected_rows"] == 3

    mar_csv = cfg.data_validated_dir / "cleaned_KJSL_complaints_2026_03.csv"
    aug_csv = cfg.data_validated_dir / "cleaned_KJSL_complaints_2026_08.csv"
    targets_csv = cfg.data_validated_dir / "cleaned_KJSL_complaints_targets.csv"
    tanker_mar = cfg.data_validated_dir / "cleaned_tanker_requests_2026-03.csv"
    manifest_csv = cfg.data_validated_dir / "cleaning_manifest.csv"
    report_md = cfg.data_validated_dir / "cleaning_report.md"

    for path in (mar_csv, aug_csv, targets_csv, tanker_mar, manifest_csv, report_md):
        assert path.is_file(), f"Missing expected cleaned output: {path}"
        content = path.read_text(encoding="utf-8")
        assert "PII Person" not in content
        assert not re.search(r"987654321\d", content)

    mar_df = load_cleaned_monthly_csv(mar_csv)
    assert len(mar_df) == 1
    assert mar_df.iloc[0]["category"] == "LEAKAGE"
    assert mar_df.iloc[0]["zone_name"] == "ZONE 1"
    assert mar_df.iloc[0]["locality"] == "Freeganj"
    assert mar_df.iloc[0]["status"] == "CLOSED"

    aug_df = load_cleaned_monthly_csv(aug_csv)
    assert len(aug_df) == 1
    assert aug_df.iloc[0]["comp_no"] == "KJ_C4"
    assert aug_df.iloc[0]["zone_name"] == "UNALLOCATED"
    assert aug_df.iloc[0]["locality"] == "Nanakheda"

    tanker_df = pd.read_csv(tanker_mar)
    assert len(tanker_df) == 1
    assert tanker_df.iloc[0]["zone_name"] == "ZONE 4"

    manifest_summary = get_cleaning_manifest_summary(validated_dir=cfg.data_validated_dir)
    assert manifest_summary["available"] is True
    assert manifest_summary["totals"]["category_variants_normalized"] == 2
    assert manifest_summary["totals"]["zone_variants_normalized"] == 2
    assert manifest_summary["totals"]["locality_variants_normalized"] == 2
    assert manifest_summary["totals"]["status_variants_normalized"] == 1


@pytest.mark.integration
def test_cleaned_csvs_feed_pipeline_and_insights(tmp_path: Path) -> None:
    """Verify ingestion produces/consumes cleaned CSVs and insights modules return metrics."""
    cfg = _setup_raw_csvs(tmp_path)
    ingest_all_months(settings=cfg)
    transform_complaints(settings=cfg)
    build_warehouse(settings=cfg)

    assert (cfg.data_validated_dir / "cleaned_KJSL_complaints_2026_03.csv").is_file()
    assert (cfg.data_validated_dir / "cleaned_KJSL_complaints_2026_08.csv").is_file()
    assert (cfg.data_validated_dir / "cleaning_manifest.csv").is_file()

    hotspots = get_zone_category_hotspots(db_path=cfg.duckdb_path)
    assert not hotspots.empty
    assert int(hotspots["total_complaints"].sum()) == 2

    localities = get_locality_hotspots(db_path=cfg.duckdb_path)
    assert set(localities["locality"]) == {"Freeganj", "Nanakheda"}

    windows = get_time_window_insights(db_path=cfg.duckdb_path)
    assert len(windows["registration_windows"]) == 2
    assert len(windows["day_of_week_breakdown"]) >= 1

    channels = get_channel_efficiency_insights(db_path=cfg.duckdb_path)
    assert not channels.empty

    policy_season = get_policy_and_seasonal_insights(db_path=cfg.duckdb_path)
    assert len(policy_season["sla_regime_comparison"]) == 2
    assert len(policy_season["seasonal_comparison"]) == 2

    exec_insights = generate_executive_insights(
        db_path=cfg.duckdb_path, validated_dir=cfg.data_validated_dir
    )
    assert len(exec_insights["highlights"]) >= 3
    assert exec_insights["cleaning_manifest_totals"]["cleaned_rows"] == 2
