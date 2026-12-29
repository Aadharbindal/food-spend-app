-- Toing orders (20261229180000_toing_orders.sql): the new values and the brand columns.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(8);

select enum_has_labels('public', 'platform', array['zomato', 'swiggy'], 'platforms');
select enum_has_labels('public', 'order_brand', array['toing'], 'brands');
select enum_has_labels(
  'public', 'order_completeness', array['complete', 'merchant_only', 'fees_only'], 'completeness'
);
select enum_has_labels(
  'public', 'doc_kind',
  array[
    'merchant_tax_invoice', 'platform_fee_invoice', 'combined', 'unknown', 'delivery_fee_invoice',
    'fee_invoice', 'order_summary'
  ],
  'doc kinds'
);
select col_type_is('public', 'orders', 'brand', 'order_brand', 'orders.brand is a brand');
select col_is_null('public', 'orders', 'brand', 'an order need not have a brand');
select col_type_is('public', 'invoices', 'brand', 'order_brand', 'invoices.brand is a brand');
select col_is_null('public', 'invoices', 'brand', 'an invoice need not have a brand');

select * from finish();
rollback;
