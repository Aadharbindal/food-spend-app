-- The consent-audit purge (*_consent_audit_purge.sql, M2c-2 spec 6.4, preflight F1):
-- * `public.purge_consent_audit(p_now)` deletes the rows whose last event
--   (`greatest(granted_at, withdrawn_at, account_deleted_at)`) is more than 3 years old and
--   returns how many. It is SECURITY DEFINER (owned by postgres, empty search_path),
--   executable by fsa_jobs only, and the age is measured from `least(p_now, now())`;
-- * the append-only trigger lets a DELETE through only as postgres (the function's owner) and
--   only for a row 3 years past its last event as of now(); a direct DELETE by fsa_api or
--   fsa_jobs is still refused, TRUNCATE is still refused, and UPDATE is still limited to setting
--   withdrawn_at and account_deleted_at once.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(29);

-- Allows this (rolled-back) transaction to act as fsa_api and fsa_jobs, as in 003.
grant fsa_api to postgres with set true, inherit false;
grant fsa_jobs to postgres with set true, inherit false;
-- pgTAP lives in the extensions schema, which fsa_api (and so fsa_jobs) cannot use.
grant usage on schema extensions to fsa_api;

-- ---------------------------------------------------------------------------------------
-- Shape (7 tests).
select has_function(
  'public', 'purge_consent_audit', array['timestamp with time zone'],
  'purge_consent_audit(timestamptz) exists'
);
select function_returns(
  'public', 'purge_consent_audit', array['timestamp with time zone'], 'integer',
  'purge_consent_audit returns integer'
);
select is_definer(
  'public', 'purge_consent_audit', array['timestamp with time zone'],
  'purge_consent_audit is SECURITY DEFINER'
);
select function_owner_is(
  'public', 'purge_consent_audit', array['timestamp with time zone'], 'postgres',
  'purge_consent_audit is owned by postgres'
);
select is(
  (
    select proconfig
    from pg_proc
    where oid = 'public.purge_consent_audit(timestamptz)'::regprocedure
  ),
  array['search_path=""'],
  'purge_consent_audit has an empty search_path'
);
select volatility_is(
  'public', 'purge_consent_audit', array['timestamp with time zone'], 'volatile',
  'purge_consent_audit is volatile'
);
-- The trigger stays INVOKER: current_user in it is whoever runs the DELETE.
select isnt_definer(
  'public', 'consent_audit_append_only', array[]::text[],
  'consent_audit_append_only is still SECURITY INVOKER'
);

-- ---------------------------------------------------------------------------------------
-- Privileges (6 tests): fsa_jobs only, never the API's role.
select function_privs_are(
  'public', 'purge_consent_audit', array['timestamp with time zone'], r.role_name, r.privs,
  format('privileges of %s on purge_consent_audit', r.role_name)
)
from (values
  ('fsa_jobs', array['EXECUTE']),
  ('fsa_api', array[]::text[]),
  ('authenticated', array[]::text[]),
  ('anon', array[]::text[]),
  ('service_role', array[]::text[])
) as r(role_name, privs);
select ok(
  not has_function_privilege('public', 'public.purge_consent_audit(timestamptz)', 'EXECUTE'),
  'PUBLIC may not execute purge_consent_audit'
);

-- ---------------------------------------------------------------------------------------
-- Fixture, written as postgres. Ages are measured from now(), the transaction's start, which
-- stays the same for the whole test. Each row is checked by its id; older rows already in the
-- local database are purged by the first call, so later counts are exact.
create temporary table purge_fixture (
  id uuid primary key,
  label text not null,
  granted_at timestamptz not null,
  withdrawn_at timestamptz,
  account_deleted_at timestamptz
) on commit drop;
insert into purge_fixture
values
  (
    'ca000000-0000-4000-8000-000000000001', 'granted 3 years and a second ago',
    now() - interval '3 years 1 second', null, null
  ),
  (
    'ca000000-0000-4000-8000-000000000002', 'granted exactly 3 years ago',
    now() - interval '3 years', null, null
  ),
  (
    'ca000000-0000-4000-8000-000000000003', 'granted a second under 3 years ago',
    now() - interval '3 years' + interval '1 second', null, null
  ),
  (
    'ca000000-0000-4000-8000-000000000004', 'withdrawn a second under 3 years ago',
    now() - interval '5 years', now() - interval '3 years' + interval '1 second', null
  ),
  (
    'ca000000-0000-4000-8000-000000000005', 'deleted a second under 3 years ago',
    now() - interval '5 years', now() - interval '4 years',
    now() - interval '3 years' + interval '1 second'
  ),
  (
    'ca000000-0000-4000-8000-000000000006', 'withdrawn 3 years and a second ago',
    now() - interval '5 years', now() - interval '3 years 1 second', null
  ),
  (
    'ca000000-0000-4000-8000-000000000007', 'deleted 3 years and a second ago',
    now() - interval '5 years', null, now() - interval '3 years 1 second'
  );

create function pg_temp.add_fixture_row(p_id uuid) returns void language sql as $$
  insert into public.consent_audit (
    id, subject_hash, hmac_key_id, notice_version, age_confirmed,
    granted_at, withdrawn_at, account_deleted_at
  )
  select f.id, repeat('c', 64), 'test-hmac-kid', 'v1', true,
    f.granted_at, f.withdrawn_at, f.account_deleted_at
  from pg_temp.purge_fixture f
  where f.id = p_id
$$;

select pg_temp.add_fixture_row(id) from purge_fixture;

create function pg_temp.surviving_fixture() returns text[] language sql as $$
  select array_agg(f.label order by f.id)
  from pg_temp.purge_fixture f
  join public.consent_audit a using (id)
$$;

-- ---------------------------------------------------------------------------------------
-- Direct deletes stay refused (5 tests), even of a row old enough to purge.
set local role fsa_api;
select throws_ok(
  $$select public.purge_consent_audit(now())$$,
  '42501',
  null,
  'fsa_api cannot execute purge_consent_audit'
);
select throws_ok(
  $$delete from public.consent_audit where id = 'ca000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: rows cannot be deleted',
  'fsa_api cannot delete a consent_audit row directly, even an old one'
);
reset role;
set local role fsa_jobs;
select throws_ok(
  $$delete from public.consent_audit where id = 'ca000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: rows cannot be deleted',
  'fsa_jobs cannot delete a consent_audit row directly, only through the function'
);
reset role;
-- The age is checked in the trigger too, not only in the function.
select throws_ok(
  $$delete from public.consent_audit where id = 'ca000000-0000-4000-8000-000000000003'$$,
  '23001',
  'consent_audit is append-only: rows cannot be deleted',
  'even the owner cannot delete a row younger than 3 years'
);
select throws_ok(
  'truncate public.consent_audit',
  '23001',
  'consent_audit is append-only: rows cannot be deleted',
  'consent_audit still cannot be truncated, even by its owner'
);

-- ---------------------------------------------------------------------------------------
-- A caller cannot shorten the age (2 tests): a p_now ten years ahead still measures from
-- now(), so only rows whose last event is more than 3 years old go.
set local role fsa_jobs;
select lives_ok(
  $$select public.purge_consent_audit(now() + interval '10 years')$$,
  'fsa_jobs can execute purge_consent_audit'
);
reset role;
select is(
  pg_temp.surviving_fixture(),
  array[
    'granted exactly 3 years ago',
    'granted a second under 3 years ago',
    'withdrawn a second under 3 years ago',
    'deleted a second under 3 years ago'
  ],
  'a future p_now purges only what now() would; the latest of the three events counts'
);

-- ---------------------------------------------------------------------------------------
-- The boundary at p_now = now() (2 tests).
select pg_temp.add_fixture_row('ca000000-0000-4000-8000-000000000001');
set local role fsa_jobs;
select is(
  public.purge_consent_audit(now()),
  1,
  'purge_consent_audit returns how many rows it deleted'
);
reset role;
select is(
  pg_temp.surviving_fixture(),
  array[
    'granted exactly 3 years ago',
    'granted a second under 3 years ago',
    'withdrawn a second under 3 years ago',
    'deleted a second under 3 years ago'
  ],
  'a row 3 years and a second past its last event is deleted; exactly 3 years or younger is kept'
);

-- ---------------------------------------------------------------------------------------
-- An earlier p_now keeps more (2 tests): the cutoff is p_now - 3 years.
select pg_temp.add_fixture_row('ca000000-0000-4000-8000-000000000001');
set local role fsa_jobs;
select is(
  public.purge_consent_audit(now() - interval '1 hour'),
  0,
  'with p_now an hour ago, nothing is old enough'
);
reset role;
select ok(
  'granted 3 years and a second ago' = any(pg_temp.surviving_fixture()),
  'with p_now an hour ago, a row 3 years and a second old is kept'
);

-- ---------------------------------------------------------------------------------------
-- A null p_now means now() (1 test).
set local role fsa_jobs;
select is(
  public.purge_consent_audit(null),
  1,
  'a null p_now purges as of now()'
);
reset role;

-- ---------------------------------------------------------------------------------------
-- UPDATE is still limited to setting withdrawn_at and account_deleted_at once (4 tests).
set local role fsa_api;
select throws_ok(
  $$update public.consent_audit set granted_at = now()
    where id = 'ca000000-0000-4000-8000-000000000002'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'granted_at cannot be changed (it would make an old row young)'
);
select lives_ok(
  $$update public.consent_audit set withdrawn_at = now()
    where id = 'ca000000-0000-4000-8000-000000000002'$$,
  'withdrawn_at can still be set once'
);
select throws_ok(
  $$update public.consent_audit set withdrawn_at = now() - interval '4 years'
    where id = 'ca000000-0000-4000-8000-000000000002'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'a set withdrawn_at still cannot be changed'
);
select throws_ok(
  $$update public.consent_audit set account_deleted_at = null
    where id = 'ca000000-0000-4000-8000-000000000005'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'a set account_deleted_at still cannot be cleared'
);
reset role;

select * from finish();
rollback;
