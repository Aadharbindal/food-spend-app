"""``POST /v1/consent``: the signed-in caller accepts the current privacy notice (18+ only).

The app keeps the acceptance on the device until sign-in, then sends it here (foundation spec
7.6). Rate bucket ``consent`` (10 per user per hour).
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.api.auth import Caller, current_caller
from app.api.consent import record_consent
from app.api.dependencies import enforce_rate_limit, get_conn
from app.api.errors import ApiError, ApiErrorCode, error_responses
from app.api.settings import SHA256_HEX, settings_of
from app.db.pool import Conn

__all__ = ["ConsentIn", "ConsentOut", "router"]

router = APIRouter(tags=["consent"])

UNPROCESSABLE = 422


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
    responses=error_responses(401, 429),
)
def give_consent(
    body: ConsentIn,
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    # Last, after the rate limit's own short connection (one pooled connection at a time).
    conn: Annotated[Conn, Depends(get_conn)],
) -> ConsentOut:
    """Records consent to the notice the API currently serves. Sending any other version or
    hash is a 422 ``validation_error``: the app must show the current notice first."""
    settings = settings_of(request)
    if (body.notice_version, body.notice_sha256) != (
        settings.consent_notice_version,
        settings.consent_notice_sha256,
    ):
        raise ApiError(ApiErrorCode.VALIDATION_ERROR, UNPROCESSABLE)
    record = record_consent(conn, caller, settings)
    return ConsentOut(consent_version=record.consent_version, consented_at=record.consented_at)
