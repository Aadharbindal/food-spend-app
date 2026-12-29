import functools
import re
import sys
import unicodedata

import pytest

from app.parsers.money import (
    MINUS_LOOKALIKES,
    PRINTED_AMOUNT,
    MoneyParseError,
    format_paise,
    parse_money,
    parse_unrounded_money_or_none,
)


@pytest.mark.parametrize(
    ("text", "paise"),
    [
        ("₹1,234.50", 123450),
        ("Rs. 12", 1200),
        ("Rs12.5", 1250),
        ("INR 0.99", 99),
        ("-₹20.00", -2000),
        ("₹-20.00", -2000),
        ("(20.00)", -2000),
        ("₹1,23,456.50", 12345650),
        ("` 45.00", 4500),  # font renders the rupee sign as a stray glyph
        ("0", 0),
        ("−20.00", -2000),  # U+2212 minus
        ("−₹20.00", -2000),
        ("–₹5", -500),  # en dash
        ("—₹5", -500),  # em dash
        ("  ₹ 7  ", 700),
    ],
)
def test_parse_money_valid(text: str, paise: int) -> None:
    assert parse_money(text) == paise


@pytest.mark.parametrize(
    ("text", "paise"),
    [
        ("17.582", 1758),
        ("17.585", 1759),
        ("₹1,234.567", 123457),
        ("-17.585", -1759),
        ("14.16", 1416),
    ],
)
def test_parse_unrounded_money_rounds_to_the_paisa(text: str, paise: int) -> None:
    assert parse_unrounded_money_or_none(text) == paise


@pytest.mark.parametrize("text", ["17.5821", "x", "1.2.3"])
def test_parse_unrounded_money_takes_three_decimals_at_most(text: str) -> None:
    assert parse_unrounded_money_or_none(text) is None


@pytest.mark.parametrize(
    "text",
    [
        "",
        "abc",
        "12.345",
        "1.2.3",
        "₹",
        "--5",
        "(-5)",
        "(5",
        "5)",
        "−-5",
        "–−5",
        "₹₹5",
        "1,2,3",
        # Neither Western nor Indian digit grouping.
        "1,23.00",
        "12,3456.00",
        "1,23,4567.00",
        "1234,567.00",
        # Only the known rupee stand-in glyph may replace the currency marker (T2).
        "$5",
        "*5",
        "#5",
        "~5",
        "|5",
    ],
)
def test_parse_money_rejects(text: str) -> None:
    with pytest.raises(MoneyParseError):
        parse_money(text)


@functools.cache
def _all_minus_lookalikes() -> list[str]:
    """Every Unicode dash punctuation (Pd) character plus U+2212 MINUS SIGN, minus ASCII "-",
    computed from the running Python's Unicode database."""
    every_char = (chr(code_point) for code_point in range(sys.maxunicode + 1))
    return [
        ch
        for ch in every_char
        if ch != "-" and (unicodedata.category(ch) == "Pd" or ch == "\N{MINUS SIGN}")
    ]


def test_minus_lookalikes_cover_every_unicode_dash() -> None:
    assert sorted(MINUS_LOOKALIKES) == _all_minus_lookalikes()


@pytest.mark.parametrize("dash", _all_minus_lookalikes(), ids=lambda ch: f"U+{ord(ch):04X}")
def test_every_unicode_dash_means_negative(dash: str) -> None:
    """A dash in front of an amount is a minus sign; it is never a stray currency glyph (I1)."""
    assert parse_money(f"{dash}189.00") == -18900
    assert parse_money(f"₹{dash}189.00") == -18900
    assert parse_money(f"{dash}₹189.00") == -18900


@pytest.mark.parametrize("dash", ["-", *_all_minus_lookalikes()], ids=lambda ch: f"U+{ord(ch):04X}")
def test_a_dash_inside_parentheses_is_rejected_for_every_dash(dash: str) -> None:
    """Parentheses already mean negative, so a dash inside them is a conflicting double
    negative. Every dash is treated alike: none of them sneaks through as a currency glyph."""
    with pytest.raises(MoneyParseError):
        parse_money(f"({dash}5.00)")


@pytest.mark.parametrize(
    ("text", "paise"), [("(5.00)", -500), ("(₹5.00)", -500), ("(` 5.00)", -500)]
)
def test_parentheses_alone_mean_negative(text: str, paise: int) -> None:
    assert parse_money(text) == paise


def test_parse_money_never_uses_float() -> None:
    assert parse_money("0.29") == 29  # float would give 28.999...


@pytest.mark.parametrize(
    "text", ["14.16", "1,234.50", "1,234,567.00", "1,23,456.00", "12,34,567.00", "189", "0.99"]
)
def test_printed_amount_shape_matches_plain_amounts(text: str) -> None:
    assert re.fullmatch(PRINTED_AMOUNT, text)
    assert parse_money(text) >= 0


@pytest.mark.parametrize("text", ["14.1", "14.161", "-1.00", "₹1.00", "1.2.3", "abc", ""])
def test_printed_amount_shape_rejects_anything_else(text: str) -> None:
    assert re.fullmatch(PRINTED_AMOUNT, text) is None


@pytest.mark.parametrize(
    ("paise", "text"),
    [(25050, "250.50"), (0, "0.00"), (5, "0.05"), (-9600, "-96.00"), (123456789, "1234567.89")],
)
def test_format_paise_is_exact_two_decimals(paise: int, text: str) -> None:
    assert format_paise(paise) == text
