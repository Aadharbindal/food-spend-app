"""Which emails are about an order: who signs them and what their subject says. Nothing else that
reaches an account's address is read."""

from __future__ import annotations

from typing import Final

from app.parsers.swiggy.email_labels import SUBJECT as SWIGGY_SUBJECT

__all__ = ["ORDER_MAIL_DOMAINS", "is_order_subject"]

# The domains that sign the order emails of Swiggy and Toing (two real ones, 2027-01-02).
ORDER_MAIL_DOMAINS: Final = frozenset({"swiggy.in", "toingit.com"})


def is_order_subject(subject: str) -> bool:
    return SWIGGY_SUBJECT.fullmatch(subject) is not None
