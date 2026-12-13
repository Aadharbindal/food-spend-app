"""The invoice upload behind ``POST /v1/invoices`` (foundation spec 7.3, M2 design 7.3 and 7.9).

The router stays thin; the flow is here, one small function per step:

1. Guards (the route's dependencies): auth, consent and the ``upload`` rate limit. An upload
   refused later has already counted.
2. ``read_pdf_upload`` streams the multipart body and stops with 413 ``file_too_large`` as soon
   as the ``file`` part passes ``MAX_PDF_BYTES`` or the request passes ``MAX_REQUEST_BYTES``
   (at once when ``Content-Length`` already says so). Only the part's ``name`` is read from
   its headers: the file name is never read, logged or stored.
3. ``process_upload`` refuses bytes that do not start with ``%PDF-``, whatever the declared
   type: 415 ``not_a_pdf`` and a ``pdf_rejected`` security event, and no row.
4. It claims the ``(user, sha256)`` row: a new one, or the existing one when it may be parsed
   again (a retryable ``pdf_unprocessable`` failure, or ``processing`` left behind by a request
   that died, once ``stale_processing_seconds`` old). Otherwise it answers with the stored
   result (200, ``duplicate``), or 409 ``upload_in_progress`` while another request has it.
5. The sandbox parses, at most ``max_concurrent_parses`` at a time.
6. A failed outcome marks the row ``failed`` with its code, keeping no PDF (201).
7. A parsed or needs-review outcome: the user's key, the PDF sealed and put to Storage, then
   one ingest transaction (201). If anything fails after the claim, the row is marked
   ``failed`` / ``pdf_unprocessable`` if it is still ``processing`` (so the ingest did not
   commit) and only then is the blob deleted; the answer is 500 ``internal_error``.

Connections: the guards share the request's ``get_conn`` connection, which the route returns
(``release_conn``) before it reads the body. From then on each step takes a short checkout of
its own and returns it at once: the claim, the key, the ingest transaction, the failure marks.
No pooled connection is held while the body streams, the sandbox parses or Storage is called,
so slow uploads cannot starve the pool that every other request needs.

A row parsed again gets ``uploaded_at`` reset to now: the retry is the upload whose PDF is
kept, so ``pdf_expires_at`` (now + 30 days, set by ingest) stays ``uploaded_at`` + 30 days.

Logs carry error classes, SQLSTATEs and Storage statuses only: never the file, its name, order
contents or exception text (a constraint error's detail quotes the failing row).
"""

from __future__ import annotations

import hashlib
import logging
import threading
import uuid
from contextlib import aclosing
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Final, Literal, LiteralString, cast

import psycopg
from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import MultipartParser, parse_options_header

from app.api.auth import Caller
from app.api.clock import Clock
from app.api.consent import subject_hash
from app.api.errors import ApiError, ApiErrorCode
from app.api.logging import request_id_var
from app.api.settings import Settings, settings_of
from app.crypto.envelope import invoice_aad, seal
from app.crypto.keys import get_or_create_user_key
from app.db.ingest import FAULT_POINTS, IngestResult, ingest
from app.db.pool import Conn, Pool, as_user, pool_of
from app.db.security_events import record_security_event
from app.parsers.models import ReviewReason
from app.parsers.pipeline import ErrorCode, ParseOutcome
from app.parsers.sandbox import PDF_MAGIC, parse_pdf_sandboxed
from app.storage import MAX_PDF_BYTES, InvoiceStore, StorageError, storage_path

if TYPE_CHECKING:
    from python_multipart.multipart import MultipartCallbacks

__all__ = [
    "MAX_REQUEST_BYTES",
    "UPLOAD_FAULT_POINTS",
    "InvoiceOut",
    "UploadContext",
    "inject_fault",
    "invoice_store_of",
    "mark_failed",
    "process_upload",
    "read_pdf_upload",
]

logger = logging.getLogger(__name__)

UPLOAD_FIELD = b"file"
# Room for the multipart framing around the PDF (boundary lines and part headers).
MULTIPART_OVERHEAD_BYTES = 64 * 1024
MAX_REQUEST_BYTES = MAX_PDF_BYTES + MULTIPART_OVERHEAD_BYTES
PDF_REJECTED_EVENT = "pdf_rejected"
# Where ``inject_fault`` is called, in order: after the Storage put, after each ingest step,
# and after the ingest transaction committed.
UPLOAD_FAULT_POINTS: Final = ("after_put", *FAULT_POINTS, "after_commit")

CONFLICT = 409
CONTENT_TOO_LARGE = 413
UNSUPPORTED_MEDIA_TYPE = 415
UNPROCESSABLE = 422
SERVER_ERROR = 500


class InvoiceOut(BaseModel):
    """The result of an upload: a new one, or the stored one when ``duplicate``."""

    model_config = ConfigDict(extra="forbid")

    invoice_id: uuid.UUID
    status: Literal["parsed", "needs_review", "failed"]
    error_code: ErrorCode | None = Field(description="Why parsing failed; set only if failed.")
    review_reasons: list[ReviewReason] = Field(
        description="Why the result needs a look; set only if needs_review."
    )
    order_id: uuid.UUID | None = Field(
        description="The order this invoice belongs to; none if it has no order ID, date or "
        "total, or failed."
    )
    duplicate: bool = Field(description="The same file was uploaded before: the stored result.")


def inject_fault(point: str) -> None:
    """Fault-injection hook, called at each of ``UPLOAD_FAULT_POINTS``. It does nothing; tests
    replace it to raise at one point."""


def invoice_store_of(request: Request) -> InvoiceStore:
    """The running app's invoice store (the lifespan in ``create_app`` opens it)."""
    return cast(InvoiceStore, request.app.state.invoice_store)


@dataclass(frozen=True)
class UploadContext:
    """What the upload uses from the running app, taken from the request once."""

    pool: Pool
    store: InvoiceStore
    settings: Settings
    clock: Clock
    parse_slots: threading.BoundedSemaphore
    request_id: str

    @classmethod
    def of(cls, request: Request) -> UploadContext:
        state = request.app.state
        return cls(
            pool=pool_of(request),
            store=invoice_store_of(request),
            settings=settings_of(request),
            clock=cast(Clock, state.clock),
            parse_slots=cast(threading.BoundedSemaphore, state.parse_slots),
            request_id=request_id_var.get(),
        )


# --- 2. reading the body -------------------------------------------------------------------


def _too_large() -> ApiError:
    return ApiError(ApiErrorCode.FILE_TOO_LARGE, CONTENT_TOO_LARGE)


def _not_one_file_part() -> ApiError:
    return ApiError(ApiErrorCode.VALIDATION_ERROR, UNPROCESSABLE)


class _FilePart:
    """Multipart parser callbacks that keep the content of the one ``file`` part.

    Any other part, a second ``file`` part or a part without a name is a 422 as soon as its
    headers end. Of the headers only ``Content-Disposition``'s ``name`` is looked at."""

    def __init__(self) -> None:
        self._header_name = bytearray()
        self._header_value = bytearray()
        self._part_name: bytes | None = None
        self._content: bytearray | None = None
        self._ended = False

    def callbacks(self) -> MultipartCallbacks:
        return {
            "on_part_begin": self._on_part_begin,
            "on_header_field": self._on_header_field,
            "on_header_value": self._on_header_value,
            "on_header_end": self._on_header_end,
            "on_headers_finished": self._on_headers_finished,
            "on_part_data": self._on_part_data,
            "on_end": self._on_end,
        }

    def content(self) -> bytes:
        """The file's bytes, once the body ended properly with exactly one file part."""
        if not self._ended or self._content is None:
            raise _not_one_file_part()
        return bytes(self._content)

    def _on_part_begin(self) -> None:
        self._part_name = None

    def _on_header_field(self, data: bytes, start: int, end: int) -> None:
        self._header_name += data[start:end]

    def _on_header_value(self, data: bytes, start: int, end: int) -> None:
        self._header_value += data[start:end]

    def _on_header_end(self) -> None:
        if bytes(self._header_name).strip().lower() == b"content-disposition":
            _, options = parse_options_header(bytes(self._header_value))
            self._part_name = options.get(b"name")
        self._header_name.clear()
        self._header_value.clear()

    def _on_headers_finished(self) -> None:
        if self._part_name != UPLOAD_FIELD or self._content is not None:
            raise _not_one_file_part()
        self._content = bytearray()

    def _on_part_data(self, data: bytes, start: int, end: int) -> None:
        # Data only flows inside the file part: any other part was refused at its headers.
        content = cast(bytearray, self._content)
        content += data[start:end]
        if len(content) > MAX_PDF_BYTES:
            raise _too_large()

    def _on_end(self) -> None:
        self._ended = True


def _declared_length(request: Request) -> int:
    """``Content-Length`` as sent, or 0 when absent (a chunked body) or not a number."""
    declared = request.headers.get("content-length", "")
    return int(declared) if declared.isascii() and declared.isdigit() else 0


def _multipart_parser(content_type: str | None, file_part: _FilePart) -> MultipartParser:
    """A streaming parser for a ``multipart/form-data`` body with a boundary; else 422."""
    media_type, options = parse_options_header(content_type)
    boundary = options.get(b"boundary")
    if media_type != b"multipart/form-data" or not boundary:
        raise _not_one_file_part()
    try:
        return MultipartParser(boundary, file_part.callbacks())
    except FormParserError:  # a boundary longer than the parser allows
        raise _not_one_file_part() from None


async def read_pdf_upload(request: Request) -> bytes:
    """The ``file`` part's bytes, read chunk by chunk so an oversized upload is refused (413)
    before it is buffered; a body that is not one ``file`` part is a 422."""
    if _declared_length(request) > MAX_REQUEST_BYTES:
        raise _too_large()
    file_part = _FilePart()
    parser = _multipart_parser(request.headers.get("content-type"), file_part)
    received = 0
    async with aclosing(request.stream()) as chunks:
        async for chunk in chunks:
            received += len(chunk)
            if received > MAX_REQUEST_BYTES:
                raise _too_large()
            try:
                parser.write(chunk)
            except FormParserError:
                raise _not_one_file_part() from None
    return file_part.content()


# --- 3 to 7. processing the PDF ------------------------------------------------------------


@dataclass(frozen=True)
class _Claim:
    invoice_id: uuid.UUID
    # An existing row parsed again: a blob from its earlier attempt may still exist.
    reparse: bool


# A new row is the claim: the insert commits at once, so a concurrent upload of the same bytes
# waits for it and then conflicts. uploaded_at comes from the app's clock, like every time the
# upload compares or stores.
_CLAIM_NEW: LiteralString = """
insert into public.invoices (user_id, sha256, status, uploaded_at)
values (%(user_id)s, %(sha256)s, 'processing', %(now)s)
on conflict (user_id, sha256) do nothing
returning id
"""
# An existing row is claimed again only from a state that may be parsed again; the update
# checks the condition itself, so of two concurrent retries only one claims the row.
_CLAIM_AGAIN: LiteralString = """
update public.invoices
set status = 'processing', error_code = null, uploaded_at = %(now)s
where user_id = %(user_id)s and sha256 = %(sha256)s
  and (
    (status = 'failed' and error_code = %(retryable)s)
    or (status = 'processing' and uploaded_at <= %(stale_before)s)
  )
returning id
"""
_STORED: LiteralString = """
select id, status::text, error_code::text, review_reasons::text[], order_id
from public.invoices
where user_id = %s and sha256 = %s
"""
# Only a row still being processed: one that ingest committed (or that another request
# claimed again and finished) is never overwritten.
_MARK_FAILED: LiteralString = """
update public.invoices set status = 'failed', error_code = %s
where id = %s and user_id = %s and status = 'processing'
returning id
"""
_READ_COMMITTED: LiteralString = "set transaction isolation level read committed"


def process_upload(context: UploadContext, caller: Caller, pdf: bytes) -> InvoiceOut:
    """Steps 3 to 7 for the caller's uploaded bytes (see the module docstring)."""
    if not pdf.startswith(PDF_MAGIC):
        _reject_not_a_pdf(context, caller)
    now = context.clock()
    sha256 = hashlib.sha256(pdf).hexdigest()
    stale_before = now - timedelta(seconds=context.settings.stale_processing_seconds)
    with context.pool.connection() as conn:
        claim = _claim(conn, caller.user_id, sha256, now, stale_before)
        stored = _stored_result(conn, caller, sha256) if claim is None else None
    if claim is None:
        return _duplicate(stored)
    try:
        return _parse_and_record(context, caller.user_id, claim, pdf, now)
    except Exception as error:  # any failure after the claim is recovered the same way
        _recover(context, caller.user_id, claim.invoice_id, error)
    raise ApiError(ApiErrorCode.INTERNAL_ERROR, SERVER_ERROR)


def _reject_not_a_pdf(context: UploadContext, caller: Caller) -> None:
    """415, recorded as a ``pdf_rejected`` event under the caller's pseudonymous subject hash."""
    _, subject = subject_hash(context.settings, caller.email)
    record_security_event(context.pool, PDF_REJECTED_EVENT, context.request_id, subject)
    raise ApiError(ApiErrorCode.NOT_A_PDF, UNSUPPORTED_MEDIA_TYPE)


def _claim(
    conn: Conn, user_id: uuid.UUID, sha256: str, now: datetime, stale_before: datetime
) -> _Claim | None:
    """The row this upload may parse, or None when the existing row's result stands."""
    params = {
        "user_id": user_id,
        "sha256": sha256,
        "now": now,
        "retryable": ErrorCode.PDF_UNPROCESSABLE.value,
        "stale_before": stale_before,
    }
    created = conn.execute(_CLAIM_NEW, params).fetchall()
    if created:
        return _Claim(created[0][0], reparse=False)
    claimed_again = conn.execute(_CLAIM_AGAIN, params).fetchall()
    if claimed_again:
        return _Claim(claimed_again[0][0], reparse=True)
    return None


def _stored_result(conn: Conn, caller: Caller, sha256: str) -> InvoiceOut | None:
    """The caller's existing row for these bytes, read as the caller (RLS applies). None while
    another request is still processing it."""
    with as_user(conn, caller):
        [(invoice_id, status, error_code, reasons, order_id)] = conn.execute(
            _STORED, (caller.user_id, sha256)
        ).fetchall()
    if status == "processing":
        return None
    return InvoiceOut.model_validate(
        {
            "invoice_id": invoice_id,
            "status": status,
            "error_code": error_code,
            "review_reasons": reasons,
            "order_id": order_id,
            "duplicate": True,
        }
    )


def _duplicate(stored: InvoiceOut | None) -> InvoiceOut:
    if stored is None:
        raise ApiError(ApiErrorCode.UPLOAD_IN_PROGRESS, CONFLICT)
    return stored


def _parse_and_record(
    context: UploadContext, user_id: uuid.UUID, claim: _Claim, pdf: bytes, now: datetime
) -> InvoiceOut:
    outcome = _parse(context, pdf)
    if outcome.error_code is not None:
        with context.pool.connection() as conn:
            mark_failed(conn, user_id, claim.invoice_id, outcome.error_code)
        return InvoiceOut(
            invoice_id=claim.invoice_id,
            status="failed",
            error_code=outcome.error_code,
            review_reasons=[],
            order_id=None,
            duplicate=False,
        )
    result = _store_and_ingest(context, user_id, claim, pdf, outcome, now)
    return InvoiceOut(
        invoice_id=claim.invoice_id,
        status=result.status,
        error_code=None,
        review_reasons=[ReviewReason(reason) for reason in result.review_reasons],
        order_id=result.order_id,
        duplicate=False,
    )


def _parse(context: UploadContext, pdf: bytes) -> ParseOutcome:
    with context.parse_slots:
        return parse_pdf_sandboxed(pdf)


def mark_failed(conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID, code: ErrorCode) -> bool:
    """Marks the row ``failed`` with ``code`` (one statement, so one transaction), unless it is
    no longer ``processing``. True if it was marked."""
    return bool(conn.execute(_MARK_FAILED, (code.value, invoice_id, user_id)).fetchall())


def _store_and_ingest(
    context: UploadContext,
    user_id: uuid.UUID,
    claim: _Claim,
    pdf: bytes,
    outcome: ParseOutcome,
    now: datetime,
) -> IngestResult:
    """Seals and stores the PDF, then writes the outcome in one READ COMMITTED transaction."""
    # Outside the ingest transaction, on an idle autocommit connection: the key commits on
    # its own, and the ingest transaction takes the profile lock first.
    with context.pool.connection() as conn:
        key = get_or_create_user_key(conn, context.settings, user_id)
    path = storage_path(user_id, claim.invoice_id)
    sealed = seal(key.dek, pdf, invoice_aad(claim.invoice_id, user_id, key.dek_id))
    if claim.reparse:
        context.store.delete(path)  # put never replaces an object
    context.store.put(path, sealed)
    inject_fault("after_put")
    with context.pool.connection() as conn, conn.transaction():
        conn.execute(_READ_COMMITTED)  # not a lock: ingest's profile lock is still the first
        result = ingest(
            conn,
            user_id=user_id,
            invoice_id=claim.invoice_id,
            outcome=outcome,
            key=key,
            storage_path=path,
            now=now,
            fault=inject_fault,
        )
    inject_fault("after_commit")
    return result


def _error_fields(error: BaseException) -> dict[str, object]:
    """What may be logged about an error: its class and, from Postgres, its SQLSTATE."""
    sqlstate = error.sqlstate if isinstance(error, psycopg.Error) else None
    return {"error_type": type(error).__name__, "sqlstate": sqlstate}


def _recover(
    context: UploadContext, user_id: uuid.UUID, invoice_id: uuid.UUID, error: Exception
) -> None:
    """After a failure past the claim: mark the row ``failed`` / ``pdf_unprocessable`` (a
    retry parses it again) and delete its blob, best effort.

    The mark succeeds only while the row is ``processing``, which proves the ingest did not
    commit; only then is the blob deleted. A committed row (the failure came later) keeps its
    blob, which its snapshot and order go with. If the mark itself fails, whether the ingest
    committed is unknown, so the blob stays; the orphan sweep removes it if no row names it."""
    logger.error("invoice upload failed", extra={"fields": _error_fields(error)})
    try:
        with context.pool.connection() as conn:
            marked = mark_failed(conn, user_id, invoice_id, ErrorCode.PDF_UNPROCESSABLE)
    except Exception as mark_error:  # logged; the request has failed already
        logger.error("invoice recovery failed", extra={"fields": _error_fields(mark_error)})
        return
    if marked:
        _delete_blob(context.store, storage_path(user_id, invoice_id))


def _delete_blob(store: InvoiceStore, path: str) -> None:
    """Deletes the blob if it exists; a Storage failure is logged (operation and status only)
    and left to the orphan sweep."""
    try:
        store.delete(path)
    except StorageError as error:
        fields = {"operation": "delete", "status": error.status_code, "code": error.code}
        logger.warning("invoice blob delete failed", extra={"fields": fields})
