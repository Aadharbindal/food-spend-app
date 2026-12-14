"""``POST /v1/feedback``: a "Something's wrong" report on one of the caller's invoices, which
may pin its PDF for up to 60 days (M2c-1 spec 7.5; the writer is ``app.db.feedback``).

Rate bucket ``feedback`` (30 per user per hour). The note is never logged or echoed.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from app.api.auth import current_caller
from app.api.consent import require_consent
from app.api.dependencies import enforce_rate_limit, get_conn, no_store
from app.api.errors import ApiErrorCode, error_for, error_responses
from app.api.models import PlainText
from app.api.state import clock_of
from app.db.errors import NotFound
from app.db.feedback import PdfNotAvailable, record_feedback
from app.db.pool import Conn
from app.identity import Caller

__all__ = ["FeedbackIn", "FeedbackOut", "router"]

router = APIRouter(tags=["feedback"])

# Matches the parse_feedback.note check (2000 characters).
NOTE_MAX_CHARS = 2000
FIELD_PATH_MAX_CHARS = 200


class FeedbackIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    field_path: PlainText | None = Field(
        default=None,
        max_length=FIELD_PATH_MAX_CHARS,
        description="Which parsed field looks wrong, as the app names it.",
    )
    note: PlainText | None = Field(default=None, max_length=NOTE_MAX_CHARS)
    pin_pdf: StrictBool = Field(
        default=False,
        description="Keep the invoice's PDF (at most 60 days from the invoice's first open "
        "pin) so the report can be checked against it.",
    )


class FeedbackOut(BaseModel):
    model_config = ConfigDict(extra="forbid")

    feedback_id: uuid.UUID
    status: Literal["open"]
    pinned_at: datetime | None = Field(
        description="When the PDF's pin started; null when the report pins nothing."
    )


@router.post(
    "/feedback",
    status_code=HTTPStatus.CREATED,
    dependencies=[
        Depends(enforce_rate_limit("feedback")),
        Depends(require_consent),
        Depends(no_store),
    ],
    responses=error_responses(
        ApiErrorCode.UNAUTHORIZED,
        ApiErrorCode.CONSENT_REQUIRED,
        ApiErrorCode.NOT_FOUND,
        ApiErrorCode.PDF_NOT_AVAILABLE,
        ApiErrorCode.RATE_LIMITED,
    ),
)
def send_feedback(
    body: FeedbackIn,
    request: Request,
    caller: Annotated[Caller, Depends(current_caller)],
    # The request's one connection, shared with the rate limit and the consent check.
    conn: Annotated[Conn, Depends(get_conn)],
) -> FeedbackOut:
    """Records a report on one of the caller's invoices. `pin_pdf` needs a parsed invoice whose
    PDF is still kept (`pdf_not_available` otherwise, and nothing is recorded); a second pin
    on the same invoice keeps the first pin's start, so a pin never lasts past 60 days."""
    try:
        record = record_feedback(
            conn,
            user_id=caller.user_id,
            invoice_id=body.invoice_id,
            field_path=body.field_path,
            note=body.note,
            pin_pdf=body.pin_pdf,
            now=clock_of(request)(),
        )
    except NotFound:
        raise error_for(ApiErrorCode.NOT_FOUND) from None
    except PdfNotAvailable:
        raise error_for(ApiErrorCode.PDF_NOT_AVAILABLE) from None
    return FeedbackOut(feedback_id=record.feedback_id, status="open", pinned_at=record.pinned_at)
