"""Keyset paging by a UUID key, the one idiom every paged candidate query uses.

A job reads its candidates page by page in key order, each page "after" the last key of the
previous one (``app.jobs.runner.keyset_pages``). A query writes ``key > %(after)s`` and takes
``page_after(after)``: on the first page (``after`` None) that is ``FIRST_PAGE``, below every
UUID, so one predicate serves every page.
"""

from __future__ import annotations

import uuid
from typing import Final

__all__ = ["FIRST_PAGE", "page_after"]

# Below every UUID: the first page starts here.
FIRST_PAGE: Final = uuid.UUID(int=0)


def page_after(after: uuid.UUID | None) -> uuid.UUID:
    """The key a page starts after: the last key of the previous page, or ``FIRST_PAGE``."""
    return FIRST_PAGE if after is None else after
