"""``fsa-jobs reparse [--order <id>]``: bring invoices parsed by an older parser up to the
current one, without ever overwriting a user's correction (spec 6.8).

Candidates are the orders of live accounts with a parsed or needs-review invoice whose
``parser_version`` is not a current parser's (``current_parser_versions``; equality, not
semver), listed in pages of ``--batch-size`` by order id; with ``--order``, only that order.
Each order is handled on its own:

1. Read without locks, on a pooled connection that goes back before any parse: the order's
   state, whether it is corrected (then it is skipped at once, ``skipped_corrected``), the
   invoices that can be re-parsed (``rebuild_candidates``: a snapshot, or a PDF held at the
   run's clock; when none of them is old, it is skipped at once, ``skipped_no_source``) and
   the user's key.
2. Parse each of them, outside any transaction: the snapshot replayed through the parser, or
   the held PDF read from Storage and parsed in the sandbox when there is no snapshot, or it has
   no city: snapshots made before ``zomato-invoice-2.6.0`` never do. A pooled connection
   is held only while a snapshot is read.
3. Apply in one READ COMMITTED transaction (``app.db.reparse.apply_reparse``), which re-checks
   under the profile and order locks that the order is as step 1 read it.

Counts:

- per order: ``reparsed``; ``skipped_corrected``; ``skipped_worse`` (the current source's
  new parse ranks below its stored rank and nothing ranks strictly better: the source is chosen
  by ingest's rule, see ``app.db.reparse``); ``no_fit`` (a new parse names another order, or
  the new source cannot be an order's source); ``skipped_no_source`` (none of its old invoices
  can be re-parsed); ``skipped_tombstoned`` and ``already_gone`` (the account's deletion
  started, or the order was deleted, after the listing); ``failed`` (a snapshot that does not
  replay, a PDF that does not parse, sealed data that does not open, or the order changed under
  the run: the order is left as it was, for the next run); ``would_reparse`` (a dry run: each
  candidate that step 1 does not already settle; a dry run parses nothing and takes no lock);
- per invoice: ``no_source``, each of the order's parsed or needs-review invoices with neither a
  snapshot nor a held PDF (re-parsing needs one of them), counted as found, also when the
  order then fails;
  ``no_order``, each old invoice with no order (left alone: creating an order is ingest's job;
  not counted with ``--order``).

An order whose every invoice was re-parsed drops out of the candidates. One with an invoice
that has no source stays one; each later run counts it again and writes nothing.

Logs carry error classes only (``for_each_item``): never an invoice's contents or its PDF.
"""

from __future__ import annotations

import functools
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from app.crypto.keys import UserKey, UserKeyMissing, get_user_key
from app.db.order_children import OrderPart
from app.db.pool import read_committed_transaction
from app.db.profiles import Tombstoned
from app.db.rebuild import (
    Candidate,
    OrderState,
    read_order_state,
    rebuild_candidates,
    replay_snapshot,
)
from app.db.reparse import (
    OrderToReparse,
    Reparsed,
    ReparseResult,
    apply_reparse,
    count_unordered_old_invoices,
    is_corrected,
    old_invoice_ids,
    orders_to_reparse,
)
from app.jobs.runner import SKIPPED_TOMBSTONED, Job, JobContext, for_each_item, keyset_pages
from app.parsers.models import FileKind
from app.parsers.registry import current_parser_versions
from app.parsers.sandbox import SandboxLimits, parse_mail_sandboxed, parse_pdf_sandboxed
from app.storage import InvoiceStore
from app.storage.held import read_held_pdf

__all__ = [
    "NO_ORDER",
    "NO_SOURCE",
    "REPARSE_FAULT_POINTS",
    "SKIPPED_NO_SOURCE",
    "WOULD_REPARSE",
    "PdfParseFailed",
    "inject_fault",
    "reparse",
    "reparse_job",
]

NO_SOURCE: Final = "no_source"
NO_ORDER: Final = "no_order"
SKIPPED_NO_SOURCE: Final = "skipped_no_source"
WOULD_REPARSE: Final = "would_reparse"
# Where ``inject_fault`` is called: after the parses, before the apply transaction.
REPARSE_FAULT_POINTS: Final = ("before_apply",)


def inject_fault(point: str) -> None:
    """Fault-injection hook, called at each of ``REPARSE_FAULT_POINTS``. It does nothing; tests
    replace it to change the order between the parses and the apply."""


class PdfParseFailed(Exception):
    """A held PDF did not parse to an invoice in the sandbox (counted ``failed``)."""

    def __init__(self) -> None:
        super().__init__("a held invoice pdf did not parse to an invoice")


@dataclass(frozen=True)
class _Gathered:
    """What step 1 read: the order's state, the user's key and the invoices it can re-parse
    (best source first, at least one of them old), with the ids of its old invoices."""

    state: OrderState
    key: UserKey
    candidates: list[Candidate]
    old_ids: frozenset[uuid.UUID]


def reparse(context: JobContext, counts: Counter[str], order_id: uuid.UUID | None = None) -> None:
    """Re-parses every candidate order (only ``order_id`` when given), page by page. A dry run
    reads each one as a real run would before parsing and counts what it can tell without
    parsing (``skipped_corrected``, ``skipped_no_source`` with its ``no_source`` invoices,
    ``already_gone``), and ``would_reparse`` for the rest. See the module docstring."""
    versions = current_parser_versions()
    now = context.clock()
    store = context.require_store()
    if order_id is None:
        with context.pool.connection() as conn:
            unordered = count_unordered_old_invoices(conn, versions)
        if unordered:
            counts[NO_ORDER] += unordered
    handler = _classify_order if context.dry_run else _reparse_order
    handle = functools.partial(handler, context, store, now, versions, counts)
    pages = keyset_pages(
        context,
        lambda conn, limit, after: orders_to_reparse(
            conn, versions, limit, after=after, only=order_id
        ),
        key=lambda order: order.order_id,
    )
    for page in pages:
        for_each_item(page, handle, counts)


def _classify_order(
    context: JobContext,
    store: InvoiceStore,
    now: datetime,
    versions: frozenset[str],
    counts: Counter[str],
    order: OrderToReparse,
) -> str:
    """A dry run's count for one order: step 1 only (reads, no parse, no lock)."""
    del store  # a dry run reads nothing from Storage
    gathered = _gather(context, order, now, versions, counts)
    return gathered if isinstance(gathered, str) else WOULD_REPARSE


def _reparse_order(
    context: JobContext,
    store: InvoiceStore,
    now: datetime,
    versions: frozenset[str],
    counts: Counter[str],
    order: OrderToReparse,
) -> str:
    """Re-parses one order (steps 1 to 3) and returns its count name. Its ``no_source``
    invoices are added to ``counts`` as they are found, so they are reported even when the
    order then fails. An error propagates (``for_each_item`` counts it ``failed``)."""
    gathered = _gather(context, order, now, versions, counts)
    if isinstance(gathered, str):
        return gathered
    parses: list[Reparsed] = []
    for candidate in gathered.candidates:
        reparsed = _parse(context, store, gathered.key, order.user_id, candidate)
        if reparsed is None:
            counts[NO_SOURCE] += 1
        else:
            parses.append(reparsed)
    return _apply(context, order, gathered, parses)


def _gather(
    context: JobContext,
    order: OrderToReparse,
    now: datetime,
    versions: frozenset[str],
    counts: Counter[str],
) -> _Gathered | str:
    """Step 1, on one pooled connection: what the order's re-parse needs, or the order's count
    name when there is nothing to parse (it is gone, corrected, or none of its old invoices has
    a snapshot or a held PDF). Adds the order's ``no_source`` invoices to ``counts``.
    ``UserKeyMissing`` when there is something to re-parse but no key to open it (ingest
    sealed it under one)."""
    user_id, order_id = order.user_id, order.order_id
    with context.pool.connection() as conn:
        state = read_order_state(conn, user_id, order_id)
        if state is None:
            return ReparseResult.ALREADY_GONE.value
        if is_corrected(conn, user_id, order_id):
            return ReparseResult.SKIPPED_CORRECTED.value
        candidates = rebuild_candidates(conn, user_id, state, None, now)
        old_ids = old_invoice_ids(conn, user_id, order_id, versions)
        candidate_ids = {candidate.invoice_id for candidate in candidates}
        sourceless = [
            invoice_id
            for invoice_id, status, _ in state.invoices
            if status in ("parsed", "needs_review") and invoice_id not in candidate_ids
        ]
        if sourceless:
            counts[NO_SOURCE] += len(sourceless)
        if not old_ids & candidate_ids:
            return SKIPPED_NO_SOURCE
        key = get_user_key(conn, context.settings, user_id)
    if key is None:
        raise UserKeyMissing
    return _Gathered(state, key, candidates, old_ids)


def _parse(
    context: JobContext,
    store: InvoiceStore,
    key: UserKey,
    user_id: uuid.UUID,
    candidate: Candidate,
) -> Reparsed | None:
    """Step 2 for one invoice: its snapshot replayed, or its held PDF parsed in the sandbox when
    there is no snapshot or it has no city; None when neither is there any more (the snapshot was
    deleted, or the blob is gone). A snapshot that does not open or parse raises, and so does a
    PDF without a snapshot to fall back on."""
    replayed = None
    if candidate.has_snapshot:
        with context.pool.connection() as conn:
            invoice = replay_snapshot(conn, user_id, candidate.invoice_id, key)
        if invoice is not None:
            replayed = Reparsed(candidate.invoice_id, candidate.part, invoice)
            knows_city = invoice.merchant is not None and invoice.merchant.city is not None
            if knows_city or candidate.part is not OrderPart.MAIN:  # a fee bill has no city
                return replayed
    if candidate.pdf_path is None:
        return replayed
    pdf = read_held_pdf(store, key, user_id, candidate.invoice_id, candidate.pdf_path)
    if pdf is None:
        return replayed
    limits = SandboxLimits(timeout_s=context.settings.parse_timeout_seconds)
    parse = parse_pdf_sandboxed if candidate.file_kind is FileKind.PDF else parse_mail_sandboxed
    outcome = parse(pdf, limits)
    if outcome.invoice is not None:
        return Reparsed(candidate.invoice_id, candidate.part, outcome.invoice, outcome)
    if replayed is None:
        raise PdfParseFailed
    return replayed


def _apply(
    context: JobContext, order: OrderToReparse, gathered: _Gathered, parses: list[Reparsed]
) -> str:
    """Step 3: the parses applied in one transaction, unless none of the order's old invoices
    was re-parsed after all (its blob was gone: ``skipped_no_source``)."""
    if not any(reparsed.invoice_id in gathered.old_ids for reparsed in parses):
        return SKIPPED_NO_SOURCE
    inject_fault("before_apply")
    try:
        with context.pool.connection() as conn, read_committed_transaction(conn):
            result = apply_reparse(
                conn, user_id=order.user_id, state=gathered.state, parses=parses, key=gathered.key
            )
    except Tombstoned:
        return SKIPPED_TOMBSTONED
    return result.value


def reparse_job(order_id: uuid.UUID | None = None) -> Job:
    """The ``reparse`` job, limited to ``order_id`` when given (``--order``)."""
    return Job(
        "reparse",
        functools.partial(reparse, order_id=order_id),
        changes=frozenset({ReparseResult.REPARSED.value}),
        uses_store=True,
    )
