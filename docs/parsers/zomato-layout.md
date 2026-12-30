# Zomato invoice layout

Based on **5 real Zomato invoices** from one city over two months (Oct–Nov 2026), studied locally
(`samples/invoices/zomato/`, gitignored). No real name, address, number or restaurant appears in
this document; values below are placeholders. Each fact is marked with how many samples show it
(`5/5` = every sample). Anything seen in fewer samples, or not at all, is listed as a variation or
an open question, and the parser fails closed on it (status `needs_review`).

The parser is `app.parsers.zomato.invoice.ZomatoInvoiceParser`; every printed label it relies on
lives in `app.parsers.zomato.labels`. Synthetic fixtures in `api/tests/fixtures/synth/` mirror
this layout with fake data (CI has no real samples).

## Second batch: 73 invoices of another user (Dec 2026)

Read locally, like the first (gitignored, never copied). 70 hold both pages and 3 only the
platform-fee page (a `fee_invoice`, see "Document variants"). `zomato-invoice-2.4.0` read 10 of the 70 in
full. `2.5.0` reads all 70, and their totals, items, quantities, discounts, taxes, fees, dates and
order IDs equal the printed ones in a comparison that does not use the parser. What was new:

| Seen | What | How it is read |
|---|---|---|
| 60/70 | page 2 prints its row `Total`, table `Total` and settled amount **unrounded**, with three decimals (`17.582`) | rounded to the paisa; only in those cells, a third decimal anywhere else is unreadable |
| 60/70 | page 2's sentence ends `against Order id (<order id>) dated (YYYY-MM-DD)`, without a full stop | a second wording of `SETTLED_PATTERN`; the two are never mixed |
| 9/70 | `Restaurant GSTIN:` with nothing after it | no GSTIN, not flagged; flagged when the next line is not a known label (it may be the value) |
| 4/70 | the merchant table header wrapped over three lines (`CGST CGST SGST SGST` above, `(Rate) (INR) (Rate) (INR)` below) | `WRAPPED_MERCHANT_TABLE_HEADER`; same columns, a fingerprint of its own |
| 1/70 | `Restaurant Packaging Charge` without its note | `packaging` |
| 6/70 | 1-paisa differences in net, discount and the summary rows | see Arithmetic |

The counts marked `n/5` below are the first batch's.

## The document (5/5)

- One PDF = **one order**, two GST tax invoices, one per page (5/5):
  1. page 1: the **merchant invoice**, issued by Eternal Limited (formerly Zomato Limited) as the
     e-commerce operator **on behalf of the restaurant** (GST Section 9(5));
  2. page 2: Eternal's own **platform-fee invoice** (platform fee and similar fees).
- Pages are US Letter (612 × 792 pt), producer `GPL Ghostscript 9.55.0`, text is extractable
  (5/5). Page 1 uses 7.5 pt text, page 2 uses 9 pt text (5/5).
- Both pages print `ETERNAL LIMITED (FORMERLY KNOWN AS ZOMATO LIMITED)` (5/5): these words are the
  Zomato markers used by detection (`ZOMATO_MARKERS`).
- Parsed as one `ParsedInvoice` with `doc_kind = combined`. Grand total = what the user paid =
  merchant `Total Value` + platform `Total`.

## Page 1: merchant invoice

Top to bottom (5/5, same positions in every sample):

| Line | Content | Use |
|---|---|---|
| `Tax Invoice` / `ORIGINAL FOR RECIPIENT` | titles | – |
| `Tax Invoice on behalf of -` | literally a dash, no name (5/5) | anchor |
| `Legal Entity Name: <owner's personal name>` | the restaurant proprietor | **dropped** (data minimisation) |
| `Restaurant Name: <name>` | one line in 5/5 | merchant name (flagged if it wraps or shares a word with the customer name) |
| `Restaurant Address: <free text, one line>` | ends `, <city>` on all 75 real food orders | only the city is kept: up to three words of letters after the last comma. The rest is **dropped**; without a readable city the whole line is, and the city is `None` (never flagged) |
| `Restaurant GSTIN: <GSTIN>` or `UNREGISTERED` | UNREGISTERED in 3/5; printed 5/5 | GSTIN, `None` when unregistered; state from its 2-digit code; a missing line is `missing_field` |
| `Restaurant FSSAI: <14 digits>` | printed 5/5 | FSSAI; a missing line is `missing_field` |
| `Invoice No.: <alphanumeric>` | | not used; line dropped by redaction |
| `Invoice Date: DD/MM/YYYY` | date only | fallback order date |
| `Customer Name: <name>` | customer block start | **redacted** |
| `Delivery Address: <free text>` | may wrap onto more lines | **redacted** |
| `State name and Place of Supply: <state> (<code>)` | customer block end; the **customer's** state | reduced to its label |
| `HSN Code: 996331` / `Service Description: Restaurant Service` | | dropped (not allow-listed) |

### Merchant table

Header (5/5), word for word:
`Particulars Gross value Discount Net value CGST (Rate) CGST (INR) SGST (Rate) SGST (INR) Total`

Words left of the `Gross` header word are text; words from there on are numbers. Rows:

- **Item rows** start with `<qty> x <name>` (5/5; 7 item rows in total). The numbers are
  `gross discount net cgst-rate cgst sgst-rate sgst total`, e.g. `<g> <d> <n> 2.50% <c> 2.50% <s> <t>`.
  - The item gross is printed **without decimals** when it is whole rupees (7/7 items), every other
    amount with two decimals.
  - Gross is the line value (quantity × unit price); it divided exactly by the quantity in 7/7.
  - A long name **wraps**: the name continues on the next line(s) at the same left edge, and the
    numbers sit at the vertical middle of the cell: on the same line (1-line name, 5/7), on a line
    of their own **between** two name lines (2/7), or on the middle line of three (the packaging
    label, 2/2). So continuation lines can come **before or after** the numbers.
  - A trailing `(…)` is the variant, e.g. `(1 Pc)` (2/7), once on its own continuation line.
    Brackets elsewhere in a name are part of the name (1/7).
  - All rates were 2.50% CGST + 2.50% SGST (5/5). No IGST, add-ons or combo components were seen.
  - Every item had a non-zero discount (7/7).
- **`Item(s) Total`** (5/5): `gross discount net cgst sgst total` (no rates).
- **Restaurant charges** between `Item(s) Total` and `Total Value`: only
  `Restaurant Packaging Charge (This is decided & charged by the restaurant)` (2/5), its label
  wrapped over three lines around the number line (the number line also carries the middle part
  of the label). Same 8 numbers as an item row, discount 0.00.
- The number line sits at the **vertical middle** of its row's lines. Seen on 4 multi-line rows
  (2 wrapped item names, 2 packaging rows; in 3 of the 5 samples; at most 0.375 pt off) and
  trivially on the 11 one-line rows. The parser requires it for every row (within 1.5 pt of the
  midpoint of the row's first and last line), so a stray note under a row (an offer tag, say)
  is flagged instead of being read as part of the name.
- Quantities: whole numbers of at least 1 (7/7). A fractional or zero quantity is flagged.
- **`Total Value`** (5/5): `net cgst sgst total` over items and charges.

Below the table (5/5): `Amount (in words): …`, then
`Amount of INR <total value> settled digitally against Order ID <order id> dated YYYY-MM-DD.`,
`Supply attracts reverse charge : No`, a Section 9(5) note, and an operator footer (PAN, CIN,
GST, FSSAI of the operator, food-safety note).

## Page 2: platform-fee invoice

| Line | Content | Use |
|---|---|---|
| `ORIGINAL FOR RECIPIENT`, `Tax Invoice`, operator name and address, PAN, CIN | | – |
| `State: …` + `GSTIN: <operator GSTIN>` | | – |
| `Email ID: <operator email>` + `Invoice Date: YYYY-MM-DD` (one line) | dropped by the email rule; harmless | – |
| `Invoice No: <alphanumeric>` | | – (line dropped by redaction) |
| `Customer Details` | customer block start | **redacted** |
| `Name: <name>` + `GSTIN: UNREGISTERED` (one line) | | **redacted** |
| `Delivery Address: <free text>` + `Place of Supply: <state>(<code>)` | | **redacted** |
| `Service Details` | customer block end | anchor |
| `HSN Code: 999799` + `Supply Description: Other Services N.E.C` | | – |

Table header (5/5): `Sr.No Particulars Taxable Amount CGST SGST Total` (column x positions shift
between samples, so columns are always taken from the header words). Rows: `<serial> <label>`
then `taxable cgst sgst total`, **no rate printed** (5/5). Labels seen: `Platform fee` (5/5),
`Pay on delivery fee` (1/5, row 2). Then `Total taxable cgst sgst total` (5/5).

Below: `Amount of <₹?><total> settled through digital mode/payment received against Order id
<order id> dated YYYY-MM-DD.` (5/5; the ₹ sign is inline in 1/5 and, in 4/5, drawn about 3 pt
lower so it is extracted as a line of its own). Then reverse-charge note and footer. The
synthetic fixtures print the 4/5 form by default and the inline form in one fixture.
- Every platform row has CGST = SGST (5/5); no rate is printed, so this equality is the row's
  only tax check (unequal halves are `arithmetic_mismatch`).

## Order ID and dates

- The order ID is printed **only** in the two "settled" sentences (5/5): page 1 `Order ID`, page 2
  `Order id`. It is 10 digits starting with 8 (5/5), exactly the shape of an Indian mobile number,
  so the mobile-number redaction rule exempts exactly that printed form: `against Order ID`
  followed by 10 digits (any case), plus invoice numbers that contain a letter. Any other
  mobile-shaped number, even after `Order No`, `Order #` or a spaced `Order ID 98765 43210`,
  is dropped.
- Both sentences must agree on the order ID and the date; otherwise the field is missing.
- Order date = the `dated YYYY-MM-DD` of the settled sentences (5/5, equal to the page-1
  `Invoice Date`). Only when no sentence can be read is `Invoice Date: DD/MM/YYYY` used.
  Precision is `date`; no time of day is printed anywhere.

## Arithmetic (rulings R16, R17)

- Each printed tax amount is the exact tax (net × rate) rounded to the paisa, half to even
  (`x.xx5` rounds to the even paisa; 5/5).
- A row's `Total` and a summary row's tax are computed from the **unrounded** tax, so:
  - row `Total` − (net + printed taxes) is 0 or ±1 paisa (1-paisa differences in 4/5 samples);
  - a summary tax can differ from the sum of the printed row taxes (1/5: three rows, 1 paisa).
- The discount is unrounded too (second batch): net can be 1 paisa off gross − discount, a tax
  half a paisa plus the tax on that 1 paisa off net × rate, and a summary's discount, net or
  Total 1 paisa off the sum of its rows. The gross column always adds up exactly, and settled
  amounts equal their part's total.
- The parser's checks (`app/parsers/zomato/checks.py`): a row's net within 1 paisa of
  gross − discount and its Total within 1 paisa of net + printed taxes; printed tax within half a
  paisa of net × rate, plus the tax on 1 paisa; every summary column but gross within
  `(n + 1) // 2` paise of the n printed rows (exact for one row); gross exact.
- So items + charges can miss the grand total by a few paise (at most 2 on the 70 invoices of
  the second batch; the limit is `round_off_limit`). When every table checks out, that residual is
  emitted as one `round_off` charge, `label_raw = "rounding (derived)"`, so the rows sum to the
  grand total exactly, and the final check is exact. A residual beyond that bound, or any table
  that does not check out, gets no round-off row and is `arithmetic_mismatch`.

## How it maps to `ParsedInvoice`

- Items: `line_total` = gross, `unit_price` = gross / quantity (a quantity that does not divide
  the gross keeps the truncated price and fails the exact line check: never rounded silently).
- One `discount` charge per invoice part with a discount: the discount column summed, negative,
  `discount_funder = unknown` (the invoice does not say who funds it). Omitted when zero.
- Restaurant charges and platform rows: kind from `CHARGE_LABELS` (exact, case-insensitive,
  wrapped label joined). Only the labels seen in the samples are mapped: the packaging label
  (with or without its note), `Platform fee`, and `Pay on delivery fee` (`payment_fee`). Anything
  else, even a plausible `Delivery fee` or tip, is `other` + `unknown_charge_label`.
- `tax` charges summed per (column, rate, taxed charge): food tax has `taxed_charge_kind = None`,
  packaging tax `packaging`, platform taxes `platform` / `payment_fee` with `tax_rate_bp = None`
  (no rate printed). `label_raw` is the printed column header (`CGST (INR)`, `CGST`, …).
- Merchant state: from the GSTIN's 2-digit state code via the exact official table
  (`app.parsers.gst`, codes 01–38 and 97), `None` when unregistered or malformed. City is
  what the restaurant's address ends with (since `2.6.0`), in title case; the place of supply is
  the customer's and is never used.
- `round_off`: see Arithmetic; derived, never printed.

## Document variants

- **Merchant page only**: parsed as `merchant_tax_invoice`, grand total = `Total Value`.
- **No merchant page** (4 of 79 files: 3 with the platform page alone, 1 with the platform and the
  delivery page): a `fee_invoice`, without items and restaurant. Zomato leaves out the food when
  the restaurant issues its tax invoice itself. The order shows only fees until a file with the food
  comes; the order's summary (below) has it.
- **Delivery page** (1 of 79 files): see below. It may also come with a merchant page; no real file
  had all three, so the first one goes to review by its fingerprint.
- **Multi-page tables**: not seen. A table whose summary rows are not on the header's page is
  unreadable (`missing_field`), never stitched across pages.

## Delivery page (1 of 79 files)

The delivery fee's tax invoice, issued by Eternal on behalf of the delivery partner. What marks the
page is `Service Description : Local delivery service`; everything else reads like the merchant page.

- `Delivery Partner / Vendor Name: <a person's name>` and the customer block: **dropped**.
- The merchant table's columns with the wrapped header, one row `Fee for delivery services`
  (`delivery`), and a `Total Value` with all **six** amounts (the merchant page's has four).
- `Amount of INR <total> settled through digital mode/payment received against Order Id: <order id>
  dated DD/MM/YYYY.`: the same checks as on the other pages.

## Order summary (1 file)

A PDF of its own, "Zomato Food Order: Summary and Receipt", made by a browser (`Skia/PDF m<n>`; the
version is left out of the fingerprint). Parser `app.parsers.zomato.summary.ZomatoSummaryParser`,
labels in `summary_labels.py`, `doc_kind = order_summary`. It has the whole order and the total that
was paid, so it is the best source an order can have.

- Labels on the left, values in a second column. A long value wraps **upwards**: its label is level
  with its last line. `summary_fields.arrange` makes one `Label: value` line of each field first.
- Used: `Order ID` (ten digits that read like a mobile number: only the whole field is exempt from
  that rule), `Order Time` (`19 September 2026, 07:53 PM`, to the minute), `Restaurant Name`, and the
  city from `Restaurant Address`. **Dropped**: customer name, address, `Delivery partner's Name`,
  everything under the total.
- Table `Item | Quantity | Unit Price | Total Price`, amounts with a rupee sign and paise only when
  there are any. Then one charge a line: `Taxes` (all taxes in one amount, no component),
  `Delivery charge subtotal`, `Platform fee`, and `Total`.
- Items and charges were one paisa below the total: each line is rounded on its own, so as much as
  their number explains becomes `round_off`; more is `arithmetic_mismatch`.
- What was paid is never lost: what the lines that could be read do not explain of `Total` becomes a
  charge of its own, "Other amounts" (`other`), and the summary goes to review.
- A discount is read by its minus sign. Three are known (`DISCOUNT_LABEL`), as printed on real
  summaries: `Free Delivery with Gold`, `Restaurant Promo` and `Coupon - (<code>)`.
- Packaging is printed on three lines: `Restaurant Packaging Charges`, the amount alone below it, and
  `This is decided and charged by the restaurant` below that. They are joined before the table is read,
  only with this note. Any label that is nothing but packaging (`PACKAGING_LABEL`) is taken for it.
- Not seen yet: a tip. Any new label is counted and sent to review.

An order's files are never added together: the best one is the source (`source_rank` in
`app.db.order_children`). The summary always is, also when it needs review or its dishes differ from
the invoice's: the restaurant's packaging, for one, is on no other file.

## Redaction (customer data never parsed or stored)

- Blocks: `Customer Name` / `Customer Details` / `Delivery Address` / `Name:` up to
  `State name and Place of Supply` / `HSN Code` / `Service Details`. Each removed block leaves a
  stub line holding only its start label, and its closing line is reduced to its end label.
- **Per part:** every page must be a complete part: exactly one table header, a customer block
  opened above it and exactly one totals row below it. Otherwise the invoice gets
  `missing_field` and no snapshot is stored: a block on page 2 says nothing about page 1, a page
  whose table header was reworded is not quietly filtered away (it would otherwise read as a
  merchant-only invoice), and a page whose totals label drifted would otherwise keep its whole
  footer as table lines, past the footer allow-list.
- **Regions:** header (above the table header), table (down to its totals row), footer (below).
  The totals row is matched by its exact shape: `Total Value` / `Total` followed by exactly 4
  amounts, each with paise (every real totals row; `labels.TOTALS_ROW_AMOUNTS`; the platform
  `Total`'s last one may have a third decimal). A wrapped
  item name starting with "Total" stays in the table, and a row with any other number on it (a
  customer's PIN code beside the row) is not a totals row, so the page fails closed
  (`missing_field`, no snapshot). Outside the tables, unknown
  lines are dropped because they are unknown, not because they are recognised
  (`labels.ALLOW_LIST`):
  - **Header, fixed lines:** `Tax Invoice`, `ORIGINAL FOR RECIPIENT`, `Tax Invoice on behalf of
    -`, the operator name.
  - **Header fields:** `Restaurant Name` (one cell: single-spaced words, no colon, no customer
    words; also stubbed when it shares a word of 3+ characters with the printed customer name,
    in any script (`app.parsers.words`: letters, digits and combining marks, so Devanagari
    words are seen whole), or when the next line may be its wrapped continuation: any line not
    known to start something else. On all 5 real files the next line is `Restaurant Address:`;
    a known start is a known header line, a block start, or a header-field label or
    `labels.KNOWN_HEADER_LABELS` entry (Restaurant Address, Invoice No, Legal Entity Name, HSN
    Code, Service Description) as the whole label followed by `:` or the line end. A colon in the line says
    nothing: a wrapped name can hold one, e.g. "Unit 2: Annexe"), `Restaurant GSTIN` (the exact upper-case GSTIN format shared with `app.parsers.gst`,
    or `UNREGISTERED`), `Restaurant FSSAI` (14 digits), `Invoice Date`. A field
    printed with a value that does not fit is kept as a label-only stub and the parser flags
    `missing_field` (never a silent `None`).
  - **Footer:** amount in words (number words only), the two settled sentences in their exact
    wording with an amount-shaped amount, the stray `₹` line, both reverse-charge lines, the Section 9(5) note, the
    operator's name, PAN, CIN, GST and FSSAI (by shape), `Authorised/Authorized Signatory`, the
    food-safety app lines and the terms URL line.
  - **Dropped:** `Legal Entity Name` and its wrapped lines, the restaurant address, the
    `Invoice No` lines (never read, so not kept: final review m2), the
    operator's address, contact and communication-address lines, `HSN Code` / `Service
    Description` lines, and any line whose label drifted, above or below a table.
  - **Two columns:** a line with a word gap over 10 pt (widest real gap in the header: 3.3 pt)
    or a run of spaces never survives as is, so a customer name printed beside a known field
    cannot ride along with it. The settled sentences and the `₹` line are exempt: their wording
    is fixed and must match whole, which already rules out a second column, and the platform
    sentence shows a 7 pt gap where the `₹` was extracted onto its own line.
  - **Residual:** a customer name joined to the restaurant name at normal word spacing that
    shares no word with the printed customer name cannot be told from a longer restaurant name
    by text rules. The schema covers it: a shared merchant name is published only once 2 or more
    users report it (ruling R21, spec `merchants`).
- Lines dropped anywhere, tables included: `Legal Entity Name`, instructions/notes, customer
  GSTIN, phone/email lines, any mobile number outside the exempt order-ID form, any email
  address. Inside the tables the parser flags any line it cannot place.
- Checked on all 5 real samples (and by the local-only `tests/real` PII test, which derives the
  personal words at run time from customer blocks, owner lines and every line outside the
  tables that is not allow-listed, 234 words over the 5 samples; words on the restaurant-name
  line never excuse a word unless the restaurant address also has it): the order ID survives on both pages, no word of the customer
  name, delivery address, place of supply or legal entity name survives, and the layout
  fingerprint of the redacted document equals that of the original.

## Layout fingerprint

`sha256` over the anchors present (`FINGERPRINT_ANCHORS`: fixed labels only), the PDF producer and
the page sizes: no personal data by construction. The real invoices have four (the table header
on one line or wrapped; the platform page alone, or with the delivery page), which are in
`KNOWN_FINGERPRINTS` along with the synthetic layouts. The summary has one of its own. Any other layout (new producer, page
size or missing anchor) is `new_fingerprint` → `needs_review`.

## Open questions (fail closed until a sample shows them)

- Tip, donation, small-cart or surge rows, and on which page they appear (until
  then they are `other` + `unknown_charge_label`).
- IGST (inter-state) or other tax rates; add-ons and combo components; quantities that are not
  whole numbers (flagged).
- Wrapped platform-fee labels (a wrapped line not aligned with the table is flagged).
- Other cities, other months, other producers or page sizes.
