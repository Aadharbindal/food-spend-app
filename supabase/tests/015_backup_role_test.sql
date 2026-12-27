-- The backup role (20261227100000_backup_role.sql, M4 design 6.4): it reads everything and changes
-- nothing, and the API's and the jobs' roles are kept out of it.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(6);

select is(
  (
    select array[rolcanlogin, rolsuper, rolbypassrls, rolcreaterole, rolcreatedb, rolreplication]
    from pg_roles
    where rolname = 'fsa_backup'
  ),
  array[false, false, true, false, false, false],
  'fsa_backup is a NOLOGIN group role with BYPASSRLS and no admin attribute'
);
select is_empty(
  $$select oid::regclass from pg_class
    where relnamespace in ('public'::regnamespace, 'auth'::regnamespace)
      and relkind in ('r', 'p')
      and not has_table_privilege('fsa_backup', oid, 'SELECT')$$,
  'fsa_backup can read every table of public and auth'
);
select is_empty(
  $$select oid::regclass from pg_class
    where relnamespace in ('public'::regnamespace, 'auth'::regnamespace, 'storage'::regnamespace)
      and relkind in ('r', 'p')
      and has_table_privilege('fsa_backup', oid, 'INSERT, UPDATE, DELETE, TRUNCATE')$$,
  'fsa_backup can change no table'
);
select ok(
  not pg_has_role('fsa_api', 'fsa_backup', 'MEMBER')
  and not pg_has_role('fsa_jobs', 'fsa_backup', 'MEMBER'),
  'neither fsa_api nor fsa_jobs is a member'
);
select ok(
  not pg_has_role('fsa_api_local', 'fsa_backup', 'MEMBER')
  and not pg_has_role('fsa_jobs_local', 'fsa_backup', 'MEMBER')
  and not pg_has_role('authenticator', 'fsa_backup', 'MEMBER'),
  'no login of the API, the jobs or the REST API can become fsa_backup'
);
-- The local login (supabase/seed.sql).
select ok(
  pg_has_role('fsa_backup_local', 'fsa_backup', 'MEMBER')
  and (select rolcanlogin and not rolbypassrls from pg_roles where rolname = 'fsa_backup_local'),
  'fsa_backup_local can log in and become fsa_backup'
);

select * from finish();
rollback;
