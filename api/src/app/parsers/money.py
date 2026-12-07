"""Parse printed rupee amounts into integer paise. Money never touches float."""

import re
from decimal import ROUND_HALF_UP, Decimal

__all__ = [
    "PRINTED_AMOUNT",
    "PRINTED_AMOUNT_WITH_PAISE",
    "MoneyParseError",
    "format_paise",
    "parse_money",
    "parse_money_or_none",
]

PAISE_PER_RUPEE = 100


class MoneyParseError(ValueError):
    """Raised when text is not a recognisable rupee amount."""


# PDF text extraction often emits these in place of an ASCII hyphen-minus:
# U+2212 MINUS SIGN, U+2013 EN DASH, U+2014 EM DASH. They must mean "negative".
_UNICODE_MINUS = str.maketrans({"−": "-", "–": "-", "—": "-"})

_CURRENCY_MARKER = r"(?:₹|Rs\.?|INR)"
# Some PDF fonts render the rupee sign as an arbitrary glyph (e.g. a backtick).
# Accept exactly one such non-alphanumeric glyph in front of the digits.
_STRAY_GLYPH = r"[^\w\s().,+\-]"
# Plain (1234), Western (1,234,567) or Indian (1,23,456) digit grouping.
_RUPEES = r"\d{1,3}(?:,\d{2,3})*|\d+"
# A plain printed amount as an invoice shows it in a sentence or a totals row: digits with
# optional grouping and exactly two decimals if any ("14.16", "1,234.50", "189"). No sign and
# no currency marker; a regex fragment for callers that match whole lines.
PRINTED_AMOUNT = rf"(?:{_RUPEES})(?:\.\d{{2}})?"
# The same with the two decimals required ("14.16", "1,234.50"), as tables print every amount.
PRINTED_AMOUNT_WITH_PAISE = rf"(?:{_RUPEES})\.\d{{2}}"

_AMOUNT = re.compile(
    rf"""
    ^(?P<open_paren>\()?
    \s*(?P<sign_before>-)?
    \s*(?:{_CURRENCY_MARKER}|{_STRAY_GLYPH})?
    \s*(?P<sign_after>-)?
    \s*(?P<rupees>{_RUPEES})
    (?:\.(?P<decimals>\d{{1,2}}))?
    \s*(?P<close_paren>\))?$
    """,
    re.VERBOSE,
)


def parse_money(text: str) -> int:
    """Return the amount in paise, e.g. ``"₹1,23,456.50"`` -> ``12345650``.

    Parentheses mean a negative amount, as in accounting notation.
    Raises ``MoneyParseError`` for anything that is not exactly one amount.
    """
    match = _AMOUNT.match(text.translate(_UNICODE_MINUS).strip())
    if match is None:
        raise MoneyParseError("not a recognisable money amount")

    sign_marks = [match["sign_before"], match["sign_after"]]
    minus_count = sum(mark is not None for mark in sign_marks)
    parenthesised = match["open_paren"] is not None
    if parenthesised != (match["close_paren"] is not None):
        raise MoneyParseError("unbalanced parentheses in money amount")
    if minus_count + parenthesised > 1:
        raise MoneyParseError("conflicting negative markers in money amount")

    rupees = match["rupees"].replace(",", "")
    decimals = match["decimals"] or "0"
    amount = Decimal(f"{rupees}.{decimals}") * PAISE_PER_RUPEE
    paise = int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -paise if minus_count or parenthesised else paise


def parse_money_or_none(text: str) -> int | None:
    """Like ``parse_money``, but ``None`` for text that is not exactly one amount."""
    try:
        return parse_money(text)
    except MoneyParseError:
        return None


def format_paise(paise: int) -> str:
    """Display string for an amount in paise, e.g. ``25050`` -> ``"250.50"``.

    For reports only: storage and arithmetic stay in integer paise. Exact (Decimal, no float).
    """
    return f"{Decimal(paise) / PAISE_PER_RUPEE:.2f}"
