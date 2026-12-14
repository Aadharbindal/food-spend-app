"""``POST /v1/invoices``: upload one invoice PDF (the flow is in ``app.api.upload``).

Rate bucket ``upload`` (30 per user per hour; refused uploads count too).
"""

from __future__ import annotations

from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.api.auth import current_caller
from app.api.consent import require_consent
from app.api.dependencies import enforce_rate_limit, release_conn
from app.api.errors import ApiErrorCode, error_responses
from app.api.state import RequestContext
from app.api.upload import InvoiceOut, read_pdf_upload, upload_pdf
from app.identity import Caller

__all__ = ["router"]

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
