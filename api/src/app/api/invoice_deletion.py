"""The flow behind ``DELETE /v1/invoices/{id}`` (M2c-1 spec 7.8 and 7.11 "Rebuild").

Each attempt (at most ``MAX_ATTEMPTS``):

1. Plan without locks (``plan_invoice_deletion``): 404 ``not_found`` for a missing or foreign
   invoice, 409 ``invoice_processing`` while an upload processes it.
2. For each part of its order the invoice is the source of (all of them for one about the whole
   order, until such a one is found again), choose the part's next source: the first
   rebuild candidate (``rebuild_candidates``, best first) that parses to an invoice of it. A
   snapshot is replayed through the parser; when it has none, or it parses to another order, a
   held PDF is decrypted and parsed in the sandbox, under the upload admission gate (full: 429
   ``rate_limited``) and parse limiter. No pooled connection is held while it parses. The part's
   other comparable invoices are parsed the same way, to be checked for conflicts against the
   new source (``rebuild_order``); one that cannot be read keeps its flag.
3. Apply in one transaction (``delete_invoice``), which re-checks under the locks that nothing
   changed since step 1. If an upload changed the order meanwhile (``OrderChanged``), the
   attempt is repeated once, and then the answer is 409 ``invoice_processing``.
4. After the commit, the removed blobs are deleted, best effort (the orphan sweep keeps any).

A candidate that cannot rebuild the order (its PDF's parse fails, it names another order, its
blob is gone from Storage) is skipped; with none left the part goes with the invoice, and the order
when it has no other part. A
fault that may pass or that points at a bug (a parse timeout, a Storage or database error, a key
or blob that does not open, a stored snapshot that no longer replays) is a 500 and changes
nothing: an order is never deleted because a rebuild failed by chance.

Logs carry error classes and codes only: never the invoice's contents or its PDF.
"""

from __future__ import annotations

import logging
import uuid
from typing import Final

from fastapi.concurrency import run_in_threadpool

from app.api.errors import ApiErrorCode, error_for
from app.api.held_pdf import open_held_pdf, sealed_data_must_open
from app.api.state import RequestContext
from app.api.upload import busy, parse_in_a_slot
from app.crypto.keys import UserKey, UserKeyMissing, get_user_key
from app.db.errors import InvoiceProcessing, NotFound
from app.db.item_deletion import (
    InvoiceDeletionPlan,
    InvoiceDeletionResult,
    OrderChanged,
    delete_invoice,
    plan_invoice_deletion,
)
from app.db.order_children import OrderPart, covers_order
from app.db.rebuild import (
    Candidate,
    NextSource,
    OrderState,
    SnapshotReplayFailed,
    fits_order,
    rebuild_candidates,
    replay_snapshot,
)
from app.identity import Caller, subject_hash
from app.parsers.document import SnapshotFormatError
from app.parsers.models import FileKind, ParsedInvoice
from app.parsers.pipeline import ErrorCode
from app.storage import delete_blobs_best_effort

__all__ = ["DELETION_FAULT_POINTS", "MAX_ATTEMPTS", "delete_invoice_flow", "inject_fault"]

logger = logging.getLogger(__name__)

# The first attempt, and one more after an upload changed the order meanwhile.
MAX_ATTEMPTS: Final = 2
# Where ``inject_fault`` is called: after the next source is chosen, before the transaction.
DELETION_FAULT_POINTS: Final = ("before_apply",)


def inject_fault(point: str) -> None:
    """Fault-injection hook, called at each of ``DELETION_FAULT_POINTS``. It does nothing;
    tests replace it to change the order between the plan and its apply."""


async def delete_invoice_flow(
    context: RequestContext, caller: Caller, invoice_id: uuid.UUID
) -> None:
    """Deletes the caller's invoice (see the module docstring)."""
    _, subject = subject_hash(context.settings, caller.email)
    for _ in range(MAX_ATTEMPTS):
        plan = await run_in_threadpool(_plan, context, caller.user_id, invoice_id)
        sources = await _next_sources(context, caller.user_id, plan)
        try:
            result = await run_in_threadpool(
                _apply, context, plan, sources, caller.user_id, subject
            )
        except OrderChanged:
            continue
        await run_in_threadpool(delete_blobs_best_effort, context.store, result.blob_paths)
        return
    raise error_for(ApiErrorCode.INVOICE_PROCESSING)


def _plan(
    context: RequestContext, user_id: uuid.UUID, invoice_id: uuid.UUID
) -> InvoiceDeletionPlan:
    try:
        with context.pool.connection() as conn:
            return plan_invoice_deletion(conn, user_id, invoice_id)
    except NotFound:
        raise error_for(ApiErrorCode.NOT_FOUND) from None
    except InvoiceProcessing:
        raise error_for(ApiErrorCode.INVOICE_PROCESSING) from None


def _apply(
    context: RequestContext,
    plan: InvoiceDeletionPlan,
    sources: list[NextSource],
    user_id: uuid.UUID,
    subject: str,
) -> InvoiceDeletionResult:
    inject_fault("before_apply")
    try:
        with context.pool.connection() as conn:
            return delete_invoice(
                conn,
                plan=plan,
                sources=sources,
                user_id=user_id,
                subject=subject,
                request_id=context.request_id,
            )
    except NotFound:  # deleted by another request meanwhile
        raise error_for(ApiErrorCode.NOT_FOUND) from None


# --- choosing the next source --------------------------------------------------------------


async def _next_sources(
    context: RequestContext, user_id: uuid.UUID, plan: InvoiceDeletionPlan
) -> list[NextSource]:
    """The next source of each part the planned invoice is the source of, for those that have
    one."""
    sources: list[NextSource] = []
    for part in plan.parts:
        source = await _next_source(context, user_id, plan, part)
        if source is not None:
            sources.append(source)
            if covers_order(source.invoice.doc_kind):  # so the other parts have no lines
                break
    return sources


async def _next_source(
    context: RequestContext, user_id: uuid.UUID, plan: InvoiceDeletionPlan, part: OrderPart
) -> NextSource | None:
    """The rebuild of one part: its first candidate that parses to an invoice of it, and its other
    comparable invoices that do, to check against it. None when nothing can rebuild the part."""
    state = plan.state
    if state is None:
        return None
    found = await run_in_threadpool(_candidates_and_key, context, user_id, state, plan, part)
    if found is None:
        return None
    candidates, key = found
    # What each candidate parsed to, so no candidate is parsed twice.
    parsed: dict[uuid.UUID, ParsedInvoice | None] = {}

    async def fitting(candidate: Candidate) -> ParsedInvoice | None:
        if candidate.invoice_id not in parsed:
            parsed[candidate.invoice_id] = await _fitting(context, user_id, candidate, key, state)
        return parsed[candidate.invoice_id]

    for candidate in candidates:
        invoice = await fitting(candidate)
        if invoice is None:
            continue
        peers: list[tuple[uuid.UUID, ParsedInvoice]] = []
        for peer in candidates:
            if peer is not candidate and peer.comparable:
                peer_invoice = await fitting(peer)
                if peer_invoice is not None:
                    peers.append((peer.invoice_id, peer_invoice))
        return NextSource(candidate.invoice_id, invoice, tuple(peers))
    return None


def _candidates_and_key(
    context: RequestContext,
    user_id: uuid.UUID,
    state: OrderState,
    plan: InvoiceDeletionPlan,
    part: OrderPart,
) -> tuple[list[Candidate], UserKey] | None:
    """The rebuild candidates, and the user's key that opens their snapshots and PDFs; None
    when there is no candidate. A candidate exists only for a user with a key (ingest sealed
    it), so a missing key is a 500."""
    with context.pool.connection() as conn:
        candidates = rebuild_candidates(
            conn, user_id, state, plan.invoice_id, context.clock(), part
        )
        if not candidates:
            return None
        with sealed_data_must_open():  # a key that does not unwrap, or none
            key = get_user_key(conn, context.settings, user_id)
            if key is None:
                raise UserKeyMissing
    return candidates, key


async def _fitting(
    context: RequestContext,
    user_id: uuid.UUID,
    candidate: Candidate,
    key: UserKey,
    state: OrderState,
) -> ParsedInvoice | None:
    """The invoice of the order the candidate parses to today: from its snapshot, else from
    its held PDF; None when neither gives one that fits the order (``fits_order``)."""
    if candidate.has_snapshot:
        invoice = await run_in_threadpool(_replayed, context, user_id, candidate, key)
        if invoice is not None and fits_order(invoice, state, candidate.part):
            return invoice
    if candidate.pdf_path is None:
        return None
    pdf = await run_in_threadpool(
        open_held_pdf, context.store, key, user_id, candidate.invoice_id, candidate.pdf_path
    )
    invoice = None if pdf is None else await _parse_held(context, pdf, candidate.file_kind)
    fits = invoice is not None and fits_order(invoice, state, candidate.part)
    return invoice if fits else None


def _replayed(
    context: RequestContext, user_id: uuid.UUID, candidate: Candidate, key: UserKey
) -> ParsedInvoice | None:
    """The candidate's snapshot replayed; None when it has none (any more). A snapshot that
    exists but does not replay is a 500 (review M4): a parser regression must never make the
    order look unrebuildable and get it deleted."""
    try:
        with sealed_data_must_open(), context.pool.connection() as conn:
            return replay_snapshot(conn, user_id, candidate.invoice_id, key)
    except (SnapshotFormatError, SnapshotReplayFailed) as error:
        fields = {"error_type": type(error).__name__}
        logger.error("invoice snapshot could not be replayed", extra={"fields": fields})
        raise error_for(ApiErrorCode.INTERNAL_ERROR) from None


async def _parse_held(
    context: RequestContext, content: bytes, kind: FileKind
) -> ParsedInvoice | None:
    """The held file parsed in the sandbox, admitted and limited like an upload's parse. One
    that timed out or crashed may pass: it is a 500, never a reason to delete the order."""
    # No await between the check and the take: on the event loop that makes them one step.
    if not context.admission.try_enter():
        raise busy(context.settings)
    try:
        outcome = await parse_in_a_slot(context, content, kind)
    finally:
        context.admission.leave()
    if outcome.error_code is ErrorCode.PDF_UNPROCESSABLE:
        fields = {"error_code": outcome.error_code.value}
        logger.error("next source pdf could not be parsed", extra={"fields": fields})
        raise error_for(ApiErrorCode.INTERNAL_ERROR)
    return outcome.invoice
