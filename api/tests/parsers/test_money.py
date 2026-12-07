import re

import pytest

from app.parsers.money import PRINTED_AMOUNT, MoneyParseError, format_paise, parse_money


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
    "text",
    ["", "abc", "12.345", "1.2.3", "₹", "--5", "(-5)", "(5", "5)", "−-5", "–−5", "₹₹5", "1,2,3"],
)
def test_parse_money_rejects(text: str) -> None:
    with pytest.raises(MoneyParseError):
        parse_money(text)


def test_parse_money_never_uses_float() -> None:
    assert parse_money("0.29") == 29  # float would give 28.999...


@pytest.mark.parametrize("text", ["14.16", "1,234.50", "1,23,456.00", "189", "0.99"])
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
