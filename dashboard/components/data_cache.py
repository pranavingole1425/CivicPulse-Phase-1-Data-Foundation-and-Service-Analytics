"""Mtime-aware Streamlit query and artifact caching for CivicPulse dashboard."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

import streamlit as st
from src.database.connection import duckdb_connection

T = TypeVar("T")


def _db_version_token(db_path: Path) -> tuple[str, int]:
    """Return `(resolved_path, mtime_ns)` so caches invalidate automatically on rebuild."""
    resolved = Path(db_path).resolve()
    try:
        mtime_ns = resolved.stat().st_mtime_ns
    except OSError:
        mtime_ns = -1
    return str(resolved), mtime_ns


def _freeze_value(value: Any) -> Any:
    """Convert mutable filter containers into hashable tuples for cache keys."""
    if isinstance(value, list):
        return tuple(_freeze_value(v) for v in value)
    if isinstance(value, dict):
        return tuple(sorted((k, _freeze_value(v)) for k, v in value.items()))
    if isinstance(value, Path):
        return str(value)
    return value


@st.cache_data(ttl=300, show_spinner=False, max_entries=512)
def _cached_analytics_dispatch(
    func_key: str,
    _func: Callable[..., Any],
    db_key: tuple[str, int],
    frozen_kwargs: tuple[tuple[str, Any], ...],
) -> Any:
    del func_key  # Included strictly in cache hash key
    kwargs = {k: (list(v) if isinstance(v, tuple) else v) for k, v in frozen_kwargs}
    return _func(db_path=Path(db_key[0]), **kwargs)


def run_cached_query(
    func: Callable[..., T],
    db_path: Path,
    **kwargs: Any,
) -> T:
    """Execute a read-only `src.analytics` / `src.reporting` function with mtime caching."""
    db_key = _db_version_token(db_path)
    if db_key[1] < 0:
        return func(db_path=db_path, **kwargs)
    func_key = f"{func.__module__}.{func.__qualname__}"
    frozen = tuple(sorted((k, _freeze_value(v)) for k, v in kwargs.items()))
    return _cached_analytics_dispatch(func_key, func, db_key, frozen)


@st.cache_data(ttl=300, show_spinner=False, max_entries=32)
def _cached_warehouse_check(db_key: tuple[str, int]) -> tuple[bool, str]:
    db_path = Path(db_key[0])
    try:
        with duckdb_connection(db_path=db_path, read_only=True) as conn:
            row = conn.execute("SELECT COUNT(*) FROM fact_complaints").fetchone()
            count = int(row[0] or 0) if row else 0
            if count == 0:
                return (
                    False,
                    "Warehouse table `fact_complaints` is empty. Run `python run_pipeline.py --all`.",
                )
    except Exception as exc:
        return False, f"Warehouse inspection failed: {exc}"
    return True, ""


def check_warehouse_ready_cached(db_path: Path) -> tuple[bool, str]:
    """Verify DuckDB file existence and non-empty `fact_complaints`, cached by DB mtime."""
    if not db_path.is_file():
        return (
            False,
            f"DuckDB warehouse not found at `{db_path}`. Run `python run_pipeline.py --all` first.",
        )
    return _cached_warehouse_check(_db_version_token(db_path))


@st.cache_data(ttl=300, show_spinner=False, max_entries=128)
def _cached_export_bundle_bytes(
    kind: str,
    key_str: str,
    db_key: tuple[str, int],
    reports_dir_str: str,
    _exporter: Callable[[], dict[str, Path]],
) -> dict[str, tuple[str, bytes]]:
    del kind, key_str, db_key, reports_dir_str
    bundle = _exporter()
    return {k: (p.name, p.read_bytes()) for k, p in bundle.items()}


def get_cached_bundle_bytes(
    kind: str,
    key_str: str,
    db_path: Path,
    reports_dir: Path,
    exporter: Callable[[], dict[str, Path]],
) -> dict[str, tuple[str, bytes]]:
    """Cache generated CSV/XLSX/PDF report bundle payloads keyed by DB mtime."""
    return _cached_export_bundle_bytes(
        kind,
        key_str,
        _db_version_token(db_path),
        str(reports_dir.resolve()),
        exporter,
    )
