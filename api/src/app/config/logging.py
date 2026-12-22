"""Structured JSON logs that carry the request ID and never carry personal data or credentials.

Every log line is one JSON object. ``RedactingFilter`` masks emails, Indian mobile numbers,
JWTs, Supabase secret keys and bearer tokens in the message and in the ``fields`` extra, and
drops exception text (an exception message can quote user data). ``JsonFormatter`` adds the
request ID from ``request_id_var``, which the API's request middleware sets for a request and
the job runner (``app.jobs``) sets for a run.

Log extra values as ``logger.info("...", extra={"fields": {...}})``; they become top-level keys.
For an error, log ``error_fields(error)`` (and ``stack_summary(error)`` where the location
helps): never the exception's text.

It lives in ``app.config`` so the API and the jobs share one logger setup.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import TextIO, cast

__all__ = [
    "JsonFormatter",
    "RedactingFilter",
    "build_log_handler",
    "configure_logging",
    "error_fields",
    "redact",
    "redact_value",
    "request_id_var",
    "stack_summary",
]

NO_REQUEST = "-"
# Libraries whose INFO/DEBUG lines name request URLs (configure_logging holds them at WARNING).
QUIET_LIBRARIES = ("httpx", "httpcore")
request_id_var: ContextVar[str] = ContextVar("request_id", default=NO_REQUEST)

# Applied in order: whole credentials first, so a later pattern cannot leave half a token.
REDACTIONS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bbearer\s+\S+", re.IGNORECASE), "Bearer [redacted]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-.]+"), "[jwt]"),
    (re.compile(r"sb_secret_[A-Za-z0-9_\-]+"), "[secret]"),
    (re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}"), "[email]"),
    # Indian mobile: optional +91 / 91 / 0 prefix, 10 digits starting 6-9, optional space or
    # hyphen after the fifth digit. Not inside a longer run of digits.
    (re.compile(r"(?<!\d)(?:\+?91[\s\-]?|0)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)"), "[phone]"),
]


def redact(text: str) -> str:
    for pattern, replacement in REDACTIONS:
        text = pattern.sub(replacement, text)
    return text


def redact_value(value: object) -> object:
    """``redact`` applied to every string inside ``value``, through nested lists, tuples and
    dicts (keys too). Other values (numbers, None, ...) are returned unchanged."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, (list, tuple)):
        return [redact_value(item) for item in cast(list[object] | tuple[object, ...], value)]
    if isinstance(value, dict):
        return {
            redact_value(key): redact_value(item)
            for key, item in cast(dict[object, object], value).items()
        }
    return value


def error_fields(error: BaseException) -> dict[str, object]:
    """What may be logged about an error: its class and, from Postgres, its SQLSTATE (None for
    any other error). Never its message, which can quote user data or a failing row."""
    sqlstate: object = getattr(error, "sqlstate", None)
    return {"error_type": type(error).__name__, "sqlstate": sqlstate}


def stack_summary(error: BaseException) -> list[str]:
    """Where the error happened (file name, line, function), without the exception's message.

    File names only: full paths would add the deployment's directory layout to every log line.
    """
    return [
        f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
        for frame in traceback.extract_tb(error.__traceback__)
    ]


class RedactingFilter(logging.Filter):
    """Masks sensitive values in place. Attach it to every handler that writes app logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = None
        fields = getattr(record, "fields", None)
        if fields is not None:
            record.fields = redact_value(fields)
        # Exception messages and stack text can quote user data; callers log the type instead.
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
        return True


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, object] = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        # Extra fields follow, and cannot overwrite the standard keys above.
        fields = cast(dict[str, object], getattr(record, "fields", {}))
        line.update({key: value for key, value in fields.items() if key not in line})
        return json.dumps(line, default=str, ensure_ascii=False)


def build_log_handler(stream: TextIO | None = None) -> logging.Handler:
    """A handler that redacts, then writes JSON lines (to stderr unless a stream is given)."""
    handler = logging.StreamHandler(stream if stream is not None else sys.stderr)
    handler.addFilter(RedactingFilter())
    handler.setFormatter(JsonFormatter())
    return handler


def configure_logging() -> None:
    """Sends the ``app`` loggers to stderr as JSON, and keeps the HTTP client libraries at
    WARNING. Safe to call more than once."""
    # httpx logs every request's method and URL at INFO, and Storage URLs carry the user and
    # invoice ids. Their own level holds even if the root logger is set to INFO or DEBUG.
    for library in QUIET_LIBRARIES:
        logging.getLogger(library).setLevel(logging.WARNING)
    logger = logging.getLogger("app")
    if any(isinstance(handler.formatter, JsonFormatter) for handler in logger.handlers):
        return
    logger.addHandler(build_log_handler())
    logger.setLevel(logging.INFO)
    # Our handler already writes these records; the root logger must not repeat them unredacted.
    logger.propagate = False
