import pytest

from app.parsers.money import MoneyParseError, parse_money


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
