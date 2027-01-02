"""Orders by email.

- ``GET /v1/inbound-address``: whether orders by email are set up here, and how the caller's address
  is doing. Never the address: only its hash is stored.
  Rate bucket ``inbound_state`` (600 per user per hour).
- ``POST /v1/inbound-address``: a new address, shown this once; the one before stops working.
- ``DELETE /v1/inbound-address``: no more orders by email.
  Rate bucket ``inbound_address`` (10 per user per hour) for the two that change it; each is a
  security event.
- ``POST /v1/inbound-email``: an email, from the receiving service and nobody else (the flow is in
  ``app.api.inbound_mail``). Not part of the app's API, so neither in its schema nor behind its
  version gate.
"""

from __future__ import annotations

from datetime import datetime
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field

from app.api.auth import current_caller
from app.api.consent import require_consent
from app.api.dependencies import enforce_rate_limit, get_conn, no_store
from app.api.errors import ApiErrorCode, error_for, error_responses
from app.api.inbound_mail import address_of, new_word, require_mail_service, take_mail
from app.api.state import clock_of, settings_of, txt_lookup_of
from app.config import InboundEmailSettings
from app.config.logging import request_id_var
from app.db.inbound_addresses import read_address, remove_address, replace_address
from app.db.pool import Conn, read_committed_transaction
from app.db.security_events import record_security_event
from app.identity import Caller, subject_hash

__all__ = ["ADDRESS_MADE_EVENT", "ADDRESS_REMOVED_EVENT", "router", "service_router"]

ADDRESS_MADE_EVENT = "inbound_address_made"
ADDRESS_REMOVED_EVENT = "inbound_address_removed"

router = APIRouter(tags=["inbound"])
# Its own router: outside the app version gate (``app.api.routers``).
service_router = APIRouter(include_in_schema=False)


class InboundAddressOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    available: bool = Field(description="Whether orders by email are set up on this server.")
    created_at: datetime | None = Field(description="When the address was made; null: none.")
    last_order_at: datetime | None = Field(description="When an order email last came in.")
    confirm_url: str | None = Field(
        description="Gmail's link that lets it forward to the address, while it is new."
    )


class NewInboundAddressOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(description="The new address. It is not stored and never shown again.")
    created_at: datetime = Field(
        description="When it was made. A phone compares it to see if its address still counts."
    )


_ERRORS = error_responses(
    ApiErrorCode.UNAUTHORIZED, ApiErrorCode.CONSENT_REQUIRED, ApiErrorCode.RATE_LIMITED
)
_CHANGE_GUARDS = [Depends(enforce_rate_limit("inbound_address")), Depends(require_consent)]


def _require_available(request: Request) -> InboundEmailSettings:
    settings = settings_of(request).inbound_email
    if settings is None:
        raise error_for(ApiErrorCode.NOT_FOUND)
    return settings


@router.get(
    "/inbound-address",
    dependencies=[
        Depends(enforce_rate_limit("inbound_state")),
        Depends(require_consent),
        Depends(no_store),
    ],
    responses=_ERRORS,
)
def get_inbound_address(
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    conn: Annotated[Conn, Depends(get_conn)],
) -> InboundAddressOut:
    """How the caller's address for order emails is doing."""
    found = read_address(conn, caller.user_id, clock_of(request)())
    return InboundAddressOut(
        available=settings_of(request).inbound_email is not None,
        created_at=found and found.created_at,
        last_order_at=found and found.last_order_at,
        confirm_url=found and found.confirm_url,
    )


@router.post(
    "/inbound-address",
    status_code=HTTPStatus.CREATED,
    dependencies=[*_CHANGE_GUARDS, Depends(no_store)],
    responses=_ERRORS | error_responses(ApiErrorCode.NOT_FOUND),
)
def make_inbound_address(
    request: Request,
    settings: Annotated[InboundEmailSettings, Depends(_require_available)],
    caller: Annotated[Caller, Depends(current_caller)],
    conn: Annotated[Conn, Depends(get_conn)],
) -> NewInboundAddressOut:
    """Makes a new address for the caller's order emails. The one before stops working."""
    word, now = new_word(), clock_of(request)()
    with read_committed_transaction(conn):
        replace_address(conn, caller.user_id, word, now)
        _record(request, conn, caller, ADDRESS_MADE_EVENT)
    return NewInboundAddressOut(address=address_of(settings, word), created_at=now)


@router.delete(
    "/inbound-address",
    status_code=HTTPStatus.NO_CONTENT,
    dependencies=_CHANGE_GUARDS,
    responses=_ERRORS,
)
def delete_inbound_address(
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    conn: Annotated[Conn, Depends(get_conn)],
) -> None:
    """Removes the caller's address. Repeating it is fine."""
    with read_committed_transaction(conn):
        if remove_address(conn, caller.user_id):
            _record(request, conn, caller, ADDRESS_REMOVED_EVENT)


def _record(request: Request, conn: Conn, caller: Caller, event: str) -> None:
    _, subject = subject_hash(settings_of(request), caller.email)
    record_security_event(conn, event, request_id_var.get(), subject)


@service_router.post(
    "/inbound-email",
    status_code=HTTPStatus.NO_CONTENT,
    dependencies=[Depends(require_mail_service)],
)
async def receive_inbound_email(request: Request) -> None:
    await take_mail(request, txt_lookup_of(request))
