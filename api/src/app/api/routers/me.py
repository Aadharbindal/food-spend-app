"""The caller's account.

- ``GET /v1/me/export``: everything the account holds, as one JSON download (M2c-1 spec 7.2;
  the reader is ``app.db.export``). Rate bucket ``export`` (5 per user per day); each export is
  an ``export_requested`` security event.

The export goes into the response only: never into a log line or an error.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from app.api.auth import current_caller
from app.api.consent import require_consent
from app.api.dependencies import enforce_rate_limit, release_conn
from app.api.errors import ApiErrorCode, error_for, error_responses
from app.api.logging import request_id_var
from app.api.state import auth_admin_of, clock_of, pool_of, settings_of
from app.db.export import build_export
from app.db.security_events import record_security_event
from app.identity import Caller, subject_hash

__all__ = ["EXPORT_REQUESTED_EVENT", "AccountOut", "ExportOut", "PdfOut", "router"]

EXPORT_REQUESTED_EVENT = "export_requested"
EXPORT_DISPOSITION = 'attachment; filename="food-spend-export.json"'

router = APIRouter(tags=["me"])


class AccountOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str


class PdfOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    pdf_expires_at: datetime | None
    pdf_deleted_at: datetime | None
    # Until when the PDF is kept (its retention, or longer while feedback pins it); null when
    # it is no longer kept. `GET /v1/invoices/{id}/pdf` serves it until then.
    held_until: datetime | None


# Any: each row is a JSON object of its table's columns, and the database catalog decides which
# columns those are (app.db.export), not this model. Money columns are integer paise.
type JsonRow = dict[str, Any]


class ExportOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1]
    exported_at: datetime
    account: AccountOut
    # Table name to the user's rows of it, oldest first; each invoice row holds its decrypted
    # `snapshot` (or null).
    tables: dict[str, list[JsonRow]]
    # The merchants the user's orders name.
    merchants: list[JsonRow]
    # The user's consent proof rows, without their subject hash and key id.
    consent_audit: list[JsonRow]
    # Every invoice that stored a PDF; the PDFs themselves are not embedded.
    pdfs: list[PdfOut]


@router.get(
    "/me/export",
    dependencies=[Depends(enforce_rate_limit("export")), Depends(require_consent)],
    response_model=ExportOut,
    response_description="Everything the account holds, as a JSON attachment.",
    responses=error_responses(
        ApiErrorCode.UNAUTHORIZED,
        ApiErrorCode.CONSENT_REQUIRED,
        ApiErrorCode.RATE_LIMITED,
    ),
)
def export_my_data(
    request: Request, caller: Annotated[Caller, Depends(current_caller)]
) -> Response:
    """Everything the account holds: each table's rows, the invoices' redacted snapshots, the
    merchants the orders name, the consent record and the list of kept PDFs (fetch one through
    `GET /v1/invoices/{id}/pdf`). Money is integer paise."""
    # The guards above were the only users of the request's connection: it goes back before the
    # call to Auth, and the export takes a connection of its own afterwards.
    release_conn(request)
    email = auth_admin_of(request).user_email(caller.user_id)
    # None: Auth no longer knows the user (their account is being deleted), or their record has
    # no email (none of ours: sign-in is by email). Either way there is no account to export.
    if email is None:
        raise error_for(ApiErrorCode.UNAUTHORIZED)
    settings = settings_of(request)
    pool = pool_of(request)
    with pool.connection() as conn:
        export = build_export(conn, caller, settings, email=email, now=clock_of(request)())
    body = ExportOut.model_validate(export).model_dump_json()
    _, subject = subject_hash(settings, caller.email)
    record_security_event(pool, EXPORT_REQUESTED_EVENT, request_id_var.get(), subject)
    return Response(
        body,
        media_type="application/json",
        headers={"Cache-Control": "no-store", "Content-Disposition": EXPORT_DISPOSITION},
    )
