"""``POST /v1/consent``: the signed-in caller accepts the current privacy notice (18+ only).

The app keeps the acceptance on the device until sign-in, then sends it here (foundation spec
7.6). Rate bucket ``consent`` (10 per user per hour).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.api.auth import current_caller
from app.api.consent import record_consent, require_auth_email
from app.api.dependencies import enforce_rate_limit, release_conn
from app.api.errors import ApiErrorCode, error_for, error_responses
from app.api.state import pool_of, settings_of
from app.config import SHA256_HEX
from app.identity import Caller

__all__ = ["ConsentIn", "ConsentOut", "router"]

router = APIRouter(tags=["consent"])


def _exact_bool(value: object) -> object:
    """Only a JSON boolean: ``Literal[True]`` alone would also accept ``1``."""
    if not isinstance(value, bool):
        raise ValueError("must be a boolean")  # noqa: TRY004 - pydantic turns this into a 422
    return value


class ConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    notice_version: str = Field(min_length=1, max_length=64)
    notice_sha256: str = Field(pattern=f"^{SHA256_HEX.pattern}$")
    age_confirmed: Annotated[Literal[True], BeforeValidator(_exact_bool)] = Field(
        description="The user confirmed they are 18 or older. Must be true."
    )


class ConsentOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent_version: str
    consented_at: datetime


@router.post(
    "/consent",
    dependencies=[Depends(enforce_rate_limit("consent"))],
    responses=error_responses(ApiErrorCode.UNAUTHORIZED, ApiErrorCode.RATE_LIMITED),
)
def give_consent(
    body: ConsentIn,
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
) -> ConsentOut:
    """Records consent to the notice the API currently serves. Sending any other version or
    hash is a 422 ``validation_error``: the app must show the current notice first. A token
    whose email is no longer the account's in Auth (the address changed since it was issued)
    is a 401 ``unauthorized``: refresh the session first."""
    settings = settings_of(request)
    if (body.notice_version, body.notice_sha256) != (
        settings.consent_notice_version,
        settings.consent_notice_sha256,
    ):
        raise error_for(ApiErrorCode.VALIDATION_ERROR)
    # The rate limit was the only user of the request's connection: it goes back before the
    # call to Auth, and the consent takes a connection of its own afterwards.
    release_conn(request)
    require_auth_email(request, caller)
    with pool_of(request).connection() as conn:
        record = record_consent(conn, caller, settings)
    return ConsentOut(consent_version=record.consent_version, consented_at=record.consented_at)
