"""Shared fixtures for the API tests: placeholder settings, an app, a log capture and the
upload's parse stub."""

import io
import logging
from collections.abc import Callable, Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import upload as flow
from app.api.app import create_app
from app.api.logging import build_log_handler
from app.config import Settings
from app.parsers.pipeline import ParseOutcome


@pytest.fixture
def settings() -> Settings:
    """Placeholder settings that require app version 1.0.0."""
    return Settings.placeholder().model_copy(update={"min_app_version": "1.0.0"})


@pytest.fixture
def app(settings: Settings) -> FastAPI:
    return create_app(settings)


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app)


@pytest.fixture
def log_output() -> Iterator[io.StringIO]:
    """Everything the ``app`` loggers write, formatted and redacted as in production."""
    stream = io.StringIO()
    handler = build_log_handler(stream)
    logger = logging.getLogger("app")
    logger.addHandler(handler)
    try:
        yield stream
    finally:
        logger.removeHandler(handler)


@pytest.fixture
def parse_stub(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[Callable[[bytes], ParseOutcome]], None]:
    """`parse_stub(fn)`: the upload parses with `fn` instead of the sandbox (fault injection)."""

    def install(fn: Callable[[bytes], ParseOutcome]) -> None:
        monkeypatch.setattr(flow, "parse_pdf_sandboxed", fn)

    return install
