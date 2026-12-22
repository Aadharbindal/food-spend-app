"""``fsa-jobs rewrap-keys``: re-wrap every user's DEK under the active master key (spec 6.9), so
the owner can rotate the master key without breaking any encrypted data.

The owner adds the new master key to ``INVOICE_MASTER_KEYS``, makes it ``ACTIVE_MASTER_KID``
(new DEKs are wrapped under it from then on), and runs this job with the old key still in the
keyring. Once a run ends with nothing failed, no row names the old kid and its key can be
removed; the runbook gives the order of the steps.

Candidates are the ``user_keys`` rows whose ``master_key_id`` is not the active kid, listed in
pages of ``--batch-size`` by user id. Each one is re-wrapped in its own short READ COMMITTED
transaction (``app.crypto.keys.rewrap_user_key``: row locked ``FOR UPDATE``, unwrapped under its
own kid, wrapped under the active one). The DEK and its ``dek_id`` never change, so every PDF
and snapshot sealed under it still opens. Running it again does nothing more.

Counts, one per candidate:

- ``rewrapped``: the key is now wrapped under the active kid;
- ``already_active``: another run re-wrapped it, or the account was deleted, after the listing;
  nothing is written;
- ``failed``: the row's kid is not in the keyring, or its key does not unwrap the row (logged by
  error class only); the row is left as it was;
- ``would_rewrap``: on a dry run, each candidate. A dry run takes no row lock and unwraps
  nothing, so a key whose kid is missing from the keyring is counted here too.
"""

from __future__ import annotations

import uuid
from collections import Counter
from typing import Final

from app.crypto.keys import rewrap_user_key, user_keys_to_rewrap
from app.db.pool import read_committed_transaction
from app.jobs.runner import Job, JobContext, for_each_item, keyset_pages

__all__ = ["ALREADY_ACTIVE", "REWRAPPED", "REWRAP_KEYS", "WOULD_REWRAP", "rewrap_keys"]

REWRAPPED: Final = "rewrapped"
ALREADY_ACTIVE: Final = "already_active"
WOULD_REWRAP: Final = "would_rewrap"


def rewrap_keys(context: JobContext, counts: Counter[str]) -> None:
    """Re-wraps every key not on the active kid, page by page; on a dry run counts them
    (``would_rewrap``)."""
    active = context.settings.active_master_kid
    pages = keyset_pages(
        context,
        lambda conn, limit, after: user_keys_to_rewrap(conn, active, limit, after),
        key=lambda user_id: user_id,
    )
    for page in pages:
        if context.dry_run:
            counts[WOULD_REWRAP] += len(page)
        else:
            for_each_item(page, lambda user_id: _rewrap_one(context, user_id), counts)


def _rewrap_one(context: JobContext, user_id: uuid.UUID) -> str:
    """Re-wraps one user's key in a transaction of its own. An error propagates (rolled back,
    so nothing changed; ``for_each_item`` counts it ``failed``)."""
    with context.pool.connection() as conn, read_committed_transaction(conn):
        rewrapped = rewrap_user_key(conn, context.settings, user_id)
    return REWRAPPED if rewrapped else ALREADY_ACTIVE


REWRAP_KEYS: Final = Job("rewrap-keys", rewrap_keys, changes=frozenset({REWRAPPED}))
