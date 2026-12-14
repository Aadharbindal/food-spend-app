"""Errors the ``app.db`` writers raise for a request's target row; the routers map them to
API errors."""

from __future__ import annotations

__all__ = ["InvoiceProcessing", "NotFound"]


class NotFound(Exception):
    """The target row does not exist for this user. Another user's row is the same answer as
    a missing one (404, never 403: that would confirm the ID exists)."""


class InvoiceProcessing(Exception):
    """The invoice is being processed, or changed while the request ran: try again."""
