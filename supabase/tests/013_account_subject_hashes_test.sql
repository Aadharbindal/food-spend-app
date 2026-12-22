-- The account's subject-hash history (*_account_subject_hashes.sql, M2c-2 spec 5.5):
-- * `public.account_subject_hashes` holds each hash an account consented under with the window
--   it held the address: one row per (user_id, subject_hash, first_seen_at), at most one open
--   (last_seen_at null) per account and hash, and a window never ends before it starts;
-- * no client role (anon, authenticated) has any grant on it and RLS is on; fsa_api may read,
--   insert and set last_seen_at, nothing else (the rows go with the profile, by the cascade);
-- * deleting the profile, or the Auth user above it, removes the account's rows.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(21);

-- Allows this (rolled-back) transaction to act as fsa_api, as in 002.
grant fsa_api to postgres with set true, inherit false;
-- pgTAP lives in the extensions schema, which fsa_api cannot use.
grant usage on schema extensions to fsa_api;

-- ---------------------------------------------------------------------------------------
-- Shape (6 tests).
select has_table('public', 'account_subject_hashes', 'account_subject_hashes exists');
select columns_are(
  'public', 'account_subject_hashes',
  array['user_id', 'subject_hash', 'hmac_key_id', 'first_seen_at', 'last_seen_at'],
  'account_subject_hashes has exactly its five columns'
);
select col_is_pk(
  'public', 'account_subject_hashes', array['user_id', 'subject_hash', 'first_seen_at'],
  'the primary key is (user_id, subject_hash, first_seen_at)'
);
select fk_ok(
  'public', 'account_subject_hashes', 'user_id', 'public', 'profiles', 'id',
  'user_id references profiles(id)'
);
select is(
  (
    select confdeltype::text
    from pg_constraint
    where conrelid = 'public.account_subject_hashes'::regclass and contype = 'f'
  ),
  'c',
  'the foreign key cascades on delete'
);
select is(
  (
    select array_agg(attname::text order by attname)
    from pg_attribute
    where attrelid = 'public.account_subject_hashes'::regclass
      and attnum > 0 and not attisdropped and attnotnull
  ),
  array['first_seen_at', 'hmac_key_id', 'subject_hash', 'user_id'],
  'every column but last_seen_at is not null'
);

-- ---------------------------------------------------------------------------------------
-- Grants and RLS (7 tests).
select table_privs_are(
  'public', 'account_subject_hashes', 'anon', array[]::text[], 'anon: nothing'
);
select table_privs_are(
  'public', 'account_subject_hashes', 'authenticated', array[]::text[], 'authenticated: nothing'
);
select table_privs_are(
  'public', 'account_subject_hashes', 'fsa_api', array['SELECT', 'INSERT'],
  'fsa_api: SELECT and INSERT only, at table level'
);
select ok(
  has_column_privilege('fsa_api', 'public.account_subject_hashes', 'last_seen_at', 'UPDATE'),
  'fsa_api may set last_seen_at (closing a window)'
);
select is(
  (
    select array_agg(attname::text order by attname)
    from pg_attribute
    where attrelid = 'public.account_subject_hashes'::regclass
      and attnum > 0 and not attisdropped
      and has_column_privilege('fsa_api', attrelid, attnum, 'UPDATE')
  ),
  array['last_seen_at'],
  'last_seen_at is the only column fsa_api may update'
);
select ok(
  (select relrowsecurity from pg_class where oid = 'public.account_subject_hashes'::regclass),
  'RLS is enabled'
);
select is(
  (
    select count(*)
    from pg_policies
    where schemaname = 'public' and tablename = 'account_subject_hashes'
      and roles <> array['fsa_api']::name[]
  ),
  0::bigint,
  'no policy names any role but fsa_api'
);

-- ---------------------------------------------------------------------------------------
-- Writes as fsa_api, and the cascade (8 tests).
insert into auth.users (id, email)
values
  ('11111111-1111-4111-8111-111111111111', 'hashes-a@example.test'),
  ('22222222-2222-4222-8222-222222222222', 'hashes-b@example.test');
insert into public.profiles (id)
values ('11111111-1111-4111-8111-111111111111'), ('22222222-2222-4222-8222-222222222222');

set local role fsa_api;
insert into public.account_subject_hashes (user_id, subject_hash, hmac_key_id, first_seen_at)
values
  ('11111111-1111-4111-8111-111111111111', repeat('a', 64), 'k1', now()),
  ('11111111-1111-4111-8111-111111111111', repeat('b', 64), 'k1', now()),
  ('22222222-2222-4222-8222-222222222222', repeat('a', 64), 'k1', now());

select results_eq(
  'select count(*) from public.account_subject_hashes',
  'values (3::bigint)',
  'fsa_api reads the rows it wrote'
);
select throws_ok(
  $$insert into public.account_subject_hashes (user_id, subject_hash, hmac_key_id, first_seen_at)
    values ('11111111-1111-4111-8111-111111111111', 'not-a-hash', 'k1', now())$$,
  '23514',
  null,
  'a subject hash that is not 64 hex characters is refused'
);
select throws_ok(
  $$insert into public.account_subject_hashes (user_id, subject_hash, hmac_key_id, first_seen_at)
    values ('11111111-1111-4111-8111-111111111111', repeat('a', 64), 'k1', now() + interval '1 s')$$,
  '23505',
  null,
  'a second open window for the same account and hash is refused'
);
select throws_ok(
  $$update public.account_subject_hashes set last_seen_at = first_seen_at - interval '1 s'$$,
  '23514',
  null,
  'a window cannot end before it starts'
);
select throws_ok(
  $$update public.account_subject_hashes set first_seen_at = now()$$,
  '42501',
  null,
  'fsa_api cannot update any other column'
);
select throws_ok(
  $$delete from public.account_subject_hashes$$,
  '42501',
  null,
  'fsa_api cannot delete a row'
);
reset role;

delete from public.profiles where id = '11111111-1111-4111-8111-111111111111';
select results_eq(
  'select user_id from public.account_subject_hashes',
  $$values ('22222222-2222-4222-8222-222222222222'::uuid)$$,
  'deleting a profile removes its hashes and keeps the other account''s'
);

delete from auth.users where id = '22222222-2222-4222-8222-222222222222';
select is_empty(
  'select 1 from public.account_subject_hashes',
  'deleting the Auth user cascades through the profile to its hashes'
);

select * from finish();
rollback;
