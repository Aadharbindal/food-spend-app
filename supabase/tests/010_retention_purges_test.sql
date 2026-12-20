-- The security-events purge (*_retention_purges.sql, M2c-2 spec 6.3, preflight F1):
-- `public.purge_security_events(p_now)` deletes the events more than 1 year old and returns how
-- many. It is SECURITY DEFINER (owned by postgres, empty search_path), executable by fsa_jobs
-- only, and the age is measured from `least(p_now, now())`, so a caller can only keep more.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(21);

-- Allows this (rolled-back) transaction to act as fsa_api and fsa_jobs, as in 003.
grant fsa_api to postgres with set true, inherit false;
grant fsa_jobs to postgres with set true, inherit false;
-- pgTAP lives in the extensions schema, which fsa_api (and so fsa_jobs) cannot use.
grant usage on schema extensions to fsa_api;

-- ---------------------------------------------------------------------------------------
-- Shape (6 tests).
select has_function(
  'public', 'purge_security_events', array['timestamp with time zone'],
  'purge_security_events(timestamptz) exists'
);
select function_returns(
  'public', 'purge_security_events', array['timestamp with time zone'], 'integer',
  'purge_security_events returns integer'
);
select is_definer(
  'public', 'purge_security_events', array['timestamp with time zone'],
  'purge_security_events is SECURITY DEFINER'
);
select function_owner_is(
  'public', 'purge_security_events', array['timestamp with time zone'], 'postgres',
  'purge_security_events is owned by postgres'
);
select is(
  (
    select proconfig
    from pg_proc
    where oid = 'public.purge_security_events(timestamptz)'::regprocedure
  ),
  array['search_path=""'],
  'purge_security_events has an empty search_path'
);
select volatility_is(
  'public', 'purge_security_events', array['timestamp with time zone'], 'volatile',
  'purge_security_events is volatile'
);

-- ---------------------------------------------------------------------------------------
-- Privileges (7 tests): fsa_jobs only. fsa_jobs is a member of fsa_api, never the reverse,
-- so the API's login cannot purge audit evidence.
select function_privs_are(
  'public', 'purge_security_events', array['timestamp with time zone'], r.role_name, r.privs,
  format('privileges of %s on purge_security_events', r.role_name)
)
from (values
  ('fsa_jobs', array['EXECUTE']),
  ('fsa_api', array[]::text[]),
  ('authenticated', array[]::text[]),
  ('anon', array[]::text[]),
  ('service_role', array[]::text[])
) as r(role_name, privs);
select ok(
  not has_function_privilege('public', 'public.purge_security_events(timestamptz)', 'EXECUTE'),
  'PUBLIC may not execute purge_security_events'
);
-- The function is the only way to remove events: neither role may DELETE or TRUNCATE them.
select ok(
  not has_table_privilege('fsa_jobs', 'public.security_events', 'DELETE')
  and not has_table_privilege('fsa_jobs', 'public.security_events', 'TRUNCATE')
  and not has_table_privilege('fsa_api', 'public.security_events', 'TRUNCATE'),
  'neither fsa_jobs nor fsa_api may delete or truncate security_events directly'
);

-- ---------------------------------------------------------------------------------------
-- Fixture, written as postgres (the owner). Ages are measured from now(), the transaction's
-- start, which stays the same for the whole test. Each row is checked by its id; older events
-- already in the local database are purged by the first call, so later counts are exact.
insert into public.security_events (id, event, at)
values
  ('a0000000-0000-4000-8000-000000000001', 'test_purge', now() - interval '1 year 1 second'),
  ('a0000000-0000-4000-8000-000000000002', 'test_purge', now() - interval '1 year'),
  (
    'a0000000-0000-4000-8000-000000000003',
    'test_purge',
    now() - interval '1 year' + interval '1 second'
  ),
  ('a0000000-0000-4000-8000-000000000004', 'test_purge', now() - interval '1 day');

create temporary table purge_fixture (id uuid primary key, label text not null) on commit drop;
insert into purge_fixture
values
  ('a0000000-0000-4000-8000-000000000001', 'a year and a second old'),
  ('a0000000-0000-4000-8000-000000000002', 'exactly a year old'),
  ('a0000000-0000-4000-8000-000000000003', 'a second younger than a year'),
  ('a0000000-0000-4000-8000-000000000004', 'a day old');

create function pg_temp.surviving_fixture() returns text[] language sql as $$
  select array_agg(f.label order by f.id)
  from pg_temp.purge_fixture f
  join public.security_events e using (id)
$$;

create function pg_temp.add_year_and_a_second_old_event() returns void language sql as $$
  insert into public.security_events (id, event, at)
  values ('a0000000-0000-4000-8000-000000000001', 'test_purge', now() - interval '1 year 1 second')
$$;

-- ---------------------------------------------------------------------------------------
-- The API's role may not execute it (1 test).
set local role fsa_api;
select throws_ok(
  $$select public.purge_security_events(now())$$,
  '42501',
  null,
  'fsa_api cannot execute purge_security_events'
);
reset role;

-- ---------------------------------------------------------------------------------------
-- A caller cannot shorten the age (2 tests): a p_now ten years ahead still measures from
-- now(), so nothing younger than a year goes.
set local role fsa_jobs;
select lives_ok(
  $$select public.purge_security_events(now() + interval '10 years')$$,
  'fsa_jobs can execute purge_security_events'
);
reset role;
select is(
  pg_temp.surviving_fixture(),
  array['exactly a year old', 'a second younger than a year', 'a day old'],
  'a future p_now purges only what now() would: nothing a year old or younger'
);

-- ---------------------------------------------------------------------------------------
-- The boundary at p_now = now() (2 tests).
select pg_temp.add_year_and_a_second_old_event();
set local role fsa_jobs;
select is(
  public.purge_security_events(now()),
  1,
  'purge_security_events returns how many events it deleted'
);
reset role;
select is(
  pg_temp.surviving_fixture(),
  array['exactly a year old', 'a second younger than a year', 'a day old'],
  'an event a year and a second old is deleted; one exactly a year old or younger is kept'
);

-- ---------------------------------------------------------------------------------------
-- An earlier p_now keeps more (2 tests): the cutoff is p_now - 1 year.
select pg_temp.add_year_and_a_second_old_event();
set local role fsa_jobs;
select is(
  public.purge_security_events(now() - interval '1 hour'),
  0,
  'with p_now an hour ago, nothing is old enough'
);
reset role;
select is(
  pg_temp.surviving_fixture(),
  array[
    'a year and a second old',
    'exactly a year old',
    'a second younger than a year',
    'a day old'
  ],
  'with p_now an hour ago, an event a year and a second old is kept'
);

-- ---------------------------------------------------------------------------------------
-- A null p_now means now() (1 test).
set local role fsa_jobs;
select is(
  public.purge_security_events(null),
  1,
  'a null p_now purges as of now()'
);
reset role;

select * from finish();
rollback;
