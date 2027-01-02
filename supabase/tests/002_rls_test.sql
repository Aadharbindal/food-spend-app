-- Row-level security and data integrity. Two users' rows are written as `fsa_api` (the API's
-- group role), then read back as user A through the client role `authenticated`:
-- * A sees only A's rows, every client write fails with 42501, `anon` sees nothing;
-- * the API's login role can switch to `authenticated` for reads made for a user;
-- * deleting a user from auth.users cascades to every row they own;
-- * the order/invoice delete flows (M2 design 7.9) and the CHECK constraints hold.
-- One file, so every section shares the same two-user fixture.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;
-- dblink opens a real second session (as the seed's login role); rolled back with the rest.
create extension if not exists dblink with schema extensions;

select plan(168);

-- Allows this (rolled-back) transaction to act as fsa_api. The migrations do not make the
-- migration role a member, because nothing outside tests needs that.
grant fsa_api to postgres with set true, inherit false;
-- pgTAP lives in the extensions schema, which fsa_api (unlike the client roles) cannot use.
grant usage on schema extensions to fsa_api;

-- table -> the column naming its owner (null for tables without an owner), whether a
-- signed-in client may read it, and a column the update probe below may name.
create temporary table rls_tables (
  name text primary key,
  owner_col text,
  client_read boolean,
  update_col text not null default 'created_at'
)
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
  ('security_events', null, false),
  ('account_subject_hashes', 'user_id', false),
  ('inbound_addresses', 'user_id', false);
update rls_tables set update_col = 'first_seen_at' where name = 'account_subject_hashes';
-- The test steps below run as client roles and still need to read this list.
grant select on rls_tables to authenticated, anon;

-- The loops below only cover tables listed above, so the list must be every public table.
select set_eq(
  'select name from rls_tables',
  $$select tablename::text from pg_tables where schemaname = 'public'$$,
  'rls_tables lists every table in the public schema'
);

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
  uid::text || '/' || (p || '0000000-0000-4000-8000-000000000002') || '/20261214T093015123456Z',
  repeat(p, 64), 'parsed',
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

insert into public.account_subject_hashes (user_id, subject_hash, hmac_key_id, first_seen_at)
select uid, repeat(p, 64), 'test-hmac-kid', now() from users_under_test;

insert into public.inbound_addresses (user_id, word_hash)
select uid, repeat(p, 64) from users_under_test;

-- fsa_api's policies let it read every row it wrote (18 tests).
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

-- 6 no-client tables: even reading is refused.
select throws_ok(
  format('select * from public.%I', name), '42501', null, format('user A cannot read %s', name)
)
from rls_tables where not client_read order by name;

-- 51 writes: every INSERT, UPDATE and DELETE on every table is refused, even on A's own rows.
select throws_ok(
  format('insert into public.%I default values', name),
  '42501',
  null,
  format('user A cannot insert into %s', name)
)
from rls_tables order by name;

select throws_ok(
  format('update public.%I set %I = %I', name, update_col, update_col),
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
-- Reads made for a user by the API (M2 design 7.3): the API's login role switches to
-- `authenticated` with the user's claims, so RLS applies even if a query forgets its
-- user_id predicate (5 tests).
select ok(
  pg_has_role('fsa_api_local', 'authenticated', 'SET')
  and not pg_has_role('fsa_api_local', 'authenticated', 'USAGE'),
  'fsa_api_local may SET ROLE authenticated but does not inherit its privileges'
);

set local role fsa_api;
set local role authenticated;
set local request.jwt.claims = '{"sub": "11111111-1111-4111-8111-111111111111", "role": "authenticated"}';
select results_eq(
  'select user_id from public.invoices',
  $$values ('11111111-1111-4111-8111-111111111111'::uuid)$$,
  'fsa_api switched to authenticated with A''s claims sees only A''s invoices'
);
reset role;

-- A real second session, logged in as fsa_api_local (the seed's local-only password) the way
-- the API connects, switches itself. It cannot see this transaction's uncommitted rows: it
-- proves the login, the switch and the claims; the row filtering is proven above (3 tests).
--
-- dblink needs a password login, which pg_hba only asks for on the container's network
-- address. `supabase test db` connects over TCP to that address today; over a unix socket
-- (no server address) or loopback (trusted, no password) the 3 tests are skipped instead of
-- aborting the whole file.
create function pg_temp.fsa_api_local_login_tests() returns setof text
language plpgsql
as $$
declare
  server_addr inet := inet_server_addr();
begin
  if server_addr is null or server_addr <<= inet '127.0.0.0/8' or server_addr = inet '::1' then
    return next diag(format(
      'skipping the fsa_api_local login tests: the test session uses %s, where pg_hba does '
      'not ask for a password',
      coalesce('loopback address ' || host(server_addr), 'a unix socket')
    ));
    return next skip('no password login possible over this connection', 3);
    return;
  end if;

  perform extensions.dblink_connect(
    'fsa_api_local',
    format(
      'host=%s dbname=%s user=fsa_api_local password=fsa-api-local-only',
      host(server_addr),
      current_database()
    )
  );
  perform extensions.dblink_exec('fsa_api_local', 'begin');
  perform extensions.dblink_exec('fsa_api_local', 'set local role authenticated');
  perform extensions.dblink_exec(
    'fsa_api_local',
    $sql$set local request.jwt.claims = '{"sub": "11111111-1111-4111-8111-111111111111"}'$sql$
  );

  return next results_eq(
    $sql$
      select * from extensions.dblink(
        'fsa_api_local', 'select current_user::text, auth.uid()::text'
      ) as t(role_name text, uid text)
    $sql$,
    $sql$values ('authenticated', '11111111-1111-4111-8111-111111111111')$sql$,
    'a session logged in as fsa_api_local switches to authenticated with A''s claims'
  );
  return next results_eq(
    $sql$
      select * from extensions.dblink(
        'fsa_api_local', 'select count(*) from public.invoices'
      ) as t(n bigint)
    $sql$,
    'values (0::bigint)',
    'that session reads invoices through RLS (no committed rows are visible)'
  );
  return next throws_ok(
    $sql$select extensions.dblink_exec('fsa_api_local', 'set local role anon')$sql$,
    '42501',
    null,
    'fsa_api_local cannot switch to any other client role (anon)'
  );

  perform extensions.dblink_disconnect('fsa_api_local');
end
$$;
select * from pg_temp.fsa_api_local_login_tests();

-- ---------------------------------------------------------------------------------------
-- anon: no access to anything in public (18 tests).
set local role anon;
select throws_ok(
  format('select * from public.%I', name), '42501', null, format('anon cannot read %s', name)
)
from rls_tables order by name;
reset role;

-- ---------------------------------------------------------------------------------------
-- Account deletion: deleting A from auth.users removes every row A owns (14 tests) and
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

-- ---------------------------------------------------------------------------------------
-- Integrity, on user B's remaining rows, written as the API would (fsa_api).
-- B: order b...01, invoice b...02 (the order's source), item b...03.
set local role fsa_api;

-- CHECK constraints (20 tests, 23514). A new invoice row defaults to `processing`.
select throws_ok(sql, '23514', null, description)
from (values
  (
    $$insert into public.invoices (user_id, sha256, confidence)
      values ('22222222-2222-4222-8222-222222222222', repeat('c', 64), 1.5)$$,
    'invoice confidence above 1 is refused'
  ),
  (
    $$insert into public.invoices (user_id, sha256, confidence)
      values ('22222222-2222-4222-8222-222222222222', repeat('c', 64), -0.1)$$,
    'invoice confidence below 0 is refused'
  ),
  (
    $$insert into public.invoices (id, user_id, sha256, status, snapshot_status, storage_path)
      values ('b0000000-0000-4000-8000-000000000010', '22222222-2222-4222-8222-222222222222',
        repeat('c', 64), 'parsed', 'stored',
        '22222222-2222-4222-8222-222222222222/b0000000-0000-4000-8000-000000000011/20261214T093015123456Z')$$,
    'a PDF path naming another invoice id is refused'
  ),
  (
    $$insert into public.invoices (id, user_id, sha256, status, snapshot_status, storage_path)
      values ('b0000000-0000-4000-8000-000000000010', '22222222-2222-4222-8222-222222222222',
        repeat('c', 64), 'parsed', 'stored',
        '11111111-1111-4111-8111-111111111111/b0000000-0000-4000-8000-000000000010/20261214T093015123456Z')$$,
    'a PDF path in another user''s prefix is refused'
  ),
  (
    $$insert into public.invoices (id, user_id, sha256, status, snapshot_status, storage_path)
      values ('b0000000-0000-4000-8000-000000000010', '22222222-2222-4222-8222-222222222222',
        repeat('c', 64), 'parsed', 'stored',
        '22222222-2222-4222-8222-222222222222/b0000000-0000-4000-8000-000000000010')$$,
    'a PDF path without its attempt segment is refused'
  ),
  (
    $$insert into public.invoices (id, user_id, sha256, status, snapshot_status, storage_path)
      values ('b0000000-0000-4000-8000-000000000010', '22222222-2222-4222-8222-222222222222',
        repeat('c', 64), 'parsed', 'stored',
        '22222222-2222-4222-8222-222222222222/b0000000-0000-4000-8000-000000000010/../x')$$,
    'a PDF path whose attempt segment is not a claim token is refused'
  ),
  (
    $$insert into public.invoices (id, user_id, sha256, status, error_code, storage_path)
      values ('b0000000-0000-4000-8000-000000000010', '22222222-2222-4222-8222-222222222222',
        repeat('c', 64), 'failed', 'pdf_unprocessable',
        '22222222-2222-4222-8222-222222222222/b0000000-0000-4000-8000-000000000010/20261214T093015123456Z')$$,
    'a failed invoice with a PDF path is refused'
  ),
  (
    $$insert into public.invoices (user_id, sha256, status, snapshot_status, error_code)
      values ('22222222-2222-4222-8222-222222222222', repeat('c', 64), 'parsed', 'stored',
        'pdf_unprocessable')$$,
    'an error code on a parsed invoice is refused'
  ),
  (
    $$insert into public.invoices (user_id, sha256, status, snapshot_status)
      values ('22222222-2222-4222-8222-222222222222', repeat('c', 64), 'needs_review', 'stored')$$,
    'needs_review without a review reason is refused'
  ),
  (
    $$insert into public.invoices (user_id, sha256, status)
      values ('22222222-2222-4222-8222-222222222222', repeat('c', 64), 'parsed')$$,
    'a parsed invoice without a snapshot status is refused'
  ),
  (
    $$insert into public.invoices (user_id, sha256)
      values ('22222222-2222-4222-8222-222222222222', 'not-a-sha256')$$,
    'a sha256 that is not 64 lowercase hex characters is refused'
  ),
  (
    $$insert into public.orders (user_id, platform, external_order_id, ordered_at,
        ordered_at_precision, completeness, item_total, discount_total, fee_total, tax_total,
        grand_total)
      values ('22222222-2222-4222-8222-222222222222', 'zomato', 'ORDER-X', now(), 'date',
        'complete', 1000, 100, 0, 0, 1100)$$,
    'a positive order discount total is refused'
  ),
  (
    $$insert into public.orders (user_id, platform, external_order_id, ordered_at,
        ordered_at_precision, completeness, item_total, discount_total, fee_total, tax_total,
        grand_total)
      values ('22222222-2222-4222-8222-222222222222', 'zomato', 'ORDER-X', now(), 'date',
        'complete', 1000, -2000, 0, 0, -1000)$$,
    'a negative order grand total is refused'
  ),
  (
    $$insert into public.order_charges (order_id, user_id, source_invoice_id, kind, label_raw,
        amount)
      values ('b0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222',
        'b0000000-0000-4000-8000-000000000002', 'discount', 'Discount', 100)$$,
    'a positive discount charge is refused'
  ),
  (
    $$insert into public.order_charges (order_id, user_id, source_invoice_id, kind, label_raw,
        amount, tax_component)
      values ('b0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222',
        'b0000000-0000-4000-8000-000000000002', 'delivery', 'Delivery fee', 100, 'cgst')$$,
    'a tax component on a non-tax charge is refused'
  ),
  (
    $$insert into public.order_items (order_id, user_id, source_invoice_id, line_no, line_kind,
        raw_name, quantity, unit_price, line_total)
      values ('b0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222',
        'b0000000-0000-4000-8000-000000000002', 9, 'item', 'Dish', 1, -100, -100)$$,
    'a negative item price is refused'
  ),
  (
    $$insert into public.order_items (order_id, user_id, source_invoice_id, line_no, line_kind,
        raw_name, quantity, unit_price, line_total)
      values ('b0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222',
        'b0000000-0000-4000-8000-000000000002', 9, 'item', 'Dish', 0, 100, 0)$$,
    'a zero quantity is refused'
  ),
  (
    $$insert into public.order_items (order_id, user_id, source_invoice_id, line_no, line_kind,
        parent_item_id, raw_name, quantity, unit_price, line_total)
      values ('b0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222',
        'b0000000-0000-4000-8000-000000000002', 9, 'item',
        'b0000000-0000-4000-8000-000000000003', 'Dish', 1, 100, 100)$$,
    'an item line with a parent is refused'
  ),
  (
    $$insert into public.consent_events (user_id, purpose, notice_version, notice_sha256,
        age_confirmed, action)
      values ('22222222-2222-4222-8222-222222222222', 'parse_and_show_invoices', 'v1',
        repeat('0', 64), false, 'granted')$$,
    'a consent grant without the 18+ confirmation is refused'
  ),
  (
    $$insert into public.merchants (platform, gstin, fssai) values ('zomato', null, null)$$,
    'a merchant with neither GSTIN nor FSSAI is refused'
  )
) as c(sql, description);

-- A child's source invoice must belong to the child's own order (2 tests, 23503).
insert into public.orders (
  id, user_id, platform, external_order_id, ordered_at, ordered_at_precision, completeness,
  item_total, discount_total, fee_total, tax_total, grand_total
)
values (
  'b0000000-0000-4000-8000-000000000005', '22222222-2222-4222-8222-222222222222', 'zomato',
  'ORDER-B2', now(), 'date', 'complete', 0, 0, 0, 0, 0
);
select throws_ok(
  $$insert into public.order_items (order_id, user_id, source_invoice_id, line_no, line_kind,
      raw_name, quantity, unit_price, line_total)
    values ('b0000000-0000-4000-8000-000000000005', '22222222-2222-4222-8222-222222222222',
      'b0000000-0000-4000-8000-000000000002', 7, 'item', 'Dish', 1, 100, 100)$$,
  '23503',
  null,
  'an item cannot take its source invoice from another order'
);
select throws_ok(
  $$insert into public.order_charges (order_id, user_id, source_invoice_id, kind, label_raw,
      amount)
    values ('b0000000-0000-4000-8000-000000000005', '22222222-2222-4222-8222-222222222222',
      'b0000000-0000-4000-8000-000000000002', 'delivery', 'Delivery fee', 100)$$,
  '23503',
  null,
  'a charge cannot take its source invoice from another order'
);

-- Deleting one invoice (M2 design 7.9): refused while it is the source of children; allowed
-- once the children are rebuilt from the next-ranked invoice b...04 (6 tests).
select throws_ok(
  $$delete from public.invoices where id = 'b0000000-0000-4000-8000-000000000002'$$,
  '23503',
  null,
  'a source invoice cannot be deleted while items and charges still point at it'
);

insert into public.invoices (
  id, user_id, order_id, platform, doc_kind, external_order_id, sha256, status, snapshot_status
)
values (
  'b0000000-0000-4000-8000-000000000004', '22222222-2222-4222-8222-222222222222',
  'b0000000-0000-4000-8000-000000000001', 'zomato', 'combined', 'ORDER-b', repeat('d', 64),
  'parsed', 'stored'
);
-- An add-on under the existing item, for the parent cascade below.
insert into public.order_items (
  id, order_id, user_id, source_invoice_id, line_no, line_kind, parent_item_id, raw_name,
  quantity, unit_price, line_total
)
values (
  'b0000000-0000-4000-8000-000000000006', 'b0000000-0000-4000-8000-000000000001',
  '22222222-2222-4222-8222-222222222222', 'b0000000-0000-4000-8000-000000000002', 2, 'addon',
  'b0000000-0000-4000-8000-000000000003', 'Extra Cheese', 1, 0, 0
);

select lives_ok(
  $$update public.order_items set source_invoice_id = 'b0000000-0000-4000-8000-000000000004'
    where order_id = 'b0000000-0000-4000-8000-000000000001'$$,
  'items move to the next-ranked invoice of the same order'
);
select lives_ok(
  $$update public.order_charges set source_invoice_id = 'b0000000-0000-4000-8000-000000000004'
    where order_id = 'b0000000-0000-4000-8000-000000000001'$$,
  'charges move to the next-ranked invoice of the same order'
);
select lives_ok(
  $$delete from public.invoices where id = 'b0000000-0000-4000-8000-000000000002'$$,
  'the invoice deletes cleanly once it is no longer a source'
);
select is_empty(
  $$select 1 from public.invoice_snapshots
      where invoice_id = 'b0000000-0000-4000-8000-000000000002'
    union all
    select 1 from public.parse_feedback where invoice_id = 'b0000000-0000-4000-8000-000000000002'$$,
  'deleting an invoice deletes its snapshot and feedback'
);

-- An add-on goes with its parent line (2 tests).
select lives_ok(
  $$delete from public.order_items where id = 'b0000000-0000-4000-8000-000000000003'$$,
  'a parent item line can be deleted'
);
select is_empty(
  $$select 1 from public.order_items where id = 'b0000000-0000-4000-8000-000000000006'$$,
  'its add-on is deleted with it'
);

-- Deleting an order (M2 design 7.9) removes its invoices and everything under them, in one
-- statement (7 tests).
insert into public.invoice_snapshots (invoice_id, user_id, ciphertext, schema_version)
values (
  'b0000000-0000-4000-8000-000000000004', '22222222-2222-4222-8222-222222222222', '\x00', 1
);
insert into public.parse_feedback (user_id, invoice_id, note)
values (
  '22222222-2222-4222-8222-222222222222', 'b0000000-0000-4000-8000-000000000004', 'test note'
);
select lives_ok(
  $$delete from public.orders where id = 'b0000000-0000-4000-8000-000000000001'$$,
  'an order with invoices, items, charges, corrections, snapshot and feedback deletes'
);
select is_empty(
  format(
    'select 1 from public.%I where user_id = %L', name, '22222222-2222-4222-8222-222222222222'
  ),
  format('deleting the order removed user B''s %s', name)
)
from (values
  ('invoices'),
  ('order_items'),
  ('order_charges'),
  ('order_corrections'),
  ('invoice_snapshots'),
  ('parse_feedback')
) as t(name);
select results_eq(
  $$select id from public.orders where user_id = '22222222-2222-4222-8222-222222222222'$$,
  $$values ('b0000000-0000-4000-8000-000000000005'::uuid)$$,
  'only the deleted order went; the user''s other order stays'
);

reset role;

select * from finish();
rollback;
