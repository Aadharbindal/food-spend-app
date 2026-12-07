"""Cross-checks of the printed tables, with exactly the rounding slack the layout needs.

Zomato rounds each printed tax amount to the paisa but computes a row's Total, and each summary
row's tax, from the UNROUNDED tax (seen in 4 of 5 samples). So, with every printed tax within
half a paisa of its exact value:

- a row's Total may differ from ``net + printed taxes`` by at most 1 paisa (three roundings of at
  most half a paisa each, and the difference is a whole number of paise);
- a summary row's tax column may differ from the sum of the n printed row taxes by at most
  ``(n + 1) // 2`` paise (n + 1 roundings), and not at all for a single row.

Everything else must add up exactly: net = gross - discount, every summary amount and Total
column is the plain sum of the rows above it, a printed tax rate must give the printed tax to
within half a paisa, and a row's CGST equals its SGST (intra-state GST is split in two equal
halves; the platform table prints no rate, so this is its only per-row tax check). Any other
difference is ``arithmetic_mismatch``; nothing is corrected.
"""

from __future__ import annotations

from collections.abc import Sequence

from app.parsers.zomato.tables import MerchantTable, PlatformTable, TaxedRow, TotalsRow

__all__ = ["ROW_TOTAL_SLACK", "merchant_table_adds_up", "platform_table_adds_up"]

# Paise a row's printed Total may differ from its net plus its printed taxes.
ROW_TOTAL_SLACK = 1
_BASIS_POINTS = 10_000


def merchant_table_adds_up(table: MerchantTable) -> bool:
    """Every row, ``Item(s) Total`` over the items and ``Total Value`` over all rows."""
    rows = (*table.items, *table.charges)
    return (
        all(_row_adds_up(row) for row in rows)
        and _totals_add_up(table.items_total, table.items)
        and _totals_add_up(table.merchant_total, rows)
    )


def platform_table_adds_up(table: PlatformTable) -> bool:
    return all(_row_adds_up(row) for row in table.rows) and _totals_add_up(table.total, table.rows)


def _row_adds_up(row: TaxedRow) -> bool:
    printed_tax = sum(cell.amount for cell in row.taxes)
    return (
        row.net == row.gross - row.discount
        and len({cell.amount for cell in row.taxes}) == 1
        and all(
            _within_half_paisa(cell.amount, row.net, cell.rate_bp)
            for cell in row.taxes
            if cell.rate_bp is not None
        )
        and abs(row.total - row.net - printed_tax) <= ROW_TOTAL_SLACK
    )


def _within_half_paisa(tax: int, net: int, rate_bp: int) -> bool:
    """``tax`` is ``net * rate`` rounded to the paisa (either way at exactly half)."""
    return abs(tax * _BASIS_POINTS - net * rate_bp) * 2 <= _BASIS_POINTS


def _totals_add_up(totals: TotalsRow | None, rows: Sequence[TaxedRow]) -> bool:
    """A summary row against the rows it sums. A missing summary row is not a mismatch (the
    table is then unreadable, which is flagged as a missing field instead)."""
    if totals is None:
        return True
    slack = _summary_tax_slack(len(rows))
    taxes_add_up = all(
        abs(printed - sum(row.taxes[column].amount for row in rows)) <= slack
        for column, printed in enumerate(totals.taxes)
    )
    return (
        taxes_add_up
        and totals.net == sum(row.net for row in rows)
        and totals.total == sum(row.total for row in rows)
        and (totals.gross is None or totals.gross == sum(row.gross for row in rows))
        and (totals.discount is None or totals.discount == sum(row.discount for row in rows))
    )


def _summary_tax_slack(row_count: int) -> int:
    """Paise a summary tax may differ from the sum of ``row_count`` rounded row taxes."""
    return 0 if row_count < 2 else (row_count + 1) // 2
