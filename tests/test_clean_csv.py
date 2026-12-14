"""Tests for per-file CSV cleaning (`src.validation.clean_csv`) and CLI (`scripts.clean_csvs`)."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest
from src.utils.config import PROJECT_ROOT, Settings, clear_settings_cache
from src.validation.clean_csv import (
    clean_all_csvs,
    clean_monthly_csv,
    clean_targets_csv,
    load_cleaned_monthly_csv,
)


def _make_settings(tmp_path: Path) -> Settings:
    raw_dir = tmp_path / "data" / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    targets = raw_dir / "KJSL_complaints_targets.csv"
    targets.write_text(
        "COMP_TYPE,TIME_ALLOWED_HRS,CLOCK\n Leakage ,24, working \nNO WATER,12,24X7\n",
        encoding="utf-8",
    )
    cfg = Settings(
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
    cfg.ensure_directories()
    return cfg


@pytest.mark.unit
def test_clean_all_csvs_strips_pii_normalizes_and_reconciles(tmp_path: Path) -> None:
    """Verify per-file CSV cleaning strips PII, normalizes fields, shifts Sept TZ, and reconciles."""
    cfg = _make_settings(tmp_path)
    secret_name = "Secret Citizen Name"
    secret_phone = "9876543210"

    pd.DataFrame(
        [
            {
                "COMP_NO": " KJ_VALID_1 ",
                "REG_DT": "10-08-2026 10:00",
                "CLOSE_DT": "10-08-2026 14:00",
                "COMP_TYPE": "Leakage",
                "ZONE": "Z-01",
                "STATUS": "closed",
                "SOURCE": "app",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "freeganj",
                "RESOLVED_DT": "10-08-2026 13:00",
            },
            {
                "COMP_NO": "KJ_TANKER_1",
                "REG_DT": "11-08-2026 09:00",
                "CLOSE_DT": "11-08-2026 11:00",
                "COMP_TYPE": "TANKER REQUEST",
                "ZONE": "ZONE 2",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Nanakheda",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_BILLING_1",
                "REG_DT": "12-08-2026 09:00",
                "CLOSE_DT": "12-08-2026 10:00",
                "COMP_TYPE": "BILLING",
                "ZONE": "ZONE 3",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Dewas Road",
                "RESOLVED_DT": "",
            },
            {
                "COMP_NO": "KJ_TEST_1",
                "REG_DT": "13-08-2026 09:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "TEST",
                "ZONE": "ZONE 1",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(cfg.data_raw_dir / "KJSL_complaints_2026_08.csv", index=False)

    pd.DataFrame(
        [
            # Cross-month duplicate of KJ_VALID_1 -> quarantined
            {
                "COMP_NO": "KJ_VALID_1",
                "REG_DT": "01-09-2026 10:00",
                "CLOSE_DT": "01-09-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "CALL",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            },
            # Valid September complaint -> shifted +05:30 IST
            {
                "COMP_NO": "KJ_SEPT_1",
                "REG_DT": "15-09-2026 10:00",
                "CLOSE_DT": "",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
            # Invalid close on OPEN status -> rejected
            {
                "COMP_NO": "KJ_SEPT_BAD",
                "REG_DT": "16-09-2026 10:00",
                "CLOSE_DT": "16-09-2026 12:00",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "OPEN",
                "SOURCE": "APP",
                "CONSUMER": secret_name,
                "MOBILE": secret_phone,
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "",
            },
        ]
    ).to_csv(cfg.data_raw_dir / "KJSL_complaints_2026_09.csv", index=False)

    summary = clean_all_csvs(settings=cfg, write_rejected=True)
    assert summary["files_cleaned"] == 3
    assert summary["monthly_files_cleaned"] == 2
    assert summary["total_raw_rows"] == 7
    assert summary["total_cleaned_rows"] == 2
    assert summary["total_rejected_rows"] == 5

    manifest_csv = Path(summary["manifest_csv"])
    report_md = Path(summary["report_md"])
    assert manifest_csv.is_file()
    assert report_md.is_file()

    # Targets CSV normalized cleanly
    cleaned_targets = pd.read_csv(cfg.data_validated_dir / "cleaned_KJSL_complaints_targets.csv")
    assert cleaned_targets["COMP_TYPE"].tolist() == ["LEAKAGE", "NO WATER"]
    assert cleaned_targets["CLOCK"].tolist() == ["WORKING", "24X7"]

    # August cleaned & tanker CSVs
    aug_csv = cfg.data_validated_dir / "cleaned_KJSL_complaints_2026_08.csv"
    aug_df = load_cleaned_monthly_csv(aug_csv)
    assert len(aug_df) == 1
    assert aug_df.iloc[0]["comp_no"] == "KJ_VALID_1"
    assert aug_df.iloc[0]["category"] == "LEAKAGE"
    assert aug_df.iloc[0]["zone_name"] == "ZONE 1"
    assert aug_df.iloc[0]["status"] == "CLOSED"
    assert aug_df.iloc[0]["channel_count"] == 1

    aug_tanker = pd.read_csv(cfg.data_validated_dir / "cleaned_tanker_requests_2026-08.csv")
    assert len(aug_tanker) == 1
    assert aug_tanker.iloc[0]["comp_no"] == "KJ_TANKER_1"

    # September cleaned CSV retains only KJ_SEPT_1 with +05:30 IST shift
    sept_csv = cfg.data_validated_dir / "cleaned_KJSL_complaints_2026_09.csv"
    sept_df = load_cleaned_monthly_csv(sept_csv)
    assert len(sept_df) == 1
    assert sept_df.iloc[0]["comp_no"] == "KJ_SEPT_1"
    assert pd.Timestamp(sept_df.iloc[0]["reg_dt"]) == pd.Timestamp("2026-09-15 15:30:00")
    assert bool(sept_df.iloc[0]["is_tz_adjusted"]) is True

    # Verify manifest counts match raw == cleaned + rejected for every monthly row
    manifest_df = pd.read_csv(manifest_csv)
    monthly_manifest = manifest_df[manifest_df["file_kind"] == "monthly_complaints"]
    assert (
        monthly_manifest["raw_rows"]
        == monthly_manifest["cleaned_rows"] + monthly_manifest["rejected_rows"]
    ).all()

    aug_row = monthly_manifest[monthly_manifest["reporting_month"] == "2026-08"].iloc[0]
    assert int(aug_row["category_variants_normalized"]) == 1
    assert int(aug_row["zone_variants_normalized"]) == 1
    assert int(aug_row["locality_variants_normalized"]) == 1
    assert int(aug_row["status_variants_normalized"]) == 1
    assert int(aug_row["tanker_rows"]) == 1
    assert int(aug_row["billing_rows_excluded"]) == 1
    assert int(aug_row["test_rows_removed"]) == 1

    # Verify zero PII across every generated file in data/validated and data/rejected
    for artifact in list(cfg.data_validated_dir.glob("*")) + list(cfg.data_rejected_dir.glob("*")):
        if artifact.is_file() and artifact.suffix in {".csv", ".md"}:
            text = artifact.read_text(encoding="utf-8")
            assert secret_name not in text
            assert secret_phone not in text
            assert "CONSUMER" not in text.splitlines()[0] if artifact.suffix == ".csv" else True
            assert "MOBILE" not in text.splitlines()[0] if artifact.suffix == ".csv" else True


@pytest.mark.unit
def test_clean_monthly_csv_september_tz_shift_and_roundtrip(tmp_path: Path) -> None:
    """Verify September 2026 +05:30 IST shift and typed load_cleaned_monthly_csv round-trip."""
    cfg = _make_settings(tmp_path)
    sept_csv = cfg.data_raw_dir / "KJSL_complaints_2026_09.csv"
    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_SEP_OK",
                "REG_DT": "10-09-2026 10:00",
                "CLOSE_DT": "10-09-2026 12:30",
                "COMP_TYPE": "NO WATER",
                "ZONE": "ZONE 4",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Hidden Person",
                "MOBILE": "9999900000",
                "LOCALITY": "Mahakal",
                "RESOLVED_DT": "10-09-2026 11:00",
            }
        ]
    ).to_csv(sept_csv, index=False)

    res, val_df, rej_df, _ = clean_monthly_csv(sept_csv, settings=cfg)
    assert res.raw_rows == 1
    assert res.cleaned_rows == 1
    assert res.rejected_rows == 0
    assert res.tz_adjusted_rows == 1
    assert len(val_df) == 1
    assert rej_df.empty

    loaded = load_cleaned_monthly_csv(Path(res.cleaned_csv_path))
    assert pd.Timestamp(loaded.iloc[0]["reg_dt"]) == pd.Timestamp("2026-09-10 15:30:00")
    assert pd.Timestamp(loaded.iloc[0]["close_dt"]) == pd.Timestamp("2026-09-10 18:00:00")
    assert pd.Timestamp(loaded.iloc[0]["resolved_dt"]) == pd.Timestamp("2026-09-10 16:30:00")
    assert bool(loaded.iloc[0]["is_tz_adjusted"]) is True
    assert bool(loaded.iloc[0]["has_resolved_before_reg_anomaly"]) is False


@pytest.mark.unit
def test_clean_targets_and_cli_script(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify `scripts/clean_csvs.py` CLI runs cleanly with an explicit --env-file."""
    from scripts.clean_csvs import main as clean_cli_main

    cfg = _make_settings(tmp_path)
    pd.DataFrame(
        [
            {
                "COMP_NO": "KJ_CLI_1",
                "REG_DT": "05-01-2026 10:00",
                "CLOSE_DT": "05-01-2026 12:00",
                "COMP_TYPE": "LEAKAGE",
                "ZONE": "ZONE 1",
                "STATUS": "CLOSED",
                "SOURCE": "APP",
                "CONSUMER": "Hidden",
                "MOBILE": "9000000000",
                "LOCALITY": "Freeganj",
                "RESOLVED_DT": "",
            }
        ]
    ).to_csv(cfg.data_raw_dir / "KJSL_complaints_2026_01.csv", index=False)

    env_file = tmp_path / "clean.env"
    env_file.write_text("", encoding="utf-8")
    monkeypatch.setenv("DATA_RAW_DIR", str(cfg.data_raw_dir))
    monkeypatch.setenv("DATA_STAGING_DIR", str(cfg.data_staging_dir))
    monkeypatch.setenv("DATA_VALIDATED_DIR", str(cfg.data_validated_dir))
    monkeypatch.setenv("DATA_REJECTED_DIR", str(cfg.data_rejected_dir))
    monkeypatch.setenv("DATA_PROCESSED_DIR", str(cfg.data_processed_dir))
    monkeypatch.setenv("PARQUET_DIR", str(cfg.parquet_dir))
    monkeypatch.setenv("TARGETS_FILE", str(cfg.targets_file))
    monkeypatch.setenv("LOG_DIR", str(cfg.log_dir))
    monkeypatch.setenv("APP_LOG_FILE", str(cfg.app_log_file))
    monkeypatch.setenv("INGESTION_LOG_DIR", str(cfg.ingestion_log_dir))
    monkeypatch.setenv("REPORTS_DIR", str(cfg.reports_dir))
    monkeypatch.setenv("SNAPSHOTS_DIR", str(cfg.snapshots_dir))

    clear_settings_cache()
    try:
        rc = clean_cli_main(["--env-file", str(env_file)])
        captured = capsys.readouterr()
        assert rc == 0
        assert "Cleaned 2 CSV file(s) (1 monthly registers): raw=1, cleaned=1, rejected=0." in (
            captured.out
        )
        assert (cfg.data_validated_dir / "cleaning_manifest.csv").is_file()
        assert (cfg.data_validated_dir / "cleaning_report.md").is_file()
        targets_res = clean_targets_csv(cfg.targets_file, settings=cfg)
        assert targets_res.cleaned_rows == 2
    finally:
        clear_settings_cache()


@pytest.mark.integration
def test_clean_real_november_csv_reconciles_without_pii(tmp_path: Path) -> None:
    """Verify cleaning a real monthly KJSL CSV (`2025-11`) matches exact pipeline counts."""
    nov_csv = PROJECT_ROOT / "data" / "raw" / "KJSL_complaints_2025_11.csv"
    if not nov_csv.is_file():
        pytest.skip("KJSL_complaints_2025_11.csv not present in data/raw.")

    cfg = _make_settings(tmp_path)
    res, val_df, rej_df, _ = clean_monthly_csv(nov_csv, settings=cfg)
    assert (res.raw_rows, res.cleaned_rows, res.rejected_rows, res.tanker_rows) == (
        2101,
        1751,
        350,
        85,
    )
    assert len(val_df) == 1751
    assert len(rej_df) == 350
    cleaned_header = Path(res.cleaned_csv_path).read_text(encoding="utf-8").splitlines()[0]
    assert "CONSUMER" not in cleaned_header
    assert "MOBILE" not in cleaned_header
