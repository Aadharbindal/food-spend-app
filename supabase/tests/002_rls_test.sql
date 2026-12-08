-- Row-level security: two users' rows are written as `fsa_api` (the API's group role), then
-- read back as user A through the client role `authenticated`. A must see only A's rows,
-- every client write must fail with 42501, `anon` must see nothing, and deleting a user from
-- auth.users must cascade to every row they own.
begin;

create extension if not exists pgtap with schema extensions;

select plan(111);

-- Allows this (rolled-back) transaction to act as fsa_api. The migrations do not make the
-- migration role a member, because nothing outside tests needs that.
grant fsa_api to postgres with set true, inherit false;
-- pgTAP lives in the extensions schema, which fsa_api (unlike the client roles) cannot use.
grant usage on schema extensions to fsa_api;

-- table -> the column naming its owner (null for tables without an owner), and whether a
-- signed-in client may read it.
create temporary table rls_tables (name text primary key, owner_col text, client_read boolean)
on commit drop;
insert into rls_tables (name, owner_col, client_read) values
  ('profiles', 'id', true),
  ('consent_events', 'user_id', true),
  ('merchant_name_reports', 'user_id', true),
  ('invoices', 'user_id', true),
  ('orders', 'user_id', true),
  ('order_items', 'user_id', true),
  ('order_charges', 'user_id', true),
  ('parse_feedback', 'user_id', true),
  ('order_corrections', 'user_id', true),
  ('events', 'user_id', true),
  ('merchants', null, true),
  ('user_keys', 'user_id', false),
  ('rate_limits', 'user_id', false),
  ('invoice_snapshots', 'user_id', false),
  ('consent_audit', null, false),
  ('security_events', null, false);
-- The test steps below run as client roles and still need to read this list.
grant select on rls_tables to authenticated, anon;

insert into auth.users (id, email)
values
  ('11111111-1111-4111-8111-111111111111', 'rls-a@example.test'),
  ('22222222-2222-4222-8222-222222222222', 'rls-b@example.test');

-- ---------------------------------------------------------------------------------------
-- Writes as fsa_api: one row per user in every user-owned table. Ids derive from the user's
-- letter (a/b) so the rows of the two users never collide.
create temporary table users_under_test (uid uuid, p text) on commit drop;
insert into users_under_test values
  ('11111111-1111-4111-8111-111111111111', 'a'),
  ('22222222-2222-4222-8222-222222222222', 'b');
grant select on users_under_test, rls_tables to fsa_api;

set local role fsa_api;

insert into public.merchants (id, platform, gstin, fssai)
values ('33333333-3333-4333-8333-333333333333', 'zomato', '08ABCDE1234F1Z5', null);

insert into public.profiles (id, consent_version, consented_at)
select uid, 'v1', now() from users_under_test;

insert into public.consent_events
  (user_id, purpose, notice_version, notice_sha256, age_confirmed, action)
select uid, 'parse_and_show_invoices', 'v1', repeat('0', 64), true, 'granted'
from users_under_test;

insert into public.merchant_name_reports (merchant_id, user_id, name_normalised)
select '33333333-3333-4333-8333-333333333333', uid, 'test kitchen' from users_under_test;

insert into public.orders (
  id, user_id, platform, external_order_id, merchant_id, merchant_name_raw, ordered_at,
  ordered_at_precision, completeness, item_total, discount_total, fee_total, tax_total,
  grand_total
)
select
  (p || '0000000-0000-4000-8000-000000000001')::uuid, uid, 'zomato', 'ORDER-' || p,
  '33333333-3333-4333-8333-333333333333', 'Test Kitchen', now(), 'minute', 'complete',
  10000, -1000, 2000, 500, 11500
from users_under_test;

insert into public.invoices (
  id, user_id, order_id, platform, doc_kind, external_order_id, storage_path, sha256, status,
  parser_version, layout_fingerprint, confidence, snapshot_status
)
select
  (p || '0000000-0000-4000-8000-000000000002')::uuid, uid,
  (p || '0000000-0000-4000-8000-000000000001')::uuid, 'zomato', 'combined', 'ORDER-' || p,
  uid::text || '/' || (p || '0000000-0000-4000-8000-000000000002'), repeat(p, 64), 'parsed',
  '2.4.0', 'test-fingerprint', 0.9, 'stored'
from users_under_test;

insert into public.order_items (
  id, order_id, user_id, source_invoice_id, line_no, line_kind, raw_name, quantity,
  unit_price, line_total
)
select
  (p || '0000000-0000-4000-8000-000000000003')::uuid,
  (p || '0000000-0000-4000-8000-000000000001')::uuid, uid,
  (p || '0000000-0000-4000-8000-000000000002')::uuid, 1, 'item', 'Test Dish', 1, 10000, 10000
from users_under_test;

insert into public.order_charges (order_id, user_id, source_invoice_id, kind, label_raw, amount)
select
  (p || '0000000-0000-4000-8000-000000000001')::uuid, uid,
  (p || '0000000-0000-4000-8000-000000000002')::uuid, 'delivery', 'Delivery fee', 2000
from users_under_test;

insert into public.parse_feedback (user_id, invoice_id, field_path, note)
select uid, (p || '0000000-0000-4000-8000-000000000002')::uuid, 'grand_total', 'test note'
from users_under_test;

insert into public.order_corrections (user_id, order_id, field_path, old_value, new_value)
select
  uid, (p || '0000000-0000-4000-8000-000000000001')::uuid, 'merchant_name_raw',
  '"Test Kitchen"', '"Test Kitchen 2"'
from users_under_test;

insert into public.events (user_id, name) select uid, 'app_opened' from users_under_test;

insert into public.user_keys (user_id, wrapped_dek, master_key_id)
select uid, '\x00'::bytea, 'test-kid' from users_under_test;

insert into public.rate_limits (user_id, bucket, window_start, count)
select uid, 'upload', now(), 1 from users_under_test;

insert into public.invoice_snapshots (invoice_id, user_id, ciphertext, schema_version)
select (p || '0000000-0000-4000-8000-000000000002')::uuid, uid, '\x00'::bytea, 1
from users_under_test;

insert into public.consent_audit
  (subject_hash, hmac_key_id, notice_version, age_confirmed, granted_at)
select repeat(p, 64), 'test-hmac-kid', 'v1', true, now() from users_under_test;

insert into public.security_events (subject_hash, event, request_id)
select repeat(p, 64), 'export', 'req-' || p from users_under_test;

-- fsa_api's policies let it read every row it wrote (16 tests).
select results_eq(
  case
    when owner_col is null then format('select count(*) from public.%I', name)
    else format('select count(distinct %I) from public.%I', owner_col, name)
  end,
  case when name = 'merchants' then 'values (1::bigint)' else 'values (2::bigint)' end,
  format('fsa_api reads the rows of both users in %s', name)
)
from rls_tables order by name;

reset role;

-- ---------------------------------------------------------------------------------------
-- Reads and writes as user A through `authenticated`.
set local role authenticated;
set local request.jwt.claims = '{"sub": "11111111-1111-4111-8111-111111111111", "role": "authenticated"}';

-- 10 user tables: only A's row is visible.
select results_eq(
  format('select %I from public.%I', owner_col, name),
  $$values ('11111111-1111-4111-8111-111111111111'::uuid)$$,
  format('user A sees only their own row in %s', name)
)
from rls_tables where client_read and owner_col is not null order by name;

select results_eq(
  'select count(*) from public.merchants',
  'values (1::bigint)',
  'user A reads the shared merchants table'
);

-- 5 no-client tables: even reading is refused.
select throws_ok(
  format('select * from public.%I', name), '42501', null, format('user A cannot read %s', name)
)
from rls_tables where not client_read order by name;

-- 48 writes: every INSERT, UPDATE and DELETE on every table is refused, even on A's own rows.
select throws_ok(
  format('insert into public.%I default values', name),
  '42501',
  null,
  format('user A cannot insert into %s', name)
)
from rls_tables order by name;

select throws_ok(
  format('update public.%I set created_at = created_at', name),
  '42501',
  null,
  format('user A cannot update %s', name)
)
from rls_tables order by name;

select throws_ok(
  format('delete from public.%I', name), '42501', null, format('user A cannot delete from %s', name)
)
from rls_tables order by name;

-- A signed-in role without a user id sees nothing.
set local request.jwt.claims = '{"role": "authenticated"}';
select is_empty('select 1 from public.invoices', 'authenticated without a sub sees no invoices');

reset role;

-- ---------------------------------------------------------------------------------------
-- anon: no access to anything in public (16 tests).
set local role anon;
select throws_ok(
  format('select * from public.%I', name), '42501', null, format('anon cannot read %s', name)
)
from rls_tables order by name;
reset role;

-- ---------------------------------------------------------------------------------------
-- Account deletion: deleting A from auth.users removes every row A owns (13 tests) and
-- keeps the shared merchant.
delete from auth.users where id = '11111111-1111-4111-8111-111111111111';

select results_eq(
  format('select distinct %I from public.%I', owner_col, name),
  $$values ('22222222-2222-4222-8222-222222222222'::uuid)$$,
  format('deleting user A cascades to %s and keeps user B', name)
)
from rls_tables where owner_col is not null order by name;

select results_eq(
  'select count(*) from public.merchants',
  'values (1::bigint)',
  'the shared merchant survives a user deletion'
);

select * from finish();
rollback;
