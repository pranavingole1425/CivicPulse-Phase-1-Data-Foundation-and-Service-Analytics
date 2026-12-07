"""DuckDB database health-check script for CivicPulse.

Verifies that Python can resolve configuration, connect to DuckDB, and execute
a basic SQL query (`SELECT 1`).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Ensure repository root is importable when invoked directly as `python scripts/check_database.py`
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.database.connection import DatabaseConnectionError, check_database_health  # noqa: E402
from src.utils.logger import get_logger  # noqa: E402

logger = get_logger("civicpulse.scripts.check_database")


def main() -> int:
    """Run the DuckDB connectivity check and return a process exit code."""
    parser = argparse.ArgumentParser(description="Verify CivicPulse DuckDB connectivity.")
    parser.add_argument(
        "--db-path",
        type=str,
        default=None,
        help="Optional override path to the DuckDB file (defaults to DUCKDB_PATH).",
    )
    args = parser.parse_args()

    try:
        result = check_database_health(db_path=args.db_path)
    except DatabaseConnectionError as exc:
        logger.error("DuckDB health check failed: %s", exc)
        print(f"[ERROR] DuckDB health check failed: {exc}", file=sys.stderr)
        return 1

    logger.info(
        "DuckDB health check passed (version=%s, path=%s).",
        result["duckdb_version"],
        result["database_path"],
    )
    print(
        f"[OK] DuckDB connected successfully | "
        f"version={result['duckdb_version']} | "
        f"path={result['database_path']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
