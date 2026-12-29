"""Parse printed rupee amounts into integer paise. Money never touches float."""

import re
from decimal import ROUND_HALF_UP, Decimal

__all__ = [
    "MINUS_LOOKALIKES",
    "PRINTED_AMOUNT",
    "PRINTED_AMOUNT_WITH_PAISE",
    "PRINTED_UNROUNDED_AMOUNT",
    "MoneyParseError",
    "format_paise",
    "parse_money",
    "parse_money_or_none",
    "parse_unrounded_money_or_none",
]

PAISE_PER_RUPEE = 100


class MoneyParseError(ValueError):
    """Raised when text is not a recognisable rupee amount."""


# Every character that can stand for a minus sign in front of an amount: all Unicode "dash
# punctuation" (category Pd, Unicode 15.1 as shipped with Python 3.13) plus U+2212 MINUS SIGN.
# PDF text extraction emits many of these in place of an ASCII hyphen-minus, and each one must
# mean "negative": a dash read as anything else would flip the sign of a refund or discount.
# Spelled out (not computed at import) to keep start-up cheap; a test checks it equals the
# running Unicode database, so a Python upgrade that adds a dash fails loudly.
MINUS_LOOKALIKES = (
    "\u058a\u05be\u1400\u1806\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
    "\u2e17\u2e1a\u2e3a\u2e3b\u2e40\u2e5d\u301c\u3030\u30a0"
    "\ufe31\ufe32\ufe58\ufe63\uff0d\U00010ead"
)
_TO_ASCII_MINUS = str.maketrans(dict.fromkeys(MINUS_LOOKALIKES, "-"))

# U+20A8 RUPEE SIGN is the older "Rs" ligature some fonts still map the rupee to.
_CURRENCY_MARKER = r"(?:₹|\u20a8|Rs\.?|INR)"
# Pre-2010 Indian rupee fonts (e.g. "Rupee Foradian") put the rupee glyph on the backtick key,
# so text extracted from PDFs built with them shows "` 45.00". That is the only stand-in
# accepted. Any other symbol ("$5", "*5", a dash) is not evidence of a rupee amount, so it is
# rejected instead of being silently ignored.
_RUPEE_STAND_IN = r"`"
# Plain (1234), Western (1,234,567) or Indian (1,23,456) digit grouping. Each is its own
# alternative, so a mix such as "1,23.00" or "12,3456" is not an amount. Indian grouping
# puts the last three digits together and pairs before them.
_RUPEES = r"\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3}|\d+"
# A plain printed amount as an invoice shows it in a sentence or a totals row: digits with
# optional grouping and exactly two decimals if any ("14.16", "1,234.50", "189"). No sign and
# no currency marker; a regex fragment for callers that match whole lines.
PRINTED_AMOUNT = rf"(?:{_RUPEES})(?:\.\d{{2}})?"
# The same with the two decimals required ("14.16", "1,234.50"), as tables print every amount.
PRINTED_AMOUNT_WITH_PAISE = rf"(?:{_RUPEES})\.\d{{2}}"
# The same where the invoice may print the unrounded value, with a third decimal ("17.582").
PRINTED_UNROUNDED_AMOUNT = rf"(?:{_RUPEES})\.\d{{2,3}}"

_AMOUNT = re.compile(
    rf"""
    ^(?P<open_paren>\()?
    \s*(?P<sign_before>-)?
    \s*(?:{_CURRENCY_MARKER}|{_RUPEE_STAND_IN})?
    \s*(?P<sign_after>-)?
    \s*(?P<rupees>{_RUPEES})
    (?:\.(?P<decimals>\d{{1,3}}))?
    \s*(?P<close_paren>\))?$
    """,
    re.VERBOSE,
)


def parse_money(text: str) -> int:
    """Return the amount in paise, e.g. ``"₹1,23,456.50"`` -> ``12345650``.

    Parentheses mean a negative amount, as in accounting notation. Any Unicode dash means
    minus; a dash inside parentheses is a conflicting double negative and is rejected.
    Raises ``MoneyParseError`` for anything that is not exactly one amount in whole paise.
    """
    return _parse(text, max_decimals=2)


def _parse(text: str, *, max_decimals: int) -> int:
    match = _AMOUNT.match(text.translate(_TO_ASCII_MINUS).strip())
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
    if len(decimals) > max_decimals:
        raise MoneyParseError("too many decimals in money amount")
    amount = Decimal(f"{rupees}.{decimals}") * PAISE_PER_RUPEE
    paise = int(amount.quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return -paise if minus_count or parenthesised else paise


def parse_money_or_none(text: str) -> int | None:
    """Like ``parse_money``, but ``None`` for text that is not exactly one amount."""
    try:
        return parse_money(text)
    except MoneyParseError:
        return None


def parse_unrounded_money_or_none(text: str) -> int | None:
    """An amount that may carry a third decimal ("17.582"), rounded to the paisa (half up).

    Only for a cell known to print unrounded values: anywhere else a third decimal means the
    text was misread, which ``parse_money`` rejects.
    """
    try:
        return _parse(text, max_decimals=3)
    except MoneyParseError:
        return None


def format_paise(paise: int) -> str:
    """Display string for an amount in paise, e.g. ``25050`` -> ``"250.50"``.

    For reports only: storage and arithmetic stay in integer paise. Exact (Decimal, no float).
    """
    return f"{Decimal(paise) / PAISE_PER_RUPEE:.2f}"
