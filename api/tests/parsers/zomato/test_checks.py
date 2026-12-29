"""How far printed numbers may be apart: every one is rounded on its own from unrounded values.

The cases are the differences seen on real invoices, and the first amount beyond each of them.
"""

from decimal import Decimal

import pytest

from app.parsers.models import TaxComponent
from app.parsers.zomato.checks import merchant_table_adds_up, round_off_limit
from app.parsers.zomato.tables import ItemRow, MerchantTable, TaxCell, TotalsRow

RATE_BP = 250


def item(gross: int, discount: int, net: int, tax: int, total: int) -> ItemRow:
    taxes = (
        TaxCell("CGST (INR)", TaxComponent.CGST, RATE_BP, tax),
        TaxCell("SGST (INR)", TaxComponent.SGST, RATE_BP, tax),
    )
    return ItemRow("Dosa", gross, discount, net, taxes, total, Decimal(1), False, False)


def table(items: list[ItemRow], **printed: int) -> MerchantTable:
    """A table whose summary rows are the plain sums, except for the ``printed`` amounts."""

    def total_of(field: str) -> int:
        return sum(getattr(row, field) for row in items)

    tax = printed.get("tax", sum(row.taxes[0].amount for row in items))
    net, total = printed.get("net", total_of("net")), printed.get("total", total_of("total"))
    gross = printed.get("gross", total_of("gross"))
    discount = printed.get("discount", total_of("discount"))
    return MerchantTable(
        items=tuple(items),
        charges=(),
        items_total=TotalsRow(gross, discount, net, (tax, tax), total),
        merchant_total=TotalsRow(None, None, net, (tax, tax), total),
        readable=True,
    )


PLAIN = item(24000, 9600, 14400, 360, 15120)


@pytest.mark.parametrize(
    ("row", "accepted"),
    [
        pytest.param(PLAIN, True, id="exact"),
        # The discount was rounded on its own, so net is 1 paisa off gross - discount.
        pytest.param(item(24000, 9600, 14401, 360, 15121), True, id="net-1-paisa-off"),
        pytest.param(item(24000, 9600, 14402, 360, 15122), False, id="net-2-paise-off"),
        # 2.5% of the printed net is 359.475 or 359.525: half a paisa plus the tax on 1 paisa.
        pytest.param(item(14379, 0, 14379, 360, 15099), True, id="tax-0.525-above"),
        pytest.param(item(14381, 0, 14381, 359, 15100), True, id="tax-0.525-below"),
        pytest.param(item(14382, 0, 14382, 359, 15100), False, id="tax-0.55-below"),
    ],
)
def test_row_rounding(row: ItemRow, accepted: bool) -> None:
    assert merchant_table_adds_up(table([row])) is accepted


@pytest.mark.parametrize("column", ["discount", "net", "total", "tax"])
def test_summary_columns_may_differ_by_their_rows_rounding(column: str) -> None:
    exact = 2 * {"discount": 9600, "net": 14400, "total": 15120, "tax": 360}[column]
    for off, accepted in ((-2, False), (-1, True), (0, True), (1, True), (2, False)):
        assert merchant_table_adds_up(table([PLAIN, PLAIN], **{column: exact + off})) is accepted


def test_a_single_row_equals_its_summary_exactly() -> None:
    assert not merchant_table_adds_up(table([PLAIN], total=15121))


def test_summary_gross_is_never_rounded() -> None:
    assert not merchant_table_adds_up(table([PLAIN, PLAIN], gross=48001))


def test_round_off_limit_grows_with_the_rows() -> None:
    assert [round_off_limit(rows) for rows in (1, 2, 3)] == [2, 5, 8]
