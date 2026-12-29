-- orders.merchant_city (20261229120000_order_merchant_city.sql): the restaurant's city.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(4);

select has_column('public', 'orders', 'merchant_city', 'orders.merchant_city exists');
select col_type_is('public', 'orders', 'merchant_city', 'text', 'orders.merchant_city is text');
select col_is_null(
  'public', 'orders', 'merchant_city', 'orders.merchant_city is nullable (not every order has one)'
);
select col_has_check('public', 'orders', 'merchant_city', 'orders.merchant_city is bounded');

select * from finish();
rollback;
