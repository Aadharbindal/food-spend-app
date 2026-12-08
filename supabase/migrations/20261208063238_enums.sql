-- Enum types. Values shared with the parser are copied from `app.parsers` in the same order
-- and pinned by api/tests/repo/test_db_enums_match_parser.py; add a value on both sides
-- together (in a new migration, `alter type public.<name> add value '<v>' [before|after '<w>']`).
-- The pin test replays every migration in filename order, so it sees such a value.

-- From app.parsers.models.Platform.
create type public.platform as enum ('zomato');

-- From app.parsers.models.DocKind, without platform_fee_invoice: a standalone platform page
-- is refused (foundation A1, M2 design 7.4).
create type public.doc_kind as enum ('merchant_tax_invoice', 'combined', 'unknown');

-- From app.parsers.pipeline.ErrorCode.
create type public.error_code as enum (
  'not_supported_invoice',
  'unsupported_invoice_type',
  'image_pdf_unsupported',
  'pdf_unprocessable',
  'password_protected_pdf',
  'file_too_large',
  'too_many_pages'
);

-- From app.parsers.models.ReviewReason, plus conflicting_invoice (set by the order merge when
-- two parsed invoices of one order disagree, M2 design 7.3).
create type public.review_reason as enum (
  'arithmetic_mismatch',
  'unknown_charge_label',
  'new_fingerprint',
  'missing_field',
  'conflicting_invoice'
);

-- From app.parsers.pipeline.SnapshotStatus.
create type public.snapshot_status as enum (
  'stored',
  'skipped_unverified_redaction',
  'skipped_unplaced_line',
  'skipped_wrapped_name'
);

-- From app.parsers.timeutil.Precision. Not named `precision`: that is an SQL keyword.
create type public.time_precision as enum ('date', 'minute');

-- From app.parsers.models.LineKind.
create type public.line_kind as enum ('item', 'addon', 'combo_component');

-- From app.parsers.models.ChargeKind.
create type public.charge_kind as enum (
  'delivery',
  'platform',
  'payment_fee',
  'packaging',
  'small_cart',
  'surge',
  'tip',
  'donation',
  'discount',
  'tax',
  'round_off',
  'other'
);

-- From app.parsers.models.TaxComponent.
create type public.tax_component as enum ('cgst', 'sgst', 'igst', 'cess');

-- From app.parsers.models.DiscountFunder.
create type public.discount_funder as enum ('merchant', 'platform', 'unknown');

-- Database-only enums (foundation spec 7.4).
create type public.invoice_status as enum ('processing', 'parsed', 'needs_review', 'failed');
create type public.order_completeness as enum ('complete', 'merchant_only');
-- v1 has one purpose; each later purpose ships with its own off-by-default opt-in.
create type public.consent_purpose as enum ('parse_and_show_invoices');
create type public.consent_action as enum ('granted', 'withdrawn');
create type public.feedback_status as enum ('open', 'resolved');
