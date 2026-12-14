"""The invoice upload behind ``POST /v1/invoices`` (foundation spec 7.3, M2 design 7.3 and 7.9).

The router stays thin; the flow is here, one small function per step:

1. Guards (the route's dependencies): auth, consent and the ``upload`` rate limit. An upload
   refused later has already counted.
2. ``read_pdf_upload`` streams the multipart body and stops with 413 ``file_too_large`` as soon
   as the ``file`` part passes ``MAX_PDF_BYTES`` or the request passes ``MAX_REQUEST_BYTES``
   (at once when ``Content-Length`` already says so). Only the part's ``name`` is read from
   its headers: the file name is never read, logged or stored.
3. ``upload_pdf`` refuses bytes that do not start with ``%PDF-``, whatever the declared type:
   415 ``not_a_pdf`` and a ``pdf_rejected`` security event, and no row.
4. It claims the ``(user, sha256)`` row: a new one, or the existing one when it may be parsed
   again (a retryable ``pdf_unprocessable`` failure, or ``processing`` left behind by a request
   that died, once ``stale_processing_seconds`` old). Otherwise it answers with the stored
   result (200, ``duplicate``), or 409 ``upload_in_progress`` while another request has it.
   Before claiming, it refuses with 429 ``rate_limited`` (and ``Retry-After``) when the
   admission gate is full (``max_concurrent_parses + max_waiting_parses`` uploads between
   their admission and their answer), or when the user already has ``MAX_UPLOADS_IN_FLIGHT``
   uploads processing: a refusal leaves no row. The gate is checked and taken in one step
   with no ``await`` in between, so a burst cannot all pass the check before any counts; the
   place is given back in a ``finally``, whatever the answer. A client that goes away while
   the claim runs still gets its claimed row released (see ``_claim_and_process``). The claim
   takes the profile lock (``app.db.profiles.lock_live_profile``) and refuses an account being
   deleted with 401 ``unauthorized``, the answer ``current_caller`` gives a tombstoned caller;
   an ingest that finds the tombstone ends the same way, after the recovery below.
5. The sandbox parses, at most ``max_concurrent_parses`` at a time. Waiting for a slot is
   asynchronous and holds no worker thread, so queued uploads never starve the other routes
   of the threads their sync code runs on.
6. A failed outcome marks the row ``failed`` with its code, naming no PDF (201).
7. A parsed or needs-review outcome: the user's key, the PDF sealed and put to Storage at this
   attempt's own path, then one ingest transaction that names that path (201). If anything
   fails after the claim, the row is marked ``failed`` / ``pdf_unprocessable`` if it is still
   ``processing`` (so the ingest did not commit), and the attempt's own blob, if it put one,
   is deleted unless the row names it; the answer is 500 ``internal_error``.

Blobs: each attempt stores at ``storage_path(user, invoice, claimed_at)``, a path no other
attempt shares, and only ever deletes that path. A blob an attempt could not delete (or that an
earlier attempt left) is named by no row and is left to the orphan sweep (M2c), never deleted
by a later attempt, whose cleanup could otherwise race with a retry's put.

Connections: the guards share the request's ``get_conn`` connection, which the route returns
(``release_conn``) before it reads the body. From then on each step takes a short checkout of
its own and returns it at once: the claim, the key, the ingest transaction, the failure marks.
No pooled connection is held while the body streams, the sandbox parses or Storage is called,
so slow uploads cannot starve the pool that every other request needs.

A claim sets the row's ``uploaded_at`` to now; that value is the attempt's token. A row
parsed again therefore gets a new ``uploaded_at`` (the retry is the upload whose PDF is kept,
so ``pdf_expires_at``, now + 30 days, stays ``uploaded_at`` + 30 days), and an attempt whose
row was claimed again (it went stale) can no longer mark it failed or write its result.

Logs carry error classes, SQLSTATEs and Storage statuses only: never the file, its name, order
contents or exception text (a constraint error's detail quotes the failing row).
"""

from __future__ import annotations

import hashlib
import logging
import uuid
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import TYPE_CHECKING, Final, Literal, LiteralString, NoReturn, cast

import anyio
import anyio.to_thread
import psycopg
from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from python_multipart.exceptions import FormParserError
from python_multipart.multipart import MultipartParser, parse_options_header

from app.api.admission import AdmissionGate
from app.api.auth import Caller
from app.api.clock import Clock
from app.api.consent import subject_hash
from app.api.errors import ApiError, ApiErrorCode, rate_limited, unauthorized
from app.api.logging import request_id_var
from app.api.settings import Settings, settings_of
from app.crypto.envelope import InvoiceBlob, invoice_aad, seal
from app.crypto.keys import get_or_create_user_key
from app.db.ingest import FAULT_POINTS, ClaimLost, IngestResult, ingest
from app.db.pool import Conn, Pool, as_user, pool_of, read_committed_transaction
from app.db.profiles import Tombstoned, lock_live_profile
from app.db.security_events import record_security_event
from app.parsers.limits import PARSE_TIMEOUT_SECONDS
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
    "new_upload_gate",
    "read_pdf_upload",
    "upload_pdf",
]

logger = logging.getLogger(__name__)

UPLOAD_FIELD = b"file"
# Room for the multipart framing around the PDF (boundary lines and part headers).
MULTIPART_OVERHEAD_BYTES = 64 * 1024
MAX_REQUEST_BYTES = MAX_PDF_BYTES + MULTIPART_OVERHEAD_BYTES
PDF_REJECTED_EVENT = "pdf_rejected"
# Uploads of one user that may be processing at once, so one account cannot fill the shared
# parse queue (a multi-file pick is sent a few at a time).
MAX_UPLOADS_IN_FLIGHT = 2
# Where ``inject_fault`` is called, in order: after the Storage put, after each ingest step,
# and after the ingest transaction committed.
UPLOAD_FAULT_POINTS: Final = ("after_put", *FAULT_POINTS, "after_commit")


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
    # Parse slots; its waiters are the parse queue (created in the app lifespan).
    parse_limiter: anyio.CapacityLimiter
    # Bounds the uploads between admission and answer, so the parse queue too (lifespan).
    admission: AdmissionGate
    request_id: str

    @classmethod
    def of(cls, request: Request) -> UploadContext:
        state = request.app.state
        return cls(
            pool=pool_of(request),
            store=invoice_store_of(request),
            settings=settings_of(request),
            clock=cast(Clock, state.clock),
            parse_limiter=cast(anyio.CapacityLimiter, state.parse_limiter),
            admission=cast(AdmissionGate, state.upload_gate),
            request_id=request_id_var.get(),
        )


# --- 2. reading the body -------------------------------------------------------------------


def _too_large() -> ApiError:
    return ApiError(ApiErrorCode.FILE_TOO_LARGE, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)


def _not_one_file_part() -> ApiError:
    return ApiError(ApiErrorCode.VALIDATION_ERROR, HTTPStatus.UNPROCESSABLE_ENTITY)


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


@dataclass
class _AttemptBlob:
    """Whether this attempt has started putting its blob (so its path may hold an object)."""

    put_started: bool = False


@dataclass(frozen=True)
class _Claim:
    user_id: uuid.UUID
    invoice_id: uuid.UUID
    # The uploaded_at this attempt set: its token. A later re-claim moves it, after which this
    # attempt can neither mark the row (mark_failed) nor write it (ingest's ClaimLost).
    claimed_at: datetime
    blob: _AttemptBlob = field(default_factory=_AttemptBlob)

    @property
    def path(self) -> str:
        """This attempt's own object path; no other attempt at the invoice shares it."""
        return storage_path(self.user_id, self.invoice_id, self.claimed_at)


# Attempts of this user that are still running: processing and not yet stale.
_IN_FLIGHT: LiteralString = """
select count(*) from public.invoices
where user_id = %s and status = 'processing' and uploaded_at > %s
"""
# A new row is the claim. uploaded_at comes from the app's clock, like every time the upload
# compares or stores.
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
# Only this attempt's claim: a row that ingest committed, or that another attempt claimed
# again, is never overwritten.
_MARK_FAILED: LiteralString = """
update public.invoices set status = 'failed', error_code = %s
where id = %s and user_id = %s and status = 'processing' and uploaded_at = %s
returning id
"""
# Whether the row names this attempt's blob: then a committed ingest owns it.
_NAMES_BLOB: LiteralString = """
select exists (
  select from public.invoices where id = %s and user_id = %s and storage_path = %s
)
"""


async def upload_pdf(context: UploadContext, caller: Caller, pdf: bytes) -> InvoiceOut:
    """Steps 3 to 7 for the caller's uploaded bytes (see the module docstring).

    Database and Storage steps run in the threadpool. The parse waits for its slot without
    holding any thread, then runs in a thread of the parse limiter's own."""
    if not pdf.startswith(PDF_MAGIC):
        await run_in_threadpool(_reject_not_a_pdf, context, caller)
    # No await between the check and the take: on the event loop that makes them one step.
    if not context.admission.try_enter():
        raise _busy()
    try:
        return await _claim_and_process(context, caller, pdf)
    finally:
        context.admission.leave()


async def _claim_and_process(context: UploadContext, caller: Caller, pdf: bytes) -> InvoiceOut:
    """Steps 4 to 7 for an admitted upload; any failure after the claim releases the claim.

    A cancellation while the claim runs needs no shield: once its thread has started, AnyIO
    waits for it and returns its result, and delivers the cancellation at the next await, which
    is inside the ``try`` below. So a claimed row is released at once, not after going stale."""
    claim = await run_in_threadpool(_claim_or_stored, context, caller, pdf)
    if isinstance(claim, InvoiceOut):
        return claim
    try:
        outcome = await anyio.to_thread.run_sync(
            parse_pdf_sandboxed, pdf, limiter=context.parse_limiter
        )
        return await run_in_threadpool(_record_outcome, context, claim, pdf, outcome)
    except BaseException as error:  # cancellation too: the client went away mid-upload
        failure = error
    # Shielded: a cancelled request must still release its claim.
    with anyio.CancelScope(shield=True):
        await run_in_threadpool(_recover, context, claim, failure)
    if not isinstance(failure, Exception):
        raise failure
    if isinstance(failure, Tombstoned):  # the account deletion began after the claim
        raise unauthorized() from None
    raise ApiError(ApiErrorCode.INTERNAL_ERROR, HTTPStatus.INTERNAL_SERVER_ERROR)


def new_upload_gate(settings: Settings) -> AdmissionGate:
    """The uploads' admission gate: a place per parse slot and per place in the parse queue."""
    return AdmissionGate(settings.max_concurrent_parses + settings.max_waiting_parses)


def _busy() -> ApiError:
    """Too many parses queued, or too many of the user's uploads in flight: try again after
    about one parse."""
    return rate_limited(PARSE_TIMEOUT_SECONDS)


def _reject_not_a_pdf(context: UploadContext, caller: Caller) -> NoReturn:
    """415, recorded as a ``pdf_rejected`` event under the caller's pseudonymous subject hash."""
    _, subject = subject_hash(context.settings, caller.email)
    record_security_event(context.pool, PDF_REJECTED_EVENT, context.request_id, subject)
    raise ApiError(ApiErrorCode.NOT_A_PDF, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)


def _claim_or_stored(context: UploadContext, caller: Caller, pdf: bytes) -> _Claim | InvoiceOut:
    """A claim on the row to parse, or the stored result of an earlier upload of these bytes.
    409 while another attempt has the row; 429 when the user has too many in flight; 401 (as
    ``current_caller`` answers a tombstoned caller) when the account deletion began after the
    request was let in."""
    now = context.clock()
    sha256 = hashlib.sha256(pdf).hexdigest()
    stale_before = now - timedelta(seconds=context.settings.stale_processing_seconds)
    with context.pool.connection() as conn:
        try:
            claim, at_cap = _claim(conn, caller.user_id, sha256, now, stale_before)
        except Tombstoned:
            raise unauthorized() from None
        stored = _stored_result(conn, caller, sha256) if claim is None else None
    if claim is not None:
        return claim
    retryable = stored is None or stored.error_code is ErrorCode.PDF_UNPROCESSABLE
    if at_cap and retryable:
        raise _busy()  # parsing it (again) would be one more upload in flight
    if stored is None:  # another attempt holds the row (or it was deleted meanwhile)
        raise ApiError(ApiErrorCode.UPLOAD_IN_PROGRESS, HTTPStatus.CONFLICT)
    return stored


def _claim(
    conn: Conn, user_id: uuid.UUID, sha256: str, now: datetime, stale_before: datetime
) -> tuple[_Claim | None, bool]:
    """``(claim, at_cap)``: the row this upload may parse (None when the existing row's result
    stands), and whether the user already had ``MAX_UPLOADS_IN_FLIGHT`` attempts running (then
    nothing is claimed). ``Tombstoned`` if the account is being deleted (nothing is claimed).

    The profile lock serialises the user's claims and ingests, so the in-flight count cannot be
    passed by two concurrent claims."""
    params = {
        "user_id": user_id,
        "sha256": sha256,
        "now": now,
        "retryable": ErrorCode.PDF_UNPROCESSABLE.value,
        "stale_before": stale_before,
    }
    with read_committed_transaction(conn):
        lock_live_profile(conn, user_id)
        [(in_flight,)] = conn.execute(_IN_FLIGHT, (user_id, stale_before)).fetchall()
        if in_flight >= MAX_UPLOADS_IN_FLIGHT:
            return None, True
        for query in (_CLAIM_NEW, _CLAIM_AGAIN):
            claimed = conn.execute(query, params).fetchall()
            if claimed:
                return _Claim(user_id, claimed[0][0], claimed_at=now), False
    return None, False


def _stored_result(conn: Conn, caller: Caller, sha256: str) -> InvoiceOut | None:
    """The caller's finished row for these bytes, read as the caller (RLS applies). None while
    another attempt is processing it, or if it is gone."""
    with as_user(conn, caller):
        row = conn.execute(_STORED, (caller.user_id, sha256)).fetchone()
    if row is None or row[1] == "processing":
        return None
    invoice_id, status, error_code, reasons, order_id = row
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


def _record_outcome(
    context: UploadContext, claim: _Claim, pdf: bytes, outcome: ParseOutcome
) -> InvoiceOut:
    """Step 6 or 7 for a parse outcome, on this attempt's claim."""
    if outcome.error_code is not None:
        with context.pool.connection() as conn:
            if not mark_failed(conn, claim, outcome.error_code):
                raise ClaimLost
        return InvoiceOut(
            invoice_id=claim.invoice_id,
            status="failed",
            error_code=outcome.error_code,
            review_reasons=[],
            order_id=None,
            duplicate=False,
        )
    result = _store_and_ingest(context, claim, pdf, outcome)
    return InvoiceOut(
        invoice_id=claim.invoice_id,
        status=result.status,
        error_code=None,
        review_reasons=[ReviewReason(reason) for reason in result.review_reasons],
        order_id=result.order_id,
        duplicate=False,
    )


def mark_failed(conn: Conn, claim: _Claim, code: ErrorCode) -> bool:
    """Marks the claimed row ``failed`` with ``code`` (one statement, so one transaction) if
    it is still this attempt's. True if it was marked."""
    params = (code.value, claim.invoice_id, claim.user_id, claim.claimed_at)
    return bool(conn.execute(_MARK_FAILED, params).fetchall())


def _store_and_ingest(
    context: UploadContext, claim: _Claim, pdf: bytes, outcome: ParseOutcome
) -> IngestResult:
    """Seals and stores the PDF, then writes the outcome in one READ COMMITTED transaction."""
    user_id = claim.user_id
    # Outside the ingest transaction, on an idle autocommit connection: the key commits on
    # its own, and the ingest transaction takes the profile lock first.
    with context.pool.connection() as conn:
        key = get_or_create_user_key(conn, context.settings, user_id)
    sealed = seal(key.dek, pdf, invoice_aad(InvoiceBlob.PDF, claim.invoice_id, user_id, key.dek_id))
    # Set before the put: a put that fails after Storage stored the object still leaves one.
    claim.blob.put_started = True
    context.store.put(claim.path, sealed)
    inject_fault("after_put")
    with context.pool.connection() as conn, read_committed_transaction(conn):
        result = ingest(
            conn,
            user_id=user_id,
            invoice_id=claim.invoice_id,
            outcome=outcome,
            key=key,
            storage_path=claim.path,
            now=claim.claimed_at,
            claimed_at=claim.claimed_at,
            fault=inject_fault,
        )
    inject_fault("after_commit")
    return result


def _error_fields(error: BaseException) -> dict[str, object]:
    """What may be logged about an error: its class and, from Postgres, its SQLSTATE."""
    sqlstate = error.sqlstate if isinstance(error, psycopg.Error) else None
    return {"error_type": type(error).__name__, "sqlstate": sqlstate}


def _recover(context: UploadContext, claim: _Claim, error: BaseException) -> None:
    """After a failure past the claim: mark the row ``failed`` / ``pdf_unprocessable`` (a
    retry parses it again) and delete this attempt's own blob, best effort.

    The mark succeeds only while the row is still this attempt's claim (``processing`` with
    its ``claimed_at``); a row committed or claimed again is left alone. The blob is deleted
    only if this attempt started a put and no row names it: a row that names it is this
    attempt's committed result (the failure came after the commit). Because the path is this
    attempt's own, the delete can never touch a retry's blob, whatever happened meanwhile. If
    the database cannot be reached, whether the ingest committed is unknown, so the blob stays;
    the orphan sweep removes it if no row names it."""
    logger.error("invoice upload failed", extra={"fields": _error_fields(error)})
    try:
        with context.pool.connection() as conn:
            mark_failed(conn, claim, ErrorCode.PDF_UNPROCESSABLE)
            named = _names_blob(conn, claim)
    except Exception as mark_error:  # logged; the request has failed already
        logger.error("invoice recovery failed", extra={"fields": _error_fields(mark_error)})
        return
    if claim.blob.put_started and not named:
        _delete_blob(context.store, claim.path)


def _names_blob(conn: Conn, claim: _Claim) -> bool:
    """True if the invoice row names this attempt's blob."""
    [(named,)] = conn.execute(_NAMES_BLOB, (claim.invoice_id, claim.user_id, claim.path))
    return bool(named)


def _delete_blob(store: InvoiceStore, path: str) -> None:
    """Deletes the blob if it exists; a Storage failure is logged (operation and status only)
    and left to the orphan sweep."""
    try:
        store.delete(path)
    except StorageError as error:
        fields = {"operation": "delete", "status": error.status_code, "code": error.code}
        logger.warning("invoice blob delete failed", extra={"fields": fields})
