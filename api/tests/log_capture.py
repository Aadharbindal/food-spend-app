"""`captured_logs()`: everything logged inside a block, as text, for the log-privacy tests of
the API (`tests/api/test_log_privacy.py`) and of the jobs (`tests/jobs`)."""

from __future__ import annotations

import io
import logging
from collections.abc import Iterator
from contextlib import contextmanager

from app.config.logging import build_log_handler

# Libraries that log request URLs, headers or SQL when asked to: all held at DEBUG, so a leak
# at any level shows up here even though production keeps them quiet.
CHATTY_LIBRARIES = ("httpx", "httpcore", "uvicorn", "psycopg", "psycopg.pool")


@contextmanager
def captured_logs() -> Iterator[io.StringIO]:
    """Everything logged inside the block, as text: the ``app`` loggers as production formats
    and redacts them, and every other logger raw (at the root, with any traceback)."""
    stream = io.StringIO()
    app_handler = build_log_handler(stream)
    root_handler = logging.StreamHandler(stream)
    root_handler.setFormatter(logging.Formatter("%(name)s %(levelname)s %(message)s"))
    root, app_logger = logging.getLogger(), logging.getLogger("app")
    chatty = [logging.getLogger(name) for name in CHATTY_LIBRARIES]
    levels = [(logger, logger.level) for logger in (root, app_logger, *chatty)]
    root.addHandler(root_handler)
    app_logger.addHandler(app_handler)
    for logger in (root, app_logger, *chatty):
        logger.setLevel(logging.DEBUG)
    try:
        yield stream
    finally:
        root.removeHandler(root_handler)
        app_logger.removeHandler(app_handler)
        for logger, level in levels:
            logger.setLevel(level)
