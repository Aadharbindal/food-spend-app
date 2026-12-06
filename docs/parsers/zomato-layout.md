# Zomato invoice layout

> **PROVISIONAL — derived from public descriptions and GST invoice rules, NOT validated
> against real Zomato invoices. Expect the first real invoice to be flagged
> `new_fingerprint` → `needs_review`.**

Ruling R8: the owner has no real Zomato invoices, so this study uses public descriptions
only. No real invoice was downloaded or stored, and nothing personal is recorded here.
Each fact is marked **sourced** (with a link) or **assumed**. The code that encodes this
document is `api/src/app/parsers/zomato/labels.py`; change both together.

## Sources consulted

Search-result descriptions only (the pages are user uploads of real invoices, so they were
deliberately not opened or saved):

1. Scribd listings of Zomato tax invoices, e.g. <https://www.scribd.com/document/791173842/Invoice-6318954358>
   and <https://www.scribd.com/document/862981749/Invoice-6800743838>.
2. Platform-fee invoice listings: <https://www.scribd.com/document/686624920/Invoice-5338439515>,
   <https://www.scribd.com/document/884349925/544>.
3. Zomato Care post: <https://x.com/zomatocare/status/1875980241497096338> (restaurant invoice
   excludes delivery charge, platform fee and GST on the platform fee; full invoice is in Order History).
4. GST on food delivery via Zomato/Swiggy (Section 9(5) CGST Act, 5% = 2.5% CGST + 2.5% SGST):
   <https://taxguru.in/goods-and-service-tax/gst-reporting-restaurants-food-liquor-swiggy-zomato-orders.html>,
   <https://www.pkcindia.com/blog/gst-on-restaurant-food-2026-dine-in-zomato-takeaway-cloud-kitchen-rates-compared/>.
5. GST invoice requirements for restaurants: <https://www.taxvio.in/serviceslist/gst/gst-for-restaurants/>.
6. Order-summary wording (date format): <https://www.coursehero.com/file/153730716/Zomato-Billpdf/>.

## Document kinds

| Kind | Status | Basis |
|---|---|---|
| Merchant tax invoice ("Tax Invoice on behalf of" the restaurant) | Parsed in Task 9 | sourced (1, 3) |
| Platform-fee invoice issued by Zomato Limited | **Deferred to SP2**; recognised, then `unsupported_invoice_type` | sourced (2, 3) |
| Order summary / receipt (non-tax document with customer name) | Not supported | sourced (6) |
| Delivery-charge invoice (from 22 Sep 2025 for unregistered delivery partners) | Not supported, may appear | sourced (search summary, weak) |

One order can therefore produce several PDFs; the merchant invoice alone does not contain
delivery or platform fees (source 3), so grand-total reconciliation must expect that.

## Header and anchors

| Fact | Basis |
|---|---|
| Heading "Tax Invoice", with "ORIGINAL For Recipient" and "Tax Invoice on behalf of" restaurant | sourced (1) |
| Zomato CIN, GSTIN and FSSAI lines appear above an "Authorised Signatory" line | sourced (search summary) |
| Restaurant name, address, GSTIN (15 chars), FSSAI licence number | sourced (4, 5: GST/FSSAI rules) |
| Invoice number, invoice date, order ID | sourced (5) |
| HSN/SAC "996331" with description "Restaurant Service" (a 2025 sample shows 999799) | sourced, varies |
| Anchor set used for the fingerprint: `Tax Invoice`, `Invoice Number`, `Invoice Date`, `Order ID`, `Restaurant Service` | assumed |
| Platform-fee anchors: `Platform Fee`, `Zomato Limited` | assumed |
| A document is a platform-fee invoice when both platform-fee anchors are present and no `Tax Invoice on behalf of` line names a restaurant; it is then refused with `unsupported_invoice_type` (Task 10 deferred to SP2) | assumed |

## Item table

| Fact | Basis |
|---|---|
| Columns: description, quantity, gross amount, discount, net amount, CGST, SGST | sourced (search summary: "gross, discount, net, CGST, SGST"); fixtures deviate, see assumed table below |
| Exact header wording and column order | assumed |
| Item names may wrap onto a second line (long names) | assumed |
| Variants and add-ons printed inside or under the item name (e.g. "(Half)", "Add: Extra cheese") | assumed |
| Packaging charge appears as its own row taxed at 2.5% per head | sourced (search summary) |
| Typical page count: 1, at most 2 for large orders | assumed |
| PDF producer string | unknown (not observable without a real file) |

### Layout choices made by the synthetic fixtures (all assumed)

The fixtures in `api/tests/fixtures/synth/` fix these details, so the parser and fixtures change together:

| Choice | Basis |
|---|---|
| Table header `Description`, `Qty`, `Rate`, `Amount` (Amount = gross line amount); discounts, fees, taxes are summary rows below the table, not columns | assumed |
| `City:` and `State:` lines under the restaurant address | assumed |
| Combo components as free-text rows `Includes: <name>` with a quantity and no price | assumed |
| Add-ons as `Add: <name>` rows with their own rate and amount | assumed |
| Summary ends with `Grand Total`, then `Authorised Signatory` | assumed |
| Amounts printed with the rupee sign, Indian digit grouping (`₹1,23,456.50`); `Rs.` still parses | assumed |
| Variants inline in brackets after the name, e.g. `Chicken Biryani (Half)` | assumed |
| Wrapped names keep their numbers on the first line; continuation lines use tighter leading (12 pt) than rows (16 pt) | assumed |
| Last line names the operator: `Supplied through Zomato (e-commerce operator)` | assumed |

### How the Task 9 parser reads this layout

`app/parsers/zomato/merchant_invoice.py`; every label it reads is in `labels.py`
(`PARSER_FIELD_LABELS`, all outside the redacted lines, ruling R6a).

- **Detection** needs a Zomato marker (`ZOMATO_MARKERS`, provisional: `Zomato`, any case);
  without one the score is 0, so another platform's GST invoice is never claimed. Anchors
  match case-insensitively. Both platform-fee anchors and no `Tax Invoice on behalf of` line
  (any case) = platform-fee invoice, refused with `unsupported_invoice_type`.
- **Only the redacted document is parsed** (the same one stored as the snapshot), so customer
  data cannot reach the invoice and a snapshot re-parses identically. Redaction leaves a
  label-only stub (e.g. `Customer Name`) per removed block, which keeps redaction idempotent.
  No customer-block label at all: redaction is unverified, the invoice gets `missing_field`.
- **Header** (lines before the first table header): `Order ID:`, `Invoice Date:`,
  `Tax Invoice on behalf of <name>`, `City:`, `State:`, `GSTIN:`, `FSSAI:`. Field labels need
  their `:` (or `#`), so `State Bank Colony` is not a state. The order ID must be exactly one
  token of letters, digits or hyphens (else `missing_field`); GSTIN and FSSAI take the first
  token. Zomato's own GSTIN below the table is never read.
- **Missing merchant details** (GSTIN, FSSAI, City, State) are `None` and NOT flagged; a missing
  merchant name, order ID, date or grand total is flagged `missing_field` (date and total are
  then `None`, and without a total the sums are not checked).
- **Columns** come from the header words' positions. Numbers are right-aligned, so a word goes to
  the column whose band holds its right edge: description up to `Qty.x0 - width(Qty)`, then
  bands split halfway between the `Qty`/`Rate` and `Rate`/`Amount` headers. The header must be
  exactly `Description Qty Rate Amount`: a variant such as `Qty.` or `Amount (₹)` finds no
  table, which fails closed (`missing_field`, no items).
- **Pages**: lines above a repeated table header on a later page (page titles) are skipped.
- **Rows**: Qty+Rate+Amount = item (`Add:` = add-on, any case); Qty-only `Includes:` = combo
  component priced 0. A text-only line continues the name above only if it is left-aligned
  with the description column, carries no add-on/component/charge/tax/total label, and sits on
  the same page strictly closer to the row above than to the row below. Anything else (footers,
  notes, a text-only `Add:`, a row that lost its amount) is not read and flags `missing_field`.
- **Summary**: the first amount-only row starts it; `CGST/SGST/IGST/CESS @ r%` (exact label) are
  taxes, other labels go through `CHARGE_LABELS`, up to `Grand Total`.
- `known_fingerprints` holds only the synthetic fixtures' fingerprints, so the first real
  invoice is flagged `new_fingerprint`.

## Charges, discounts and taxes

| Printed label (normalised) | Kind | Basis |
|---|---|---|
| delivery charge(s), delivery fee | delivery | assumed wording |
| platform fee, convenience fee | platform | sourced (2: "Platform fee"); "convenience fee" assumed |
| packaging charge(s), restaurant packaging charges, packing charges | packaging | sourced (search summary), variants assumed |
| small cart fee, small order fee | small_cart | assumed |
| surge fee, surge charge | surge | assumed |
| tip, delivery partner tip | tip | assumed |
| donation, feeding india donation | donation | assumed |
| restaurant discount / offer | discount (merchant) | assumed |
| zomato discount, promo | discount (platform) | assumed |
| discount | discount (unknown funder) | assumed |
| round off, rounding off | round_off | assumed |
| `CGST @ 2.5%`, `SGST @ 2.5%` on food (`IGST` inter-state, `CESS`) | tax (component and rate captured) | sourced (4); layout of the label assumed |
| Platform fee tax: 9% CGST + 9% SGST (18% total) on the platform-fee invoice | tax | sourced (2) |

Any label not in this table is **not** guessed: the parser flags `unknown_charge_label`.

## Dates

Formats in `labels.DATETIME_FORMATS` (all interpreted as IST):

| Example | Basis |
|---|---|
| `20 April 2022 01:15 PM` | sourced (6, order summary; may differ on the tax invoice) |
| `20 Apr 2022, 01:15 PM`, `20/04/2022 13:15`, `20/04/2022`, `20-04-2022`, `20 April 2022` | assumed |

The GST invoice date is likely date-only (`precision=date`); the order time may be absent.
This is assumed.

## Customer block and instructions

| Fact | Basis |
|---|---|
| The invoice carries the customer's name, delivery address and (for B2B) customer GSTIN | sourced (5, GST rules); phone presence assumed |
| Block start labels: `Customer Name`, `Customer Details`, `Bill To`, `Delivery Address` | assumed |
| Block end labels: `Order ID`, `Invoice Number`, `Description` | assumed |
| A line starting with an optional `special`/`order`/`delivery`/`cooking` qualifier plus `instruction(s)`, `note(s)` or `request(s)` is dropped, bare or followed by `:`, `-` or free text (case-insensitive); so is any line starting `Customer GSTIN`. No tax, total or charge line starts with those words | assumed |

Matching of block labels is case-insensitive (`BILL TO` = `Bill To`). Lines starting with
`Phone`, `Mobile`, `Contact`, `Tel`, `Email` or `E-mail`, and any line containing an email
address or an Indian mobile number are dropped (assumed). Mobile numbers may be written `98765 43210`, `98765-43210`, `+91 ...`
or `0...`. Only the digits right after an `Order ID/No/Number/#` or `Invoice No/Number` label
are exempt (Zomato order IDs look like mobile numbers); any other number on that line still counts.

**Known limitation:** a wrapped continuation line of an instruction has no label of its own
and survives unless it contains a phone number or email address.

Redaction fails closed: if no start label is found, no snapshot is stored (pipeline rule).
Anchors sit outside the block, so the fingerprint is identical before and after redaction
(ruling R6a; covered by `tests/parsers/zomato/test_labels.py`).

## Open questions for the first real invoice

1. Do start/end labels match? If not, the snapshot is dropped, the invoice is flagged.
2. Is the order ID on the tax invoice, or only on the platform-fee invoice?
3. Are delivery fees on the merchant invoice at all (source 3 says no)?
4. Exact table headers, wrapping behaviour, date format, producer string, page count.
5. Is a separate platform-fee sample available? This decides how much work Task 10 needs.
