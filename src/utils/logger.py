"""Reusable logging utility for CivicPulse.

Provides separated logging channels for:
1. Application diagnostic logs (`get_logger`): general module diagnostics, DB checks,
   validation/analytics/dashboard runtime events written to console and `APP_LOG_FILE`.
2. Ingestion run logs (`get_ingestion_logger`): isolated per-run logs under
   `INGESTION_LOG_DIR` for batch CSV ingestion auditing.

IMPORTANT: Never log personal consumer information (consumer names, mobile numbers,
addresses, or account numbers). A defensive PII redaction filter is attached to all
handlers as an additional safeguard.
"""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.utils.config import get_settings

_LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)s | %(module)s:%(funcName)s:%(lineno)d | %(message)s"
)
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

_EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_PATTERN = re.compile(r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}(?!\d)")


class PIIRedactingFilter(logging.Filter):
    """Redact common PII patterns (phone numbers, email addresses) from log messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        """Sanitize formatted message text before emission."""
        if isinstance(record.msg, str):
            sanitized = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", record.msg)
            sanitized = _PHONE_PATTERN.sub("[REDACTED_PHONE]", sanitized)
            record.msg = sanitized
        if record.args:
            try:
                formatted = record.getMessage()
                sanitized_full = _EMAIL_PATTERN.sub("[REDACTED_EMAIL]", formatted)
                sanitized_full = _PHONE_PATTERN.sub("[REDACTED_PHONE]", sanitized_full)
                if sanitized_full != formatted:
                    record.msg = sanitized_full
                    record.args = ()
            except (TypeError, ValueError):
                pass
        return True


def _resolve_level(level: str | int | None) -> int:
    """Convert a string or int log level into a standard `logging` integer level."""
    if level is None:
        level = get_settings().log_level
    if isinstance(level, int):
        return level
    numeric = logging.getLevelName(level.strip().upper())
    if isinstance(numeric, int):
        return numeric
    raise ValueError(f"Unsupported log level: {level!r}")


def _build_formatter() -> logging.Formatter:
    """Create the standardized CivicPulse log formatter."""
    return logging.Formatter(fmt=_LOG_FORMAT, datefmt=_DATE_FORMAT)


def get_logger(
    name: str,
    level: str | int | None = None,
    log_file: Path | str | None = None,
    enable_file_handler: bool = True,
) -> logging.Logger:
    """Return a configured application diagnostic logger.

    Supports DEBUG, INFO, WARNING, and ERROR levels with timestamps and module
    context. Prevents duplicate handler registration on repeated calls.
    """
    logger = logging.getLogger(name)
    resolved_level = _resolve_level(level)
    logger.setLevel(resolved_level)
    logger.propagate = False

    if any(getattr(handler, "_civicpulse_handler", False) for handler in logger.handlers):
        return logger

    formatter = _build_formatter()
    pii_filter = PIIRedactingFilter()

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(resolved_level)
    stream_handler.setFormatter(formatter)
    stream_handler.addFilter(pii_filter)
    stream_handler._civicpulse_handler = True
    logger.addHandler(stream_handler)

    if enable_file_handler:
        target_file = Path(log_file) if log_file is not None else get_settings().app_log_file
        target_file.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            filename=target_file,
            maxBytes=5 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        file_handler.setLevel(resolved_level)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(pii_filter)
        file_handler._civicpulse_handler = True
        logger.addHandler(file_handler)

    return logger


def get_ingestion_logger(
    run_id: str,
    level: str | int | None = None,
    log_dir: Path | str | None = None,
) -> logging.Logger:
    """Return an isolated logger for a specific CSV ingestion run.

    Writes to `<INGESTION_LOG_DIR>/ingestion_<run_id>.log` so ingestion audit
    trails remain conceptually and physically separate from application diagnostics.
    """
    safe_run_id = re.sub(r"[^A-Za-z0-9_-]", "_", run_id.strip()) or "default"
    target_dir = Path(log_dir) if log_dir is not None else get_settings().ingestion_log_dir
    target_file = target_dir / f"ingestion_{safe_run_id}.log"

    return get_logger(
        name=f"civicpulse.ingestion.{safe_run_id}",
        level=level,
        log_file=target_file,
        enable_file_handler=True,
    )
