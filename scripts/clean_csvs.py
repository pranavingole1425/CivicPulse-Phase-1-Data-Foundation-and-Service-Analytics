"""CLI utility to clean every raw CSV file separately into `data/validated/`.

Usage:
    python scripts/clean_csvs.py
    python scripts/clean_csvs.py --env-file .env
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.utils.config import load_settings  # noqa: E402
from src.validation.clean_csv import clean_all_csvs  # noqa: E402


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for per-CSV cleaning."""
    parser = argparse.ArgumentParser(
        description="Clean every raw KJSL CSV file separately into data/validated/."
    )
    parser.add_argument(
        "--env-file",
        type=str,
        default=None,
        help="Optional path to a .env file.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run per-CSV cleaning across all raw CSV files and print a summary."""
    args = parse_args(argv)
    settings = load_settings(env_file=args.env_file) if args.env_file else load_settings()
    summary = clean_all_csvs(settings=settings, write_rejected=True)
    print(
        f"Cleaned {summary['files_cleaned']} CSV file(s) "
        f"({summary['monthly_files_cleaned']} monthly registers): "
        f"raw={summary['total_raw_rows']}, "
        f"cleaned={summary['total_cleaned_rows']}, "
        f"rejected={summary['total_rejected_rows']}.\n"
        f"Manifest: {summary['manifest_csv']}\n"
        f"Report:   {summary['report_md']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
