# Swiggy and Toing: the bills and the order email

From 21 real bills (18 of 9 Toing orders, 3 of a Swiggy one) and one real email of each app, October to
December 2026. No real value is written here. Parser: `api/src/app/parsers/swiggy/`; made-up copies:
`api/tests/fixtures/synth/swiggy.py` and `swiggy_email.py`.

## The three bills

One PDF each, one page (842 x 1191 pt), producer `openhtmltopdf.com`, issued by Swiggy Limited. They
share the 15-digit order ID and the date (no time). **Their sum is not what the user paid**: coupons and
other discounts are on none of them, only in the order email (below).

| Bill | `doc_kind` | Logo | Rows |
|---|---|---|---|
| Food | `merchant_tax_invoice` | Toing; none for Swiggy | dishes, then always `Order Packing Charges` (may be 0) |
| Delivery | `delivery_fee_invoice` | Swiggy | `Delivery fee` |
| Fee | `platform_fee_invoice` | Toing; none for Swiggy | `Quick Mode Fee for Order (<order ID>)`, `Platform fee for Order (...)` |

"Toing" is only in the logo picture. `app.parsers.logos` knows both logos by the SHA-256 of their
pixels and adds a line `[logo toing]` or `[logo swiggy]` to the document. That line is a fingerprint
anchor, so a food bill with another logo is a new layout and goes to review.

## Above the table

Two columns, labels at x 35 and 453, values at 177 and 690 (fee bill 613), wrapped values 11 pt apart.
`columns.arrange` turns them into one line per field, left column first. Kept: the order ID, the date,
the restaurant's name, GSTIN (`-` when it has none), FSSAI number and city. Removed: the customer's name
and address (`Invoice To`, `Customer Address`, `Legal Name`), the delivery partner's name, all else.

The restaurant's address ends "..., city, STATE PIN" or "..., city, STATE" on 7 of 9 bills; only
then is the city known.

The fee bill prints no order ID here, only in its row.

## The table

- Food and delivery: `Sr No Description Unit Of Measure Quantity Unit Price Amount(Rs.) Discount Net
  Assessable Value(Rs.)`. The prices are without GST.
- Fee: a header of three lines, a row of three lines with the numbers on the middle one, an HSN column,
  and two net columns. Price, amount and discount have GST in them; the last column does not.
- A wrapped name has its numbers level with its middle (as on Zomato's). No real one wrapped so far.
- Then `Subtotal`, each tax with its rate, `Total taxes`, `Invoice Total`. Total taxes can be 1 paisa off
  the sum of the printed taxes (6 of 18 bills); it is kept as a derived `round_off` charge.
- Discounts seen: half of a delivery fee, and a whole platform fee (so that bill's total is 0).
- The unit price is rounded to the paisa, so 4 times it can be a paisa or two off the amount.
- Nothing below `Invoice Total` is kept.

## The order email

"Your Swiggy order was delivered on time", "Your Toing order was delivered superfast", printed to a PDF
from Gmail (`Skia/PDF`, 595 x 841 pt). `doc_kind` is `order_summary`: it is about the whole order and
outranks every bill. Both apps use one layout; the subject says which app it was.

- Head: subject, sender with the date of the email, `To:` with the user's email address.
- `₹<amount> saved with <name>` lines: what was saved. They are not always the bill's own discounts
  (free delivery is among them), so they count only when the bill leaves its discounts out and they
  explain the gap to the amount paid to the rupee. Toing's email needs that.
- `ORDER JOURNEY`: the restaurant's name, its address (may be cut short with "..."), the order's time
  without a year; then the customer's name, address and the time of delivery.
- `Order ID: <15 digits>`, `BILL DETAILS`: `<dish> x<quantity> ₹<amount>`, then the charges, then
  `Paid Via <method> ₹<amount>`. The page can end anywhere in between.
- Swiggy's prices have GST in them (`Platform fee with GST`, `Delivery Fee with GST | <distance>`). Toing's
  do not, and it prints `Taxes`. A discount is `- ₹<amount>`. The amount paid is rounded to the rupee.

`email_fields.arrange` makes one page of labelled lines of it. Not kept: the customer's name, address and
email address, the restaurant's address but for the city, the distance, the payment method, and all
below the amount paid.

Not seen yet: a tip, packaging, a second way of paying, a label on two lines. Their reading is a guess
that made-up emails test; an unknown charge is counted and goes to review.
