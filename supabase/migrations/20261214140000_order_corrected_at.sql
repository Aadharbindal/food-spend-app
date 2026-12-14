-- orders.corrected_at: when the user last corrected the order (M2c-1 spec 7.4 and 7.11
-- "Corrected is a column"). Pinned by supabase/tests/008_order_corrected_at_test.sql.
--
-- PATCH /v1/orders/{id} sets it whenever a field changes; each changed field is audited in
-- order_corrections. While it is set, ingest attaches a new invoice of the order without
-- replacing its children or checking it for conflicts, and M2c-2 reparse skips the order. A
-- rebuild after the corrected order's source invoice is deleted clears it. A column, not "a
-- correction row exists", so that clearing it keeps the order_corrections rows as history.

alter table public.orders add column corrected_at timestamptz;

comment on column public.orders.corrected_at is
  'When the user last corrected this order (PATCH /v1/orders/{id}); null if never. While it is '
  'set, ingest and reparse keep the order''s items and charges as the user left them.';
