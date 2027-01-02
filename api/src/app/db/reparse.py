"""Re-parsing an order's invoices with the current parser (M2c-2 spec 6.8): the candidates, and
the apply step of ``fsa-jobs reparse`` (``app.jobs.reparse``).

The unit of work is one order: its sources (one for each ``OrderPart``) and the peers checked
against them are decided together. The job parses each invoice outside any transaction (a
snapshot replayed, or a held PDF parsed in the sandbox), then ``apply_reparse`` decides and
writes in one READ COMMITTED transaction under the profile and order locks:

1. the order must be as it was when the parses were gathered (``OrderChanged`` otherwise);
2. a corrected order (``corrected_at`` set) is never touched (``SKIPPED_CORRECTED``);
3. for each part (only the main one, when its source is about the whole order: ``covers_order``),
   the source is chosen by ingest's rule (``_choose_source``): a new parse takes
   over only when it ranks strictly better than the current source's stored rank (the first of
   equals, in the order's earlier ranking). Otherwise the current source stays: rebuilt from its
   own new parse if it was re-parsed, kept as it is (children and totals untouched) if it was
   not. A current source whose new parse ranks below its stored rank, with nothing strictly
   better, leaves the order as it is (``SKIPPED_WORSE``): a parser regression must not make an
   order worse;
4. the source (when rebuilt) and the comparable peers must fit the order (``fits_order``), and
   every other invoice must still name the order's ID and bill the same part (``NO_FIT``
   otherwise): a re-parse never moves an invoice to another order or part;
5. each invoice's parse fields are written (``app.db.invoice_fields``); one parsed from its PDF
   also gets the new snapshot, after its old one is deleted (the snapshot trigger keeps
   ``snapshot_status`` at ``stored`` while one exists); then the order is rebuilt from its
   source (``rebuild_order``), or, when the source was kept as it is, the peers are checked
   against it (``recheck_against_source``).

Candidate reads span every user, so they run as the jobs' login (``fsa_jobs``). Nothing here
logs: order contents are the user's personal data.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum, auto
from typing import Final, LiteralString

from app.crypto.keys import UserKey
from app.db.conflicts import review_status
from app.db.ingest import store_snapshot
from app.db.invoice_fields import PARSE_FIELD_ASSIGNMENTS, parse_field_params
from app.db.item_deletion import OrderChanged, lock_order
from app.db.order_children import (
    CurrentSource,
    OrderPart,
    SourceRank,
    covers_order,
    current_sources,
    enum_value,
    part_of,
    source_rank,
)
from app.db.paging import page_after
from app.db.pool import Conn, require_read_committed_transaction
from app.db.profiles import lock_live_profile
from app.db.rebuild import (
    NextSource,
    OrderState,
    fits_order,
    read_order_state,
    rebuild_order,
    recheck_against_source,
)
from app.parsers.models import ParsedInvoice
from app.parsers.pipeline import ParseOutcome

__all__ = [
    "OrderToReparse",
    "Reparsed",
    "ReparseResult",
    "apply_reparse",
    "count_unordered_old_invoices",
    "is_corrected",
    "old_invoice_ids",
    "orders_to_reparse",
]

# An invoice parsed by a parser that is no longer current. Only parsed and needs-review rows
# carry a parse (a parsed row always names its parser_version).
_OLD_INVOICE: LiteralString = """
  i.status in ('parsed', 'needs_review') and i.parser_version <> all(%(versions)s::text[])
"""
# Orders of live accounts only: a tombstoned account's data is the deletion's.
_ORDERS_TO_REPARSE: LiteralString = (
    """
select distinct i.order_id, i.user_id
from public.invoices i
join public.profiles p on p.id = i.user_id and p.tombstoned_at is null
where i.order_id is not null and i.order_id > %(after)s
  and (%(only)s::uuid is null or i.order_id = %(only)s::uuid)
  and"""
    + _OLD_INVOICE
    + """
order by i.order_id
limit %(limit)s
"""
)
_UNORDERED_OLD_INVOICES: LiteralString = (
    """
select count(*) from public.invoices i
join public.profiles p on p.id = i.user_id and p.tombstoned_at is null
where i.order_id is null and"""
    + _OLD_INVOICE
)
_OLD_INVOICE_IDS: LiteralString = (
    """
select i.id from public.invoices i
where i.order_id = %(order_id)s and i.user_id = %(user_id)s and"""
    + _OLD_INVOICE
)
_IS_CORRECTED: LiteralString = """
select corrected_at is not null from public.orders
where id = %(order_id)s and user_id = %(user_id)s
"""
_WRITE_PARSE_FIELDS: LiteralString = (
    "update public.invoices set"
    + PARSE_FIELD_ASSIGNMENTS
    + """
where id = %(invoice_id)s and user_id = %(user_id)s
"""
)
_DELETE_SNAPSHOT: LiteralString = """
delete from public.invoice_snapshots where invoice_id = %(invoice_id)s and user_id = %(user_id)s
"""
_SET_SNAPSHOT_STATUS: LiteralString = """
update public.invoices set snapshot_status = %(snapshot_status)s
where id = %(invoice_id)s and user_id = %(user_id)s
"""


@dataclass(frozen=True)
class OrderToReparse:
    order_id: uuid.UUID
    user_id: uuid.UUID


@dataclass(frozen=True)
class Reparsed:
    """One invoice of the order as the current parser reads it; ``part`` is the part of the order
    its stored parse bills. ``pdf_outcome`` is set when it
    was parsed from its held PDF: its new snapshot (or none, with the status saying why) then
    replaces the stored one."""

    invoice_id: uuid.UUID
    part: OrderPart
    invoice: ParsedInvoice
    pdf_outcome: ParseOutcome | None = None

    @property
    def rank(self) -> SourceRank:
        """How good a source the new parse is (``source_rank``)."""
        return source_rank(self.invoice.doc_kind.value, review_status(self.invoice.review_reasons))

    @property
    def covers_order(self) -> bool:
        return covers_order(self.invoice.doc_kind)

    @property
    def comparable(self) -> bool:
        """Whether the new parse is ``parsed``, so it is checked against the new source."""
        return review_status(self.invoice.review_reasons) == "parsed"


class ReparseResult(StrEnum):
    """What ``apply_reparse`` did. The values (``auto``: the member names in lower case) are the
    job's count names."""

    REPARSED = auto()
    SKIPPED_CORRECTED = auto()
    SKIPPED_WORSE = auto()
    NO_FIT = auto()
    # The order was deleted after its parses were gathered.
    ALREADY_GONE = auto()


def orders_to_reparse(
    conn: Conn,
    versions: frozenset[str],
    limit: int,
    *,
    after: uuid.UUID | None = None,
    only: uuid.UUID | None = None,
) -> list[OrderToReparse]:
    """Up to ``limit`` orders of live accounts with a parsed or needs-review invoice whose
    ``parser_version`` is none of ``versions``, in order id order, from after ``after`` (the
    last of the previous page; None for the first). ``only`` limits them to that one order."""
    params = {
        "versions": sorted(versions),
        "limit": limit,
        "after": page_after(after),
        "only": only,
    }
    rows = conn.execute(_ORDERS_TO_REPARSE, params).fetchall()
    return [OrderToReparse(order_id, user_id) for order_id, user_id in rows]


def count_unordered_old_invoices(conn: Conn, versions: frozenset[str]) -> int:
    """How many parsed or needs-review invoices of live accounts have no order and a
    ``parser_version`` none of ``versions`` (creating their order is ingest's job)."""
    [(count,)] = conn.execute(_UNORDERED_OLD_INVOICES, {"versions": sorted(versions)})
    return count


def old_invoice_ids(
    conn: Conn, user_id: uuid.UUID, order_id: uuid.UUID, versions: frozenset[str]
) -> frozenset[uuid.UUID]:
    """The order's parsed and needs-review invoices whose ``parser_version`` is none of
    ``versions``."""
    params = {"order_id": order_id, "user_id": user_id, "versions": sorted(versions)}
    return frozenset(invoice_id for (invoice_id,) in conn.execute(_OLD_INVOICE_IDS, params))


def is_corrected(conn: Conn, user_id: uuid.UUID, order_id: uuid.UUID) -> bool:
    """Whether the user corrected the order (``corrected_at`` set); False if it is gone."""
    row = conn.execute(_IS_CORRECTED, {"order_id": order_id, "user_id": user_id}).fetchone()
    return row is not None and bool(row[0])


def apply_reparse(
    conn: Conn,
    *,
    user_id: uuid.UUID,
    state: OrderState,
    parses: Iterable[Reparsed],
    key: UserKey,
) -> ReparseResult:
    """Applies the order's new parses (see the module docstring), in the caller's READ
    COMMITTED transaction, which it never commits. ``parses`` are best source first as the
    order ranked them before (``rebuild_candidates``) and must not be empty; ``key`` seals the
    new snapshots. Raises ``Tombstoned`` (the account is being deleted) or ``OrderChanged``
    (the order changed since ``state`` was read), and then writes nothing."""
    require_read_committed_transaction(conn, "apply_reparse")
    order_id = state.order_id
    lock_live_profile(conn, user_id)
    if not lock_order(conn, user_id, order_id):
        return ReparseResult.ALREADY_GONE
    if read_order_state(conn, user_id, order_id) != state:
        raise OrderChanged
    if is_corrected(conn, user_id, order_id):
        return ReparseResult.SKIPPED_CORRECTED
    parses = list(parses)
    currents = current_sources(conn, user_id, order_id)
    plans: list[_PartPlan] = []
    main = currents.get(OrderPart.MAIN)
    whole_order = main is not None and covers_order(main.doc_kind)
    for part in OrderPart:
        if whole_order and part is not OrderPart.MAIN:
            continue  # its fees are among the main source's lines
        of_part = [reparsed for reparsed in parses if reparsed.part is part]
        if not of_part:
            continue
        source = _choose_source(of_part, currents.get(part))
        if isinstance(source, _Worse):
            return ReparseResult.SKIPPED_WORSE
        rebuilt = source if isinstance(source, Reparsed) else None
        whole_order = rebuilt.covers_order if rebuilt is not None else whole_order
        peers = [p for p in of_part if p is not rebuilt and p.comparable]
        plans.append(_PartPlan(part, rebuilt, peers))
    if not _all_fit(state, plans, parses):
        return ReparseResult.NO_FIT
    for reparsed in parses:
        _write_reparsed(conn, user_id, reparsed, key)
    for plan in plans:
        peer_parses = tuple((peer.invoice_id, peer.invoice) for peer in plan.peers)
        if plan.rebuilt is not None:
            next_source = NextSource(plan.rebuilt.invoice_id, plan.rebuilt.invoice, peer_parses)
            rebuild_order(conn, user_id=user_id, state=state, source=next_source)
        else:  # the current source stays as it is: only the peers are checked against it
            recheck_against_source(
                conn, user_id=user_id, state=state, peers=peer_parses, part=plan.part
            )
    return ReparseResult.REPARSED


@dataclass(frozen=True)
class _PartPlan:
    """What the re-parse does with one part: the new source to rebuild it from (None when the
    current one is kept as it is), and the peers to check against its source."""

    part: OrderPart
    rebuilt: Reparsed | None
    peers: list[Reparsed]


class _Worse:
    """``_choose_source``'s answer when the order must be left as it is (``SKIPPED_WORSE``)."""


_WORSE: Final = _Worse()


def _choose_source(
    parses: list[Reparsed], current: CurrentSource | None
) -> Reparsed | CurrentSource | _Worse:
    """The source of one part after the re-parse, by ingest's rule:

    - with no current source (a part without children), the best new parse;
    - a new parse that ranks strictly better than the current source's stored rank (the first
      of equals: ``parses`` are in the order's earlier ranking);
    - otherwise the current source: its own new parse if it was re-parsed, unless that ranks
      below its stored rank (``_WORSE``: a regression leaves the order as it is); ``current``
      itself if it was not re-parsed (its children stay as they are).

    ``parses`` must not be empty."""
    # max keeps the first of equals: the order's earlier ranking breaks ties.
    best = max(parses, key=lambda reparsed: reparsed.rank)
    if current is None or best.rank > current.rank:
        return best
    own = next((p for p in parses if p.invoice_id == current.invoice_id), None)
    if own is None:
        return current
    return _WORSE if own.rank < current.rank else own


def _all_fit(state: OrderState, plans: list[_PartPlan], parses: list[Reparsed]) -> bool:
    """True if each part's new source and peers can be checked against the order
    (``fits_order``), and every other invoice still names the order's ID and bills the same part
    (one that needs review may lack other fields)."""
    for plan in plans:
        checked = plan.peers if plan.rebuilt is None else [plan.rebuilt, *plan.peers]
        if not all(fits_order(p.invoice, state, plan.part) for p in checked):
            return False
    return all(
        p.invoice.external_order_id == state.external_order_id
        and part_of(p.invoice.doc_kind) is p.part
        for p in parses
    )


def _write_reparsed(conn: Conn, user_id: uuid.UUID, reparsed: Reparsed, key: UserKey) -> None:
    """The invoice's new parse fields; for a parse of its PDF, also its new snapshot: the old
    snapshot is deleted before ``snapshot_status`` changes (the trigger keeps it ``stored``
    while one exists), and the new one is stored after (its insert needs ``stored``)."""
    invoice = reparsed.invoice
    ids = {"invoice_id": reparsed.invoice_id, "user_id": user_id}
    conn.execute(
        _WRITE_PARSE_FIELDS, parse_field_params(invoice, list(invoice.review_reasons)) | ids
    )
    outcome = reparsed.pdf_outcome
    if outcome is None:
        return
    conn.execute(_DELETE_SNAPSHOT, ids)
    conn.execute(
        _SET_SNAPSHOT_STATUS, ids | {"snapshot_status": enum_value(outcome.snapshot_status)}
    )
    if outcome.snapshot is not None:
        store_snapshot(conn, user_id, reparsed.invoice_id, outcome.snapshot, key)
