-- The jobs role and the audit details (20261219083156_jobs_role_and_event_details.sql, M2c-2
-- spec 5.2 and 5.4): `fsa_jobs` inherits the API's grants, `security_events` is append-only for
-- the API, and `security_events.details` holds a small JSON object or nothing.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(15);

-- The role.
select has_role('fsa_jobs', 'the fsa_jobs group role exists');
select is(
  (
    select array[rolcanlogin, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication]
    from pg_roles
    where rolname = 'fsa_jobs'
  ),
  array[false, false, false, false, false, false],
  'fsa_jobs is a plain NOLOGIN group role without BYPASSRLS or any admin attribute'
);
select ok(
  pg_has_role('fsa_jobs', 'fsa_api', 'USAGE'),
  'fsa_jobs is a member of fsa_api and inherits its grants'
);

-- The local logins (supabase/seed.sql): the jobs login is in fsa_jobs, the API login is not.
select ok(
  pg_has_role('fsa_jobs_local', 'fsa_jobs', 'USAGE'),
  'fsa_jobs_local is a member of fsa_jobs'
);
select is(
  (select rolcanlogin from pg_roles where rolname = 'fsa_jobs_local'),
  true,
  'fsa_jobs_local can log in'
);
select ok(
  not pg_has_role('fsa_api_local', 'fsa_jobs', 'MEMBER'),
  'fsa_api_local is not a member of fsa_jobs (the API host cannot run the purges)'
);

-- security_events is append-only for the API.
select ok(
  not has_table_privilege('fsa_api', 'public.security_events', 'DELETE'),
  'fsa_api cannot delete security_events'
);
select ok(
  not has_table_privilege('fsa_api', 'public.security_events', 'UPDATE'),
  'fsa_api cannot update security_events'
);
select ok(
  has_table_privilege('fsa_api', 'public.security_events', 'INSERT'),
  'fsa_api can still insert security_events'
);
select ok(
  has_table_privilege('fsa_api', 'public.security_events', 'SELECT'),
  'fsa_api can still read security_events'
);

-- security_events.details.
select col_type_is(
  'public', 'security_events', 'details', 'jsonb', 'security_events.details is jsonb'
);
select col_is_null(
  'public', 'security_events', 'details', 'security_events.details is nullable (most events)'
);
select throws_ok(
  $$insert into public.security_events (event, details) values ('job_run', '[1, 2]')$$,
  '23514',
  null,
  'a details array is refused'
);
select throws_ok(
  format(
    'insert into public.security_events (event, details) values (%L, %L::jsonb)',
    'job_run',
    jsonb_build_object('pad', repeat('x', 2048))
  ),
  '23514',
  null,
  'details longer than 2048 bytes are refused'
);
select lives_ok(
  $$insert into public.security_events (event, details)
    values ('job_run', '{"command": "x", "counts": {"a": 1}}')$$,
  'a details object is accepted'
);

select * from finish();
rollback;
