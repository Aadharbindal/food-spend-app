"""What the running app holds for its requests (the lifespan in ``create_app`` stores it on
``app.state``): the pool, the settings, the invoice store, the deletion ledger, the Auth admin
client and the upload's limits.

Spec 7.9 names ``app.api.dependencies`` as the home of ``pool_of``. It lives here instead:
``dependencies`` imports ``app.api.auth``, and ``auth`` needs ``pool_of``, so that would be an
import cycle. This module imports nothing from the other ``app.api`` modules that need it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import cast

import anyio
from fastapi import Request

from app.api.admission import AdmissionGate
from app.api.auth_failures import AuthFailures
from app.config import Settings
from app.config.clock import Clock
from app.config.logging import request_id_var
from app.db.pool import Pool
from app.identity import AuthAdminClient, TxtLookup
from app.storage import DeletionLedger, InvoiceStore

__all__ = [
    "RequestContext",
    "auth_admin_of",
    "auth_failures_of",
    "clock_of",
    "deletion_ledger_of",
    "invoice_store_of",
    "pool_of",
    "settings_of",
    "txt_lookup_of",
]


def pool_of(request: Request) -> Pool:
    """The pool of the running app (the lifespan in ``create_app`` stores it)."""
    return cast(Pool, request.app.state.pool)


def settings_of(request: Request) -> Settings:
    """The settings the running app was created with (``create_app`` stores them)."""
    return cast(Settings, request.app.state.settings)


def clock_of(request: Request) -> Clock:
    """The running app's time source (``create_app`` stores it; tests freeze it)."""
    return cast(Clock, request.app.state.clock)


def auth_failures_of(request: Request) -> AuthFailures:
    """The running app's count of refused tokens (``create_app`` stores it)."""
    return cast(AuthFailures, request.app.state.auth_failures)


def invoice_store_of(request: Request) -> InvoiceStore:
    """The running app's invoice store (the lifespan in ``create_app`` opens it)."""
    return cast(InvoiceStore, request.app.state.invoice_store)


def deletion_ledger_of(request: Request) -> DeletionLedger:
    """The running app's deletion ledger (the lifespan in ``create_app`` opens it)."""
    return cast(DeletionLedger, request.app.state.deletion_ledger)


def auth_admin_of(request: Request) -> AuthAdminClient:
    """The running app's Auth admin client (the lifespan in ``create_app`` opens it)."""
    return cast(AuthAdminClient, request.app.state.auth_admin)


def txt_lookup_of(request: Request) -> TxtLookup:
    """How the running app asks the DNS for a sender's key (``create_app`` stores it)."""
    return cast(TxtLookup, request.app.state.txt_lookup)


@dataclass(frozen=True)
class RequestContext:
    """What a long route (the upload) uses from the running app, taken from the request once."""

    pool: Pool
    store: InvoiceStore
    auth_admin: AuthAdminClient
    settings: Settings
    clock: Clock
    # Parse slots; its waiters are the parse queue (created in the app lifespan).
    parse_limiter: anyio.CapacityLimiter
    # Bounds the uploads between admission and answer, so the parse queue too (lifespan).
    admission: AdmissionGate
    request_id: str

    @classmethod
    def of(cls, request: Request) -> RequestContext:
        state = request.app.state
        return cls(
            pool=pool_of(request),
            store=invoice_store_of(request),
            auth_admin=auth_admin_of(request),
            settings=settings_of(request),
            clock=clock_of(request),
            parse_limiter=cast(anyio.CapacityLimiter, state.parse_limiter),
            admission=cast(AdmissionGate, state.upload_gate),
            request_id=request_id_var.get(),
        )
