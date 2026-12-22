"""Shared fixtures for the API tests: placeholder settings and an app on them. The upload and
deletion fixtures the job tests share too (`parse_stub`, `cached_parse`, `parsed_upload`,
`fail_after`) are in `tests/conftest.py`."""

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.app import create_app
from app.config import Settings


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
