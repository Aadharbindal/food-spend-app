"""The caller's account.

- ``GET /v1/me/export``: everything the account holds, as one JSON download (M2c-1 spec 7.2;
  the reader is ``app.db.export``). Rate bucket ``export`` (5 per user per day); each export is
  an ``export_requested`` security event.
- ``DELETE /v1/me``: deletes the account in five retry-safe steps (spec 7.3, 7.11; the steps are
  ``app.db.deletion``). It needs a recent sign-in but no current consent, and admits a caller
  whose deletion was interrupted. The one route open to an app of any version. Rate bucket
  ``delete`` (3 per user per hour).

The export goes into the response only: never into a log line or an error.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from app.api.auth import current_caller, deletion_caller
from app.api.consent import require_consent
from app.api.dependencies import charge_rate_limit, enforce_rate_limit, no_store, release_conn
from app.api.errors import ApiErrorCode, error_for, error_responses
from app.api.held_pdf import sealed_data_must_open
from app.api.state import (
    auth_admin_of,
    clock_of,
    deletion_ledger_of,
    invoice_store_of,
    pool_of,
    settings_of,
)
from app.config.logging import request_id_var
from app.db.deletion import DeletionServices, delete_account
from app.db.export import build_export
from app.db.rate_limit import UserGone
from app.db.security_events import record_security_event
from app.identity import Caller, subject_hash

__all__ = [
    "EXPORT_REQUESTED_EVENT",
    "AccountOut",
    "ExportOut",
    "PdfOut",
    "deletion_router",
    "inject_fault",
    "router",
]

EXPORT_REQUESTED_EVENT = "export_requested"
EXPORT_DISPOSITION = 'attachment; filename="food-spend-export.json"'

router = APIRouter(tags=["me"])
# Its own router: the only route outside the app version gate (``app.api.routers``).
deletion_router = APIRouter(tags=["me"])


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
    # A snapshot or key that does not open is the 500 the PDF route and invoice delete give.
    with sealed_data_must_open(), pool.connection() as conn:
        export = build_export(conn, caller, settings, email=email, now=clock_of(request)())
    body = ExportOut.model_validate(export).model_dump_json()
    # The email Auth holds now, as in the export itself and the deletion's event: the token's
    # may be older (Auth lets a user change their email).
    _, subject = subject_hash(settings, email)
    record_security_event(pool, EXPORT_REQUESTED_EVENT, request_id_var.get(), subject)
    return Response(
        body,
        media_type="application/json",
        headers={"Cache-Control": "no-store", "Content-Disposition": EXPORT_DISPOSITION},
    )


def inject_fault(step: str) -> None:
    """Fault-injection hook, called after each of ``app.db.deletion.DELETION_STEPS``. It does
    nothing; tests replace it to raise after one step."""


@deletion_router.delete(
    "/me",
    status_code=HTTPStatus.NO_CONTENT,
    response_description="The account and everything it held are deleted.",
    dependencies=[Depends(no_store)],
    responses=error_responses(
        ApiErrorCode.UNAUTHORIZED,
        ApiErrorCode.REAUTH_REQUIRED,
        ApiErrorCode.RATE_LIMITED,
    ),
)
def delete_my_account(
    request: Request, caller: Annotated[Caller, Depends(deletion_caller)]
) -> None:
    """Deletes the account and everything it holds: every order, invoice, stored PDF, report and
    correction, the encryption key and the sign-in itself. It cannot be undone. The last
    sign-in must be at most 5 minutes old (`reauth_required` otherwise). Neither consent nor a
    current version of the app is needed.
    If a deletion was interrupted, calling this again finishes it; once the account is gone,
    calling it again answers 204 and changes nothing."""
    pool = pool_of(request)
    # Charged first, so a call past the limit is refused without a request to Auth. On its own
    # short connection, returned before Auth is called and before the steps take theirs.
    with pool.connection() as conn:
        try:
            charge_rate_limit(conn, caller.user_id, "delete")
        except UserGone:  # step 5 is done already: nothing is left to delete
            return
    auth_admin = auth_admin_of(request)
    # The email Auth holds now names the account in the consent audit and the event, not the
    # token's: Auth lets a user change their email, and a token issued before keeps the old one,
    # which may by now be another account's. None: Auth no longer has the user (a concurrent
    # deletion finished meanwhile), so nothing is marked and the event has no subject.
    email = auth_admin.user_email(caller.user_id)
    services = DeletionServices(
        pool=pool,
        store=invoice_store_of(request),
        ledger=deletion_ledger_of(request),
        auth_admin=auth_admin,
        settings=settings_of(request),
    )
    delete_account(
        services,
        user_id=caller.user_id,
        email=email,
        now=clock_of(request)(),
        request_id=request_id_var.get(),
        fault=inject_fault,
    )
