"""DuckDB connection management utilities for CivicPulse.

Centralizes database path resolution, existence checks, connection opening,
safe closing, and basic health verification. Final warehouse schemas (fact,
dimension, and daily tables) belong to the database design milestone and are
intentionally not created here.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import duckdb

from src.utils.config import get_settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


class DatabaseConnectionError(RuntimeError):
    """Raised when CivicPulse cannot establish or verify a DuckDB connection."""


def resolve_database_path(db_path: Path | str | None = None) -> Path:
    """Resolve the target DuckDB file path from an explicit path or Settings."""
    if db_path is not None:
        return Path(db_path).resolve()
    return get_settings().duckdb_path


def database_exists(db_path: Path | str | None = None) -> bool:
    """Return True if the DuckDB database file already exists on disk."""
    target = resolve_database_path(db_path)
    return target.is_file()


def get_connection(
    db_path: Path | str | None = None,
    read_only: bool = False,
) -> duckdb.DuckDBPyConnection:
    """Open and return a DuckDB connection.

    Args:
        db_path: Optional path to the DuckDB file (or `:memory:`). Defaults to
            `DUCKDB_PATH` from configuration.
        read_only: Open in read-only mode. Fails if the database file does not exist.

    Raises:
        DatabaseConnectionError: If the database is missing in read-only mode or
            DuckDB fails to open a connection.
    """
    is_memory = isinstance(db_path, str) and db_path.strip() == ":memory:"
    if is_memory:
        try:
            logger.debug("Opening in-memory DuckDB connection.")
            return duckdb.connect(database=":memory:", read_only=read_only)
        except duckdb.Error as exc:
            raise DatabaseConnectionError(f"Failed to connect to in-memory DuckDB: {exc}") from exc

    target = resolve_database_path(db_path)
    if read_only and not target.is_file():
        raise DatabaseConnectionError(
            f"Cannot open read-only DuckDB connection; database file not found at '{target}'."
        )

    try:
        if not read_only:
            target.parent.mkdir(parents=True, exist_ok=True)
        logger.debug("Connecting to DuckDB at '%s' (read_only=%s).", target, read_only)
        return duckdb.connect(database=str(target), read_only=read_only)
    except duckdb.Error as exc:
        logger.error("DuckDB connection error at '%s': %s", target, exc)
        raise DatabaseConnectionError(f"Failed to connect to DuckDB at '{target}': {exc}") from exc


def close_connection(conn: duckdb.DuckDBPyConnection | None) -> None:
    """Safely close a DuckDB connection if it is open."""
    if conn is None:
        return
    try:
        conn.close()
        logger.debug("Closed DuckDB connection.")
    except duckdb.Error as exc:
        logger.warning("Error while closing DuckDB connection: %s", exc)


@contextmanager
def duckdb_connection(
    db_path: Path | str | None = None,
    read_only: bool = False,
) -> Iterator[duckdb.DuckDBPyConnection]:
    """Context manager that opens a DuckDB connection and guarantees closure."""
    conn = get_connection(db_path=db_path, read_only=read_only)
    try:
        yield conn
    finally:
        close_connection(conn)


def check_database_health(db_path: Path | str | None = None) -> dict[str, Any]:
    """Verify DuckDB connectivity by running a minimal SQL health query.

    Returns a dictionary containing connection status, database path, existence
    flag prior to/after connection, and the DuckDB engine version.
    """
    target = resolve_database_path(db_path)
    existed_before = target.is_file()

    with duckdb_connection(db_path=target, read_only=False) as conn:
        row = conn.execute("SELECT 1 AS ok, version() AS duckdb_version").fetchone()
        if row is None or row[0] != 1:
            raise DatabaseConnectionError("DuckDB health query returned an unexpected result.")

        return {
            "status": "ok",
            "database_path": str(target),
            "existed_before_check": existed_before,
            "exists_after_check": target.is_file(),
            "duckdb_version": row[1],
        }
