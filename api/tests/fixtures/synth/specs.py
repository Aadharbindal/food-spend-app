"""The synthetic Zomato invoices, described as data. ``build_all`` turns them into files.

They mirror the variations seen in the real invoices (see docs/parsers/zomato-layout.md). All
names, numbers and IDs are made up. Amounts are integer paise.
"""

from dataclasses import replace

from tests.fixtures.synth.generate import (
    PACKAGING,
    PLAIN_PACKAGING,
    PLATFORM_FEE,
    SynthCharge,
    SynthFee,
    SynthInvoice,
    SynthItem,
    SynthMerchant,
    ist_date,
)

from app.parsers.models import ChargeKind, ReviewReason

_SINGLE = SynthInvoice(
    order_id="8000000001",
    ordered_on=ist_date(2026, 10, 1),
    items=(SynthItem("Masala Dosa", 1, 24000, discount=9600, variant="Large"),),
    merchant=SynthMerchant(gstin=None, state=None),
)

# Net 189.00 and 81.00 at 2.5% give an exact tax of x.xx5: each printed tax rounds down half a
# paisa, so each row Total is 1 paisa above net + printed taxes, and the Item(s) Total tax is 1
# paisa above the sum of the printed row taxes. Both are within the rounding slack.
_ROUNDING_ITEMS = (
    SynthItem("Veg Thali", 1, 21000, discount=2100),
    SynthItem("Masala Chaas", 2, 9000, discount=900),
)

SPECS: dict[str, SynthInvoice] = {
    # One item, name and numbers on one line, restaurant without GST registration.
    "zomato_single_item": _SINGLE,
    # Wrapped names: numbers between two lines (continuation after the numbers), numbers on the
    # middle of three lines, and the variant alone on the continuation line.
    "zomato_wrapped_names": replace(
        _SINGLE,
        order_id="8000000002",
        merchant=SynthMerchant(),
        items=(
            SynthItem(
                "Hyderabadi Chicken Dum Biryani Family Pack",
                1,
                45000,
                discount=4500,
                printed_lines=("Hyderabadi Chicken Dum", "Biryani Family Pack"),
            ),
            SynthItem(
                "Paneer Butter Masala With Naan And Raita Combo",
                2,
                59800,
                discount=5980,
                printed_lines=("Paneer Butter Masala", "With Naan And Raita", "Combo"),
            ),
            SynthItem(
                "Veg Club Sandwich",
                1,
                21000,
                discount=8000,
                variant="Half",
                printed_lines=("Veg Club Sandwich", "(Half)"),
            ),
        ),
    ),
    # Several items, plus the packaging charge whose label wraps around its numbers.
    "zomato_packaging_charge": replace(
        _SINGLE,
        order_id="8000000003",
        merchant=SynthMerchant(),
        items=(
            SynthItem("Plain Naan", 4, 8000, discount=800),
            SynthItem("Dal Fry", 1, 14000, discount=1600),
            SynthItem("Jeera Rice", 1, 12000),
        ),
        charges=(PACKAGING,),
    ),
    # A second platform-fee row ("Pay on delivery fee") and no discount anywhere. Its platform
    # settled line prints the rarer inline "₹14.16" form; every other fixture prints the
    # dominant real form (no ₹ in the sentence, the glyph extracted as a line of its own).
    "zomato_pay_on_delivery": replace(
        _SINGLE,
        order_id="8000000004",
        merchant=SynthMerchant(),
        items=(SynthItem("Mango Lassi", 2, 26000),),
        fees=(PLATFORM_FEE, SynthFee("Pay on delivery fee", 300, ChargeKind.PAYMENT_FEE)),
        rupee_inline=True,
    ),
    "zomato_rounding_one_paisa": replace(
        _SINGLE, order_id="8000000005", merchant=SynthMerchant(), items=_ROUNDING_ITEMS
    ),
    # The first row Total is 2 paisa above net + printed taxes: more than rounding explains.
    "zomato_rounding_two_paisa": replace(
        _SINGLE,
        order_id="8000000006",
        merchant=SynthMerchant(),
        items=_ROUNDING_ITEMS,
        first_row_total_skew=1,
        review_reasons=(ReviewReason.ARITHMETIC_MISMATCH,),
    ),
    # The settled sentences lack the order ID: the only place it is printed.
    "zomato_missing_order_id": replace(
        _SINGLE,
        order_id="",
        review_reasons=(ReviewReason.MISSING_FIELD,),
    ),
    # "Restaurant Handling Charge" is not in labels.CHARGE_LABELS: flagged, never guessed.
    "zomato_unknown_charge_label": replace(
        _SINGLE,
        order_id="8000000008",
        charges=(SynthCharge(("Restaurant Handling Charge",), 2000, ChargeKind.OTHER),),
        review_reasons=(ReviewReason.UNKNOWN_CHARGE_LABEL,),
    ),
    # Hindi names (Noto Sans Devanagari) and a star standing in for an emoji: no vendored font
    # has emoji glyphs, so U+2605 (BLACK STAR, in DejaVu Sans) is used instead.
    "zomato_unicode_names": replace(
        _SINGLE,
        order_id="8000000009",
        merchant=SynthMerchant(),
        items=(
            SynthItem("पनीर टिक्का", 1, 22000, discount=2200),
            SynthItem("दाल मखनी", 2, 36000),
            SynthItem("Vanilla Shake ★", 1, 15000),
        ),
    ),
    # Only the merchant invoice (page 1): parsed as MERCHANT_TAX_INVOICE.
    "zomato_merchant_only": replace(
        _SINGLE,
        order_id="8000000010",
        merchant=SynthMerchant(),
        charges=(PACKAGING,),
        with_platform_page=False,
    ),
    # The newer platform page: bracketed order ID and date, and a Total with three decimals
    # (14.90 + 18% = 17.582), of which the user paid 17.58.
    "zomato_unrounded_platform_total": replace(
        _SINGLE,
        order_id="8000000011",
        fees=(SynthFee("Platform fee", 1490, ChargeKind.PLATFORM),),
        bracketed_platform_ref=True,
    ),
    # The merchant table header wrapped over three lines, and packaging without its note.
    "zomato_wrapped_table_header": replace(
        _SINGLE,
        order_id="8000000012",
        merchant=SynthMerchant(),
        charges=(PLAIN_PACKAGING,),
        bracketed_platform_ref=True,
        wrapped_merchant_header=True,
    ),
}

# Files with a bill of the delivery partner, or with no food in them. One order for the files
# that could be of one order, so the tests can put them together.
_FEES = replace(
    _SINGLE,
    order_id="8000000020",
    with_merchant_page=False,
    fees=(SynthFee("Platform fee", 1490, ChargeKind.PLATFORM),),
    bracketed_platform_ref=True,
)
FEE_SPECS: dict[str, SynthInvoice] = {
    "zomato_platform_fee_only": _FEES,  # 3 of 73 invoices in the second real batch
    "zomato_fees_only": replace(_FEES, delivery_fee=3570),
    "zomato_delivery_fee_only": replace(_FEES, delivery_fee=3570, with_platform_page=False),
    "zomato_all_three_bills": replace(
        _FEES, delivery_fee=3570, with_merchant_page=True, merchant=SynthMerchant()
    ),
}
