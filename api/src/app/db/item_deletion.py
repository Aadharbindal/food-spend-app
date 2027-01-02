"""The user deletes one of their orders or invoices (M2c-1 spec 7.7 and 7.8).

``DELETE /v1/orders/{id}`` (``delete_order``):

Deleting the order row removes everything that hangs off it by cascade: its items and charges,
its invoices, their snapshots and feedback, and its correction audit. The children's source
foreign keys (``on delete no action``) hold, because the children go in the same statement.

The invoices' blobs cannot go in the transaction: their paths are collected before the delete
and returned, and the caller deletes the blobs after commit (``delete_blobs_best_effort``); a
blob left behind is the orphan sweep's.

Deletion is not a block list: the same invoice uploaded again later makes a new order.

``DELETE /v1/invoices/{id}`` (``plan_invoice_deletion``, then ``delete_invoice``): an invoice
that is no source of its order (or has no order) is deleted with its snapshot. Deleting the
source of a part (``OrderPart``) rebuilds that part from its next source
(``app.db.rebuild.rebuild_order``), which the caller chose and parsed beforehand, outside any
transaction; with none, that part goes, and the order too if it has no other part. An invoice about
the whole order is the source of all its parts, and each is rebuilt like that. The
plan is read without locks, so ``delete_invoice`` re-checks it under the locks and raises
``OrderChanged`` if an upload changed the order or the invoice meanwhile.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final, LiteralString

from app.db.errors import InvoiceProcessing, NotFound
from app.db.order_children import OrderPart, current_sources, parts_billed
from app.db.pool import Conn, read_committed_transaction, require_read_committed_transaction
from app.db.profiles import lock_live_profile
from app.db.rebuild import (
    NextSource,
    OrderState,
    read_order_state,
    rebuild_order,
    remove_part,
)
from app.db.security_events import record_security_event

__all__ = [
    "INVOICE_DELETED_EVENT",
    "ORDER_DELETED_EVENT",
    "InvoiceDeletionPlan",
    "InvoiceDeletionResult",
    "OrderChanged",
    "delete_invoice",
    "delete_locked_order",
    "delete_order",
    "lock_order",
    "plan_invoice_deletion",
]

ORDER_DELETED_EVENT: Final = "order_deleted"
INVOICE_DELETED_EVENT: Final = "invoice_deleted"

# FOR NO KEY UPDATE, as ingest and the correction lock it: they wait for the delete, or it
# waits for them.
_LOCK_ORDER: LiteralString = """
select id from public.orders
where id = %(order_id)s and user_id = %(user_id)s
for no key update
"""
_BLOB_PATHS: LiteralString = """
select storage_path from public.invoices
where order_id = %(order_id)s and user_id = %(user_id)s and storage_path is not null
order by storage_path
"""
_DELETE_ORDER: LiteralString = """
delete from public.orders where id = %(order_id)s and user_id = %(user_id)s
returning id
"""


def lock_order(conn: Conn, user_id: uuid.UUID, order_id: uuid.UUID) -> bool:
    """Locks the user's order until the caller's transaction ends (``FOR NO KEY UPDATE``, as
    ingest and the correction lock it). False when the user has no such order."""
    params = {"order_id": order_id, "user_id": user_id}
    return conn.execute(_LOCK_ORDER, params).fetchone() is not None


def delete_order(
    conn: Conn, *, user_id: uuid.UUID, order_id: uuid.UUID, subject: str, request_id: str
) -> list[str]:
    """Deletes the user's order with everything that hangs off it, in its own READ COMMITTED
    transaction on ``conn`` (idle, autocommit), after the profile lock that orders it against
    uploads and the account deletion. Returns the storage paths of the order's invoice blobs,
    for the caller to delete after the commit.

    Writes nothing when it raises:

    - ``Tombstoned``: the account is being deleted;
    - ``NotFound``: the user has no such order.
    """
    with read_committed_transaction(conn):
        lock_live_profile(conn, user_id)
        if not lock_order(conn, user_id, order_id):
            raise NotFound
        return delete_locked_order(
            conn, user_id=user_id, order_id=order_id, subject=subject, request_id=request_id
        )


def delete_locked_order(
    conn: Conn, *, user_id: uuid.UUID, order_id: uuid.UUID, subject: str, request_id: str
) -> list[str]:
    """Deletes an order the caller has locked, in the caller's READ COMMITTED transaction (it
    never commits): collects the storage paths of its invoices' blobs, deletes the order (the
    rest goes by cascade) and records ``order_deleted`` with the caller's subject hash. Returns
    those paths, for the caller to delete after its commit. ``NotFound`` (and no event) if the
    order is gone.

    The one way an order is deleted: ``delete_order``, and the invoice deletion when the order
    loses its last invoice that can rebuild it."""
    require_read_committed_transaction(conn, "delete_locked_order")
    params = {"order_id": order_id, "user_id": user_id}
    paths = [path for (path,) in conn.execute(_BLOB_PATHS, params)]
    if not conn.execute(_DELETE_ORDER, params).fetchall():
        raise NotFound
    record_security_event(conn, ORDER_DELETED_EVENT, request_id, subject)
    return paths


# --- one invoice ---------------------------------------------------------------------------


class OrderChanged(Exception):
    """The order or the invoice changed between the plan and its apply (an upload added or
    re-claimed an invoice, or the source moved): plan again."""

    def __init__(self) -> None:
        super().__init__("the order changed since the invoice deletion was planned")


@dataclass(frozen=True)
class InvoiceDeletionPlan:
    """What deleting the invoice will do, read without locks. ``uploaded_at`` is the claim the
    invoice was last uploaded under (pre-flight F6: a re-claim moves it); ``state`` is its
    order's (None without an order); ``parts`` are the parts of the order whose lines come from it,
    the main one first (empty: none do), and ``other_parts`` says whether the order has children
    besides."""

    invoice_id: uuid.UUID
    uploaded_at: datetime
    state: OrderState | None
    parts: tuple[OrderPart, ...]
    other_parts: bool


@dataclass(frozen=True)
class InvoiceDeletionResult:
    """What the committed deletion removed: the blob paths to delete after the commit, and
    whether the order went too."""

    blob_paths: list[str]
    order_deleted: bool


_INVOICE: LiteralString = """
select status::text, uploaded_at, order_id from public.invoices
where id = %(invoice_id)s and user_id = %(user_id)s
"""
# Ingest takes the profile lock before it writes the row, so under that lock this only waits
# for a mark_failed of an attempt that is already past its ingest.
_LOCK_INVOICE: LiteralString = _INVOICE + "for update"
_DELETE_INVOICE: LiteralString = """
delete from public.invoices where id = %(invoice_id)s and user_id = %(user_id)s
returning storage_path
"""


def _role(
    conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID, state: OrderState | None
) -> tuple[tuple[OrderPart, ...], bool]:
    """The parts of its order the invoice is the source of, and whether the order has other
    sources."""
    sources = {} if state is None else current_sources(conn, user_id, state.order_id)
    own = next((s for s in sources.values() if s.invoice_id == invoice_id), None)
    return parts_billed(own.doc_kind) if own else (), len(sources) > (own is not None)


def plan_invoice_deletion(
    conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID
) -> InvoiceDeletionPlan:
    """Reads (without locks) what deleting the user's invoice involves. ``NotFound`` when the
    user has no such invoice; ``InvoiceProcessing`` while an upload is processing it (deleting
    under a live upload would race its ingest)."""
    params = {"invoice_id": invoice_id, "user_id": user_id}
    row = conn.execute(_INVOICE, params).fetchone()
    if row is None:
        raise NotFound
    status, uploaded_at, order_id = row
    if status == "processing":
        raise InvoiceProcessing
    state = None if order_id is None else read_order_state(conn, user_id, order_id)
    parts, other_parts = _role(conn, user_id, invoice_id, state)
    return InvoiceDeletionPlan(invoice_id, uploaded_at, state, parts, other_parts)


def delete_invoice(
    conn: Conn,
    *,
    plan: InvoiceDeletionPlan,
    sources: Sequence[NextSource],
    user_id: uuid.UUID,
    subject: str,
    request_id: str,
) -> InvoiceDeletionResult:
    """Applies the plan in one READ COMMITTED transaction on ``conn`` (idle, autocommit):

    1. the profile lock, then the order's lock;
    2. the invoice and its order must be as planned (``OrderChanged`` otherwise);
    3. a source invoice: its parts are rebuilt from ``sources`` (the next source of each and the
       peers it is checked against, see ``rebuild_order``), then the invoice is deleted; a part
       without one goes with it, or the whole order when it has no part left;
    4. any other invoice is deleted, and its order too if it was the order's last invoice;
    5. ``invoice_deleted`` is recorded (and ``order_deleted`` when the order went).

    Writes nothing when it raises (``Tombstoned``, ``NotFound``, ``OrderChanged``)."""
    state = plan.state
    with read_committed_transaction(conn):
        lock_live_profile(conn, user_id)
        if state is not None:
            lock_order(conn, user_id, state.order_id)
        _recheck(conn, plan, user_id)
        order_deleted = state is not None and _order_goes(plan, state, rebuilt=bool(sources))
        if state is not None and order_deleted:
            paths = delete_locked_order(
                conn,
                user_id=user_id,
                order_id=state.order_id,
                subject=subject,
                request_id=request_id,
            )
        else:
            if state is not None:
                _replace_lines(conn, user_id, state, plan.parts, sources)
            paths = _delete_one(conn, user_id, plan.invoice_id)
        record_security_event(conn, INVOICE_DELETED_EVENT, request_id, subject)
    return InvoiceDeletionResult(paths, order_deleted)


def _replace_lines(
    conn: Conn,
    user_id: uuid.UUID,
    state: OrderState,
    parts: Sequence[OrderPart],
    sources: Sequence[NextSource],
) -> None:
    """Takes the deleted invoice's lines out of the order: each part is rebuilt from its next
    source, or removed without one."""
    rebuilt = {part for s in sources for part in parts_billed(s.invoice.doc_kind)}
    # The lines name the deleted invoice, so they are all of its own part.
    if parts and parts[0] not in rebuilt:
        remove_part(conn, user_id, state.order_id, parts[0])
    for source in sources:
        rebuild_order(conn, user_id=user_id, state=state, source=source)


def _order_goes(plan: InvoiceDeletionPlan, state: OrderState, *, rebuilt: bool) -> bool:
    """True if the order goes with the invoice: all of the order's lines are its and nothing can
    rebuild them, or it is the order's last invoice."""
    last_part = bool(plan.parts) and not plan.other_parts
    return (last_part and not rebuilt) or len(state.invoices) == 1


def _recheck(conn: Conn, plan: InvoiceDeletionPlan, user_id: uuid.UUID) -> None:
    """Under the locks: ``NotFound`` if the invoice is gone, ``OrderChanged`` if it is being
    processed or was uploaded again (pre-flight F6), or its order's invoices or source moved."""
    params = {"invoice_id": plan.invoice_id, "user_id": user_id}
    row = conn.execute(_LOCK_INVOICE, params).fetchone()
    if row is None:
        raise NotFound
    status, uploaded_at, _ = row
    if status == "processing" or uploaded_at != plan.uploaded_at:
        raise OrderChanged
    state = None if plan.state is None else read_order_state(conn, user_id, plan.state.order_id)
    role = _role(conn, user_id, plan.invoice_id, state)
    if state != plan.state or role != (plan.parts, plan.other_parts):
        raise OrderChanged


def _delete_one(conn: Conn, user_id: uuid.UUID, invoice_id: uuid.UUID) -> list[str]:
    """Deletes the invoice (its snapshot and feedback go by cascade); its blob path, if any."""
    params = {"invoice_id": invoice_id, "user_id": user_id}
    [(path,)] = conn.execute(_DELETE_INVOICE, params)
    return [] if path is None else [path]
