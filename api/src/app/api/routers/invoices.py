"""The caller's invoices.

- ``POST /v1/invoices``: upload one invoice PDF (the flow is in ``app.api.upload``). Rate
  bucket ``upload`` (30 per user per hour; refused uploads count too).
- ``GET /v1/invoices/{invoice_id}/pdf``: the original PDF while it is held (M2c-1 spec 7.6).
  Rate bucket ``pdf`` (60 per user per hour); each view is a ``pdf_viewed`` security event.
  The bytes go into the response only: never into a model, a log line or an error.
- ``DELETE /v1/invoices/{invoice_id}``: the user deletes one invoice (M2c-1 spec 7.8; the flow is
  in ``app.api.invoice_deletion``). Rate bucket ``item_delete`` (60 per user per hour); each
  deletion is an ``invoice_deleted`` security event.
"""

from __future__ import annotations

import logging
import uuid
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.auth import current_caller
from app.api.consent import require_consent
from app.api.dependencies import enforce_rate_limit, get_conn, no_store, release_conn
from app.api.errors import ApiErrorCode, error_for, error_responses
from app.api.held_pdf import cannot_open, open_held_pdf
from app.api.invoice_deletion import delete_invoice_flow
from app.api.logging import request_id_var
from app.api.state import RequestContext, clock_of, invoice_store_of, pool_of, settings_of
from app.api.upload import InvoiceOut, read_pdf_upload, upload_pdf
from app.crypto.envelope import DecryptError
from app.crypto.keys import get_user_key
from app.db.pdfs import held_pdf_path
from app.db.pool import Conn
from app.db.security_events import record_security_event
from app.identity import Caller, subject_hash

__all__ = ["PDF_VIEWED_EVENT", "router"]

logger = logging.getLogger(__name__)

PDF_VIEWED_EVENT = "pdf_viewed"
# Never the original file name, which is not stored.
PDF_DISPOSITION = 'attachment; filename="invoice.pdf"'

router = APIRouter(tags=["invoices"])

# The route reads the body itself (``read_pdf_upload``, to stop an oversized upload while it
# streams), so FastAPI cannot derive the request body for the OpenAPI document.
_REQUEST_BODY: dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {
                            "type": "string",
                            "format": "binary",
                            "description": "The invoice PDF, at most 5 MiB (5,242,880 bytes).",
                        }
                    },
                    "additionalProperties": False,
                }
            }
        },
    }
}


@router.post(
    "/invoices",
    status_code=HTTPStatus.CREATED,
    dependencies=[Depends(enforce_rate_limit("upload")), Depends(require_consent)],
    response_description="A new result: a new invoice, or one parsed again after a timeout "
    "or crash.",
    responses={
        HTTPStatus.OK: {"model": InvoiceOut, "description": "The same file was uploaded before."},
        **error_responses(
            ApiErrorCode.UNAUTHORIZED,
            ApiErrorCode.CONSENT_REQUIRED,
            ApiErrorCode.UPLOAD_IN_PROGRESS,
            ApiErrorCode.FILE_TOO_LARGE,
            ApiErrorCode.NOT_A_PDF,
            ApiErrorCode.RATE_LIMITED,
        ),
    },
    openapi_extra=_REQUEST_BODY,
)
async def upload_invoice(
    request: Request,
    response: Response,
    caller: Annotated[Caller, Depends(current_caller)],
) -> InvoiceOut:
    """Parses one invoice PDF (multipart field `file`) and adds it to the caller's orders.

    The same bytes again return the stored result (200, `duplicate`), unless the earlier
    attempt timed out or crashed (`pdf_unprocessable`): then it is parsed again. A file that
    cannot be parsed is a `failed` invoice with its `error_code`, and its PDF is not kept."""
    # The guards above were the only users of the request's connection: give it back before
    # the body streams and the parse runs (see app.api.upload).
    await run_in_threadpool(release_conn, request)
    pdf = await read_pdf_upload(request)
    result = await upload_pdf(RequestContext.of(request), caller, pdf)
    if result.duplicate:
        response.status_code = HTTPStatus.OK
    return result


@router.get(
    "/invoices/{invoice_id}/pdf",
    dependencies=[Depends(enforce_rate_limit("pdf")), Depends(require_consent)],
    # The route returns its own Response: the PDF bytes, never a model.
    response_class=Response,
    responses={
        HTTPStatus.OK: {
            "description": "The invoice's original PDF, as uploaded.",
            "content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}},
        },
        **error_responses(
            ApiErrorCode.UNAUTHORIZED,
            ApiErrorCode.CONSENT_REQUIRED,
            ApiErrorCode.NOT_FOUND,
            ApiErrorCode.RATE_LIMITED,
        ),
    },
)
def get_invoice_pdf(
    invoice_id: uuid.UUID,
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    # The request's one connection, shared with the rate limit and the consent check.
    conn: Annotated[Conn, Depends(get_conn)],
) -> Response:
    """The caller's original invoice PDF while it is kept: 30 days from the upload, or longer
    while a feedback report pins it. A missing, failed, expired or deleted PDF, and another
    user's invoice, are all the same `not_found`."""
    settings = settings_of(request)
    path = held_pdf_path(conn, caller.user_id, invoice_id, clock_of(request)())
    if path is None:
        raise error_for(ApiErrorCode.NOT_FOUND)
    try:
        key = get_user_key(conn, settings, caller.user_id)
    except DecryptError as error:  # the stored key does not unwrap
        raise cannot_open(type(error).__name__) from None
    # Storage is slow next to the database: the pooled connection goes back first.
    release_conn(request)
    pdf = open_held_pdf(invoice_store_of(request), key, caller.user_id, invoice_id, path)
    if pdf is None:  # the row says it is held, but the blob is gone: the same 404
        raise error_for(ApiErrorCode.NOT_FOUND)
    _, subject = subject_hash(settings, caller.email)
    record_security_event(pool_of(request), PDF_VIEWED_EVENT, request_id_var.get(), subject)
    return Response(
        pdf,
        media_type="application/pdf",
        headers={"Cache-Control": "no-store", "Content-Disposition": PDF_DISPOSITION},
    )


@router.delete(
    "/invoices/{invoice_id}",
    status_code=HTTPStatus.NO_CONTENT,
    response_description="The invoice is deleted; its order is rebuilt from its next invoice, "
    "or deleted when none can rebuild it.",
    dependencies=[
        Depends(enforce_rate_limit("item_delete")),
        Depends(require_consent),
        Depends(no_store),
    ],
    responses=error_responses(
        ApiErrorCode.UNAUTHORIZED,
        ApiErrorCode.CONSENT_REQUIRED,
        ApiErrorCode.NOT_FOUND,
        ApiErrorCode.INVOICE_PROCESSING,
        ApiErrorCode.RATE_LIMITED,
    ),
)
async def delete_my_invoice(
    invoice_id: uuid.UUID,
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
) -> None:
    """Deletes one of the caller's invoices with its stored PDF and feedback reports. If the
    order's items came from it, they are rebuilt from the order's next invoice; when no other
    invoice can rebuild them, the order is deleted too. An invoice still being processed is
    `invoice_processing`: try again shortly."""
    # The guards above were the only users of the request's connection: the flow takes short
    # connections of its own, and none while it parses (see app.api.invoice_deletion).
    await run_in_threadpool(release_conn, request)
    await delete_invoice_flow(RequestContext.of(request), caller, invoice_id)
