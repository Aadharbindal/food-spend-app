-- orders.corrected_at (20261214140000_order_corrected_at.sql, M2c-1 spec 7.4 and 7.11
-- "Corrected is a column"): set by PATCH /v1/orders/{id}; while it is set, ingest and reparse
-- keep the order's children as the user corrected them.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(4);

select has_column('public', 'orders', 'corrected_at', 'orders.corrected_at exists');
select col_type_is(
  'public', 'orders', 'corrected_at', 'timestamp with time zone',
  'orders.corrected_at is a timestamptz'
);
select col_is_null(
  'public', 'orders', 'corrected_at', 'orders.corrected_at is nullable (never corrected)'
);
select col_hasnt_default(
  'public', 'orders', 'corrected_at', 'orders.corrected_at has no default (no order starts corrected)'
);

select * from finish();
rollback;
