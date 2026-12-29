# Toing invoices: design

Date: 2026-12-29. Approved by the owner in chat ("Yes, build Toing").

## 1. What a Toing order looks like

Checked on 18 real PDFs of one user (9 orders). Swiggy Limited issues every bill, one page each:

| Bill | Logo | Holds | Seen |
|---|---|---|---|
| Food | Toing | dishes, `Order Packing Charges`, GST, the restaurant | 9 |
| Delivery | Swiggy | `Delivery fee`, GST, the delivery partner's name (personal data) | 6 |
| Quick mode | Toing | `Quick Mode Fee for Order (<id>)`, GST | 3 |

All bills of an order print the same 15-digit order ID. What the user paid is the sum of the
bills. The word "Toing" is never in the text: only the logo picture says it.

## 2. Decisions

1. **Platform is `swiggy`, brand is `toing`.** The delivery bill looks the same for a Swiggy order,
   so calling it Toing would be a guess. Orders are keyed `(user, swiggy, order id)`;
   `orders.brand` is `toing` as soon as one of the order's bills carries the Toing logo. The app
   shows the brand if there is one, else the platform.
2. **The logo is read when the PDF is opened.** `app.parsers.logos` knows the logos by the
   SHA-256 of their pixels. A known one becomes a text line, `[logo: toing]`, where it was printed,
   so the parser, the fingerprint and the stored snapshot (format v1, unchanged) all see it.
3. **A food bill without the Toing logo is not claimed as supported.** The logo is part of the
   layout fingerprint, so such a bill (a plain Swiggy one, unseen so far) goes to review.
4. **An order has parts.** `main` (Zomato's invoices, the food bill), `delivery` and `fee`. Each
   part has its own source invoice; ranking, conflicts, rebuild and re-parse work inside a part.
   Zomato orders have only `main`: each of Zomato's files is about the whole order.
   Added the same day: Zomato's file with only fees (`fee_invoice`) and its order summary
   (`order_summary`) are read too. The best file is the source: the summary, then the invoice with the
   food, then the fees alone. They never add up, so no fee counts twice. A file of a kind that was
   refused before is read again when the user uploads it again.
5. **Order fields** (date, restaurant, city) come from the main part; an order with only fee bills
   takes its date from the first of them.
6. **Completeness**: `complete` (Zomato combined or summary, or food and delivery), `merchant_only` (no
   delivery bill), and the new `fees_only` (the food bill is missing).
7. **Corrected orders**: a bill for a part the order does not have yet is still added; it changes
   no line and no field the user corrected. A second bill of a part it has attaches only.
8. **Deleting a bill** rebuilds its part from another copy, else removes that part's lines. The
   order goes when no part is left.
9. **New values** (one forward migration): platform `swiggy`, doc kinds `platform_fee_invoice` and
   `delivery_fee_invoice`, charge kind `quick_mode`, completeness `fees_only`, type `order_brand`.

## 3. Privacy

The layout has two columns, and redaction refuses lines with two columns. So the page is first
rearranged (`app.parsers.swiggy.columns`): the left column, then the right one, one line per field
with its wrapped value joined. Then the same allow-list redaction as Zomato's runs. The customer's
name and address and the delivery partner's name open blocks that are removed. Of the
restaurant's address only the city is kept, and only when the address ends "..., city, state [PIN]".
Everything under the totals row is dropped. A snapshot is stored only when all of that is proved.

## 4. Checks

Every row (`quantity x unit price = amount`, `amount - discount = net`), the subtotal, each tax
against its rate, `Total taxes` and `Invoice Total` must agree; otherwise the bill goes to review.
Unknown charges are kept as `other` and flagged. Tests use made-up bills only; the real 18 are
compared locally with hand-checked goldens (`samples/`, gitignored).

## 5. Not in this change

Plain Swiggy and Instamart bills (their PDFs are needed first).
