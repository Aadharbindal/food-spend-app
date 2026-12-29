-- orders.merchant_city: the city of the restaurant, for spending by city. Pinned by
-- supabase/tests/017_order_merchant_city_test.sql.
--
-- On the order, not on public.merchants: a GSTIN is one per state, so a chain's restaurants in
-- two cities are one merchant there. The parser keeps only the city the restaurant's address ends
-- with (api/src/app/parsers/zomato/labels.py); no address is stored, and never the customer's.

alter table public.orders
  add column merchant_city text
  constraint orders_merchant_city_length check (char_length(merchant_city) between 1 and 100);

comment on column public.orders.merchant_city is
  'The city the restaurant''s address on this user''s invoice ends with; null when it did not read '
  'as one, or the order was read before the parser knew cities (zomato-invoice-2.6.0).';
comment on column public.merchants.city is
  'Always null: one GSTIN can cover several cities. The city is on the order (merchant_city).';
