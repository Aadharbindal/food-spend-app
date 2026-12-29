-- Toing orders: Swiggy Limited's bills, up to three PDFs for one order; and the two files of a
-- Zomato order that were refused before. Pinned by
-- supabase/tests/018_toing_orders_test.sql and api/tests/repo/test_db_enums_match_parser.py.
-- Design: docs/superpowers/specs/2026-12-29-toing-invoices-design.md.

alter type public.platform add value 'swiggy';
-- Swiggy's own fee bill, and the bill for the delivery.
alter type public.doc_kind add value 'platform_fee_invoice' before 'combined';
alter type public.doc_kind add value 'delivery_fee_invoice';
-- Zomato's invoice file with only the order's fees, and the order's "Summary and Receipt".
alter type public.doc_kind add value 'fee_invoice';
alter type public.doc_kind add value 'order_summary';
alter type public.charge_kind add value 'quick_mode';
-- Only fee bills of the order are here so far: the food bill is missing.
alter type public.order_completeness add value 'fees_only';

-- The app the order was made in, when a bill shows it is not the platform's own (by its logo).
create type public.order_brand as enum ('toing');
alter table public.invoices add column brand public.order_brand;
alter table public.orders add column brand public.order_brand;

comment on column public.invoices.brand is
  'The app this bill''s logo names; null when it is the platform''s own or says nothing.';
comment on column public.orders.brand is
  'The app one of the order''s source bills names; null when none does.';
comment on column public.orders.completeness is
  'complete: the food and every fee known to come with it; merchant_only: no delivery bill yet; '
  'fees_only: no food bill yet.';
