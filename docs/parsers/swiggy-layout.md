# Swiggy bill layout (Toing orders)

From 18 real bills of one user (9 orders, November and December 2026). No real value is written here.
Parser: `api/src/app/parsers/swiggy/`; made-up copies: `api/tests/fixtures/synth/swiggy.py`.

## The three bills

One PDF each, one page (842 x 1191 pt), producer `openhtmltopdf.com`, issued by Swiggy Limited. They
share the 15-digit order ID and the date (no time). What the user paid is their sum.

| Bill | `doc_kind` | Logo | Rows |
|---|---|---|---|
| Food | `merchant_tax_invoice` | Toing | dishes, then always `Order Packing Charges` (may be 0) |
| Delivery | `delivery_fee_invoice` | Swiggy | `Delivery fee` |
| Quick mode | `platform_fee_invoice` | Toing | `Quick Mode Fee for Order (<order ID>)` |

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
- No discount has been seen; the column is read and checked all the same.
- Nothing below `Invoice Total` is kept.
