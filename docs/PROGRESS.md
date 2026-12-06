# Progress log

## 2026-12-06 - M1 started
- Sub-project 1, milestone M1 (Zomato invoice parser + CLI) begun on branch `feat/m1-parser`.
- Task 1: repo bootstrap, `api/` uv package (Python 3.13), quality gate `scripts/check`, git hooks, CI.

## 2026-12-06 - Task 7: Zomato layout, labels, golden-set helper
- Added `docs/parsers/zomato-layout.md`, `app.parsers.zomato.labels`, and `app.tools.label_helper` (+ `app.tools.expected.ExpectedInvoice`, reused later by the scorecard).
- Real-invoice validation pending (owner has no Zomato invoices); parser is provisional (R8).

## 2026-12-06 - Task 9: Zomato merchant tax-invoice parser
- Added `app.parsers.zomato.merchant_invoice.ZomatoMerchantInvoiceParser` (`zomato-merchant-1.0.0`), registered in `default_registry`.
- Parses all 12 synthetic fixtures exactly (golden match, sandboxed and in-process); damaged documents go to review, never guessed.
- Platform-fee invoices are detected and refused with `unsupported_invoice_type` (Task 10 moved to SP2).
- `known_fingerprints` = synthetic fixtures only (provisional, R8); `tests/real/test_real_samples.py` skips loudly until real samples exist.
