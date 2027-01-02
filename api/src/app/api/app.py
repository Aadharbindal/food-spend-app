"""The application factory.

Run locally with ``uv run uvicorn app.api.app:create_app --factory --no-access-log``. The app
writes its own redacted line per request, so uvicorn's access log (raw paths and client
addresses) stays off.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from importlib.metadata import version

import anyio
from fastapi import FastAPI

from app.api.auth import JwksVerifier, jwks_url_for
from app.api.auth_failures import AuthFailures
from app.api.errors import install_error_handlers
from app.api.middleware import RequestContextMiddleware
from app.api.routers import build_v1_router
from app.api.upload import new_upload_gate
from app.config import Settings, get_settings
from app.config.clock import Clock, utc_now
from app.config.logging import configure_logging
from app.db.pool import open_pool
from app.identity import lookup_txt, open_auth_admin
from app.storage import open_deletion_ledger, open_invoice_store

__all__ = ["create_app"]


def create_app(settings: Settings | None = None, *, clock: Clock = utc_now) -> FastAPI:
    """Builds the app. Without ``settings`` they are loaded from the environment, and a missing
    or malformed secret stops startup here. ``clock`` is the time source (tests freeze it)."""
    settings = settings if settings is not None else get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        # The database pool and the Storage and Auth admin clients live as long as the app:
        # requests take connections from the pool and share the clients' HTTP connections.
        with (
            open_pool(settings) as pool,
            open_invoice_store(settings) as invoice_store,
            open_deletion_ledger(settings) as deletion_ledger,
            open_auth_admin(settings) as auth_admin,
        ):
            app.state.pool = pool
            app.state.invoice_store = invoice_store
            app.state.deletion_ledger = deletion_ledger
            app.state.auth_admin = auth_admin
            # At most this many sandboxed parses run at once; further uploads wait for a slot
            # without holding a thread. Made here, on the event loop that serves the requests.
            app.state.parse_limiter = anyio.CapacityLimiter(settings.max_concurrent_parses)
            # Uploads past the parse slots and the queue are refused before they claim a row.
            app.state.upload_gate = new_upload_gate(settings)
            yield

    # FastAPI's default paths, or None to not serve them; `.openapi()` renders the schema anyway.
    docs = settings.expose_api_docs
    app = FastAPI(
        title="Food Spend API",
        version=version("food-spend-api"),
        lifespan=lifespan,
        docs_url="/docs" if docs else None,
        redoc_url="/redoc" if docs else None,
        openapi_url="/openapi.json" if docs else None,
    )
    app.state.settings = settings
    app.state.clock = clock
    app.state.txt_lookup = lookup_txt
    app.state.auth_failures = AuthFailures(clock)
    # Fetches the JWKS lazily, on the first authenticated request.
    app.state.jwks_verifier = JwksVerifier(
        jwks_url_for(str(settings.supabase_url)), settings.jwt_issuer, clock
    )
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware)
    app.include_router(build_v1_router())
    return app
