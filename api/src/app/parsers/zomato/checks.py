"""Cross-checks of the printed tables, with exactly the rounding slack the layout needs.

Zomato computes with unrounded values and rounds each printed number to the paisa on its own.
Only the gross value is exact: a percentage discount has a fraction of a paisa, and so have the
net, the taxes and the Total that follow from it. So (each seen on real invoices):

- a row's net may differ from ``gross - discount`` by 1 paisa, and its Total from
  ``net + printed taxes`` by 1 paisa;
- a printed tax is within half a paisa of ``rate x net``, plus the tax on the 1 paisa the
  printed net may be off;
- a summary column may differ from the sum of its n printed rows by at most ``(n + 1) // 2``
  paise (n + 1 roundings), and not at all for a single row.

The summary gross must be the exact sum, and a row's CGST equals its SGST (intra-state GST is
split in two equal halves; the platform table prints no rate, so this is its only per-row tax
check). Any other difference is ``arithmetic_mismatch``; nothing is corrected.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from app.parsers.zomato.tables import MerchantTable, PlatformTable, TaxedRow, TotalsRow

__all__ = ["merchant_table_adds_up", "platform_table_adds_up", "round_off_limit"]

# Paise a row's printed net may differ from gross - discount, and its Total from net + taxes.
_ROW_SLACK = 1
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


def round_off_limit(row_count: int) -> int:
    """The most paise by which ``row_count`` rows that passed these checks can miss the printed
    totals: each row's net and Total, then the summary."""
    return row_count * 2 * _ROW_SLACK + _summary_slack(row_count)


def _row_adds_up(row: TaxedRow) -> bool:
    printed_tax = sum(cell.amount for cell in row.taxes)
    return (
        abs(row.net - row.gross + row.discount) <= _ROW_SLACK
        and len({cell.amount for cell in row.taxes}) == 1
        and all(
            _tax_fits(cell.amount, row.net, cell.rate_bp)
            for cell in row.taxes
            if cell.rate_bp is not None
        )
        and abs(row.total - row.net - printed_tax) <= _ROW_SLACK
    )


def _tax_fits(tax: int, net: int, rate_bp: int) -> bool:
    """``tax`` is ``rate`` times a net at most ``_ROW_SLACK`` off the printed one, rounded to the
    paisa (either way at exactly half)."""
    off = abs(tax * _BASIS_POINTS - net * rate_bp)
    return off * 2 <= _BASIS_POINTS + 2 * _ROW_SLACK * rate_bp


def _totals_add_up(totals: TotalsRow | None, rows: Sequence[TaxedRow]) -> bool:
    """A summary row against the rows it sums. A missing summary row is not a mismatch (the
    table is then unreadable, which is flagged as a missing field instead)."""
    if totals is None:
        return True
    slack = _summary_slack(len(rows))

    def fits(printed: int | None, amounts: Iterable[int]) -> bool:
        return printed is None or abs(printed - sum(amounts)) <= slack

    return (
        (totals.gross is None or totals.gross == sum(row.gross for row in rows))
        and fits(totals.discount, (row.discount for row in rows))
        and fits(totals.net, (row.net for row in rows))
        and fits(totals.total, (row.total for row in rows))
        and all(
            fits(printed, (row.taxes[column].amount for row in rows))
            for column, printed in enumerate(totals.taxes)
        )
    )


def _summary_slack(row_count: int) -> int:
    """Paise a rounded summary amount may differ from the sum of ``row_count`` rounded ones."""
    return 0 if row_count < 2 else (row_count + 1) // 2
