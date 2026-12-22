-- The security-events retention purge (M2c-2 spec 6.3, preflight F1). Pinned by
-- supabase/tests/010_retention_purges_test.sql and 003_functions_test.sql.
--
-- security_events is append-only for the API (20261219083156_jobs_role_and_event_details.sql):
-- no role but the owner may DELETE or TRUNCATE it. Old events are removed only through this
-- function, which `fsa-jobs purge-security-events` calls as a member of fsa_jobs.

-- Deletes the events more than 1 year old (DPDP Rule 6) and returns how many.
--
-- SECURITY DEFINER, so it deletes as its owner (postgres, the table owner) while its callers
-- have no DELETE on the table. The empty search_path and fully qualified names keep a caller
-- from shadowing anything it uses.
--
-- The age is fixed here, not passed in. p_now only lets a test freeze the clock: the cutoff is
-- measured from `least(p_now, now())`, so a caller's clock ahead of the database cannot shorten
-- the age, only a clock behind it keeps more. A null p_now means now() (LEAST ignores nulls).
create function public.purge_security_events(p_now timestamptz)
returns integer
language sql
volatile
security definer
set search_path = ''
as $$
  with purged as (
    delete from public.security_events
    where at < least(p_now, pg_catalog.now()) - interval '1 year'
    returning 1
  )
  select count(*)::integer from purged
$$;

alter function public.purge_security_events(timestamptz) owner to postgres;

-- The default privileges already leave a new function executable by its owner only; the
-- revoke restates it next to the one grant. Only the jobs' role may run it, never fsa_api, so
-- a compromised API host cannot purge audit evidence.
revoke all on function public.purge_security_events(timestamptz)
from public, anon, authenticated, service_role, fsa_api;

grant execute on function public.purge_security_events(timestamptz) to fsa_jobs;
