"""The application factory.

Run locally with ``uv run uvicorn app.api.app:create_app --factory``.
"""

from __future__ import annotations

from importlib.metadata import version

from fastapi import FastAPI

from app.api.errors import install_error_handlers
from app.api.logging import configure_logging
from app.api.middleware import RequestContextMiddleware
from app.api.routers import build_v1_router
from app.api.settings import Settings, get_settings

__all__ = ["create_app"]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Builds the app. Without ``settings`` they are loaded from the environment, and a missing
    or malformed secret stops startup here."""
    settings = settings if settings is not None else get_settings()
    configure_logging()
    app = FastAPI(title="Food Spend API", version=version("food-spend-api"))
    app.state.settings = settings
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(build_v1_router())
    return app
