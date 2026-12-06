"""The synthetic Zomato invoices, described as data. ``build_all`` turns them into files.

All names, numbers and IDs are made up. Amounts are integer paise.
"""

from dataclasses import replace
from datetime import datetime

from tests.fixtures.synth.generate import (
    SynthAddon,
    SynthCharge,
    SynthComponent,
    SynthInvoice,
    SynthItem,
)

from app.parsers.models import ChargeKind, DiscountFunder, ReviewReason
from app.parsers.timeutil import IST, Precision

_BASIC = SynthInvoice(
    order_id="7000000001",
    invoice_number="ZINV2204200001",
    printed_date="20 April 2022 01:15 PM",
    ordered_at=datetime(2022, 4, 20, 13, 15, tzinfo=IST),
    ordered_at_precision=Precision.MINUTE,
    items=(
        SynthItem("Chicken Dum Biryani", 1, 25000),
        SynthItem("Butter Naan", 2, 4500),
    ),
)

_LONG_NAMES = (
    "Paneer Butter Masala With Butter Naan And Raita Combo Meal",
    "Hyderabadi Chicken Dum Biryani Special Family Pack",
)

_TIP = SynthCharge("Delivery Partner Tip", 3000, ChargeKind.TIP)
_DONATION = SynthCharge("Feeding India Donation", 100, ChargeKind.DONATION)


def _discount(label: str, paise: int, funder: DiscountFunder) -> SynthCharge:
    return SynthCharge(label, -paise, ChargeKind.DISCOUNT, funder)


SPECS: dict[str, SynthInvoice] = {
    "zomato_basic": _BASIC,
    "zomato_qty_variants": replace(
        _BASIC,
        order_id="7000000002",
        invoice_number="ZINV2204200002",
        items=(
            SynthItem("Chicken Biryani", 3, 18000, variant="Half"),
            SynthItem("Chicken Biryani", 1, 31000, variant="Full"),
        ),
        charges=(SynthCharge("Packaging Charges", 1500, ChargeKind.PACKAGING),),
    ),
    "zomato_addons_combo": replace(
        _BASIC,
        order_id="7000000003",
        invoice_number="ZINV2204200003",
        items=(
            SynthItem("Paneer Pizza", 2, 29900, addons=(SynthAddon("Extra Cheese", 4900),)),
            SynthItem(
                "Family Meal Combo",
                1,
                34900,
                combo_components=(
                    SynthComponent("Butter Naan", 2),
                    SynthComponent("Dal Makhani", 1),
                ),
            ),
        ),
    ),
    "zomato_coupon_discount": replace(
        _BASIC,
        order_id="7000000004",
        invoice_number="ZINV2204200004",
        charges=(
            _discount("Restaurant Discount", 5000, DiscountFunder.MERCHANT),
            _discount("Zomato Discount", 2000, DiscountFunder.PLATFORM),
        ),
    ),
    "zomato_gold_zero_delivery": replace(
        _BASIC,
        order_id="7000000005",
        invoice_number="ZINV2204200005",
        charges=(SynthCharge("Delivery Charges", 0, ChargeKind.DELIVERY),),
    ),
    "zomato_tip_donation": replace(
        _BASIC,
        order_id="7000000006",
        invoice_number="ZINV2204200006",
        charges=(_TIP, _DONATION),
    ),
    # Odd prices so the total is not a whole rupee and "Round Off" is non-zero (-37 paise).
    "zomato_round_off": replace(
        _BASIC,
        order_id="7000000007",
        invoice_number="ZINV2204200007",
        items=(SynthItem("Masala Dosa", 3, 12050), SynthItem("Filter Coffee", 1, 6075)),
        round_to_rupee=True,
    ),
    "zomato_multipage": replace(
        _BASIC,
        order_id="7000000008",
        invoice_number="ZINV2204200008",
        items=tuple(
            SynthItem(f"Test Dish {number:02d}", 1, 10000 + number) for number in range(1, 15)
        ),
        pages=2,
    ),
    "zomato_wrapped_names": replace(
        _BASIC,
        order_id="7000000009",
        invoice_number="ZINV2204200009",
        items=tuple(SynthItem(name, 1, 40000) for name in _LONG_NAMES),
        wrap_item_names=True,
    ),
    # Hindi names (Noto Sans Devanagari) and a star standing in for an emoji: no vendored font
    # has emoji glyphs, so U+2605 (BLACK STAR, in DejaVu Sans) is used instead.
    "zomato_unicode_names": replace(
        _BASIC,
        order_id="7000000012",
        invoice_number="ZINV2204200012",
        items=(
            SynthItem("पनीर टिक्का", 1, 22000),
            SynthItem("दाल मखनी", 2, 18000),
            SynthItem("Chocolate Shake ★", 1, 15000),
        ),
    ),
    # The "Order ID:" label is printed with no value: the anchor exists, the field is missing.
    "zomato_missing_order_id": replace(
        _BASIC,
        order_id="",
        invoice_number="ZINV2204200010",
        review_reasons=(ReviewReason.MISSING_FIELD,),
    ),
    # "Handling Fee" is not in labels.CHARGE_LABELS, so it must be flagged, never guessed.
    "zomato_unknown_charge_label": replace(
        _BASIC,
        order_id="7000000011",
        invoice_number="ZINV2204200011",
        charges=(SynthCharge("Handling Fee", 2500, ChargeKind.OTHER),),
        review_reasons=(ReviewReason.UNKNOWN_CHARGE_LABEL,),
    ),
}
