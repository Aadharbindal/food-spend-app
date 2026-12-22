-- The jobs role, an append-only security_events for the API, and security_events.details
-- (M2c-2 spec 5.2 and 5.4). Pinned by supabase/tests/009_jobs_role_test.sql and
-- 001_grants_test.sql.

-- fsa_jobs: the group role of the `fsa-jobs` CLI. A member of fsa_api, so it inherits exactly
-- the API's table grants and `TO fsa_api` policies; later migrations grant it, and only it,
-- EXECUTE on the audit purge functions. NOLOGIN: each environment creates its own login role
-- as a member (local: `fsa_jobs_local` in supabase/seed.sql), and the API's login stays in
-- fsa_api only, so a compromised API host cannot purge audit evidence. Roles are cluster-wide
-- and survive a `db reset`, hence the existence check; the grant is repeated so an existing
-- role is still put in fsa_api.
do $$
begin
  if not exists (select 1 from pg_roles where rolname = 'fsa_jobs') then
    create role fsa_jobs nologin nosuperuser nocreatedb nocreaterole noreplication nobypassrls
      in role fsa_api;
  else
    grant fsa_api to fsa_jobs;
  end if;
end
$$;

-- security_events is append-only for the API: no API code updates or deletes an event, so the
-- blanket DML grant of the rls_policies migration is narrowed to SELECT and INSERT. Old events
-- are removed only by the jobs' purge function (spec 6.3).
revoke update, delete on public.security_events from fsa_api;

-- details: the counts and ids of a job event (for example `job_run`), never personal data.
-- A JSON object of at most 2 KB, so it cannot grow into a data store.
alter table public.security_events
  add column details jsonb
  constraint security_events_details_check check (
    details is null
    or (jsonb_typeof(details) = 'object' and octet_length(details::text) <= 2048)
  );

comment on column public.security_events.details is
  'Counts and ids of a job event (a JSON object of at most 2 KB); null for most events. Never '
  'personal data.';
