"""``DELETE /v1/orders/{id}`` writes: the user deletes one of their orders (M2c-1 spec 7.7).

Deleting the order row removes everything that hangs off it by cascade: its items and charges,
its invoices, their snapshots and feedback, and its correction audit. The children's source
foreign keys (``on delete no action``) hold, because the children go in the same statement.

The invoices' blobs cannot go in the transaction: their paths are collected before the delete
and returned, and the caller deletes the blobs after commit (``delete_blobs_best_effort``); a
blob left behind is the orphan sweep's.

Deletion is not a block list: the same invoice uploaded again later makes a new order.
"""

from __future__ import annotations

import uuid
from typing import Final, LiteralString

from app.db.errors import NotFound
from app.db.pool import Conn, read_committed_transaction, require_read_committed_transaction
from app.db.profiles import lock_live_profile
from app.db.security_events import record_security_event

__all__ = ["ORDER_DELETED_EVENT", "delete_locked_order", "delete_order"]

ORDER_DELETED_EVENT: Final = "order_deleted"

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
"""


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
    params = {"order_id": order_id, "user_id": user_id}
    with read_committed_transaction(conn):
        lock_live_profile(conn, user_id)
        if conn.execute(_LOCK_ORDER, params).fetchone() is None:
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
    those paths, for the caller to delete after its commit.

    The one way an order is deleted: ``delete_order``, and the invoice deletion when the order
    loses its last invoice that can rebuild it."""
    require_read_committed_transaction(conn, "delete_locked_order")
    params = {"order_id": order_id, "user_id": user_id}
    paths = [path for (path,) in conn.execute(_BLOB_PATHS, params)]
    conn.execute(_DELETE_ORDER, params)
    record_security_event(conn, ORDER_DELETED_EVENT, request_id, subject)
    return paths
