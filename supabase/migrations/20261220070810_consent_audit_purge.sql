-- The consent-audit retention purge (M2c-2 spec 6.4, preflight F1; backlog T9R). Pinned by
-- supabase/tests/011_consent_audit_purge_test.sql and 003_functions_test.sql.
--
-- consent_audit is append-only (20261208120000_functions_and_triggers.sql): a row may only gain
-- its withdrawal and account-deletion times, and was never deleted. It is now kept 3 years
-- after its last event (foundation 7.7). Old rows are removed only through
-- public.purge_consent_audit, which `fsa-jobs purge-consent-audit` calls as a member of
-- fsa_jobs, and the trigger lets that function's DELETE through and nothing else.

-- The trigger, replaced. A DELETE is allowed only when both hold:
-- * current_user is postgres, the owner of the SECURITY DEFINER purge function below. Inside
--   that function current_user is its owner; fsa_api and fsa_jobs cannot become postgres. The
--   gate is never a setting (a GUC) that a caller could set for itself;
-- * the row's last event is more than 3 years before now(). The function checks the same age;
--   checking it here too means not even a superuser session deletes a young row by mistake.
-- TRUNCATE is refused outright (it has no rows to check), and UPDATE is unchanged: only
-- withdrawn_at and account_deleted_at may be set, each once.
create or replace function public.consent_audit_append_only()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
  if tg_op = 'DELETE'
    and current_user = 'postgres'
    and greatest(old.granted_at, old.withdrawn_at, old.account_deleted_at)
      < pg_catalog.now() - interval '3 years'
  then
    return old;
  end if;

  if tg_op in ('DELETE', 'TRUNCATE') then
    raise exception 'consent_audit is append-only: rows cannot be deleted'
      using errcode = '23001';
  end if;

  if (pg_catalog.to_jsonb(new) - 'withdrawn_at' - 'account_deleted_at')
      is distinct from (pg_catalog.to_jsonb(old) - 'withdrawn_at' - 'account_deleted_at')
    or (old.withdrawn_at is not null and new.withdrawn_at is distinct from old.withdrawn_at)
    or (old.account_deleted_at is not null
      and new.account_deleted_at is distinct from old.account_deleted_at)
  then
    raise exception
      'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once'
      using errcode = '23001';
  end if;

  return new;
end
$$;

-- Deletes the rows whose last event (granted, withdrawn or account deleted, whichever is
-- latest) is more than 3 years old, and returns how many.
--
-- SECURITY DEFINER, so it deletes as its owner (postgres), which the trigger above lets
-- through. The empty search_path and fully qualified names keep a caller from shadowing
-- anything it uses.
--
-- The age is fixed here, not passed in. p_now only lets a test freeze the clock: the cutoff is
-- measured from `least(p_now, now())`, so a caller's clock ahead of the database cannot shorten
-- the age, only a clock behind it keeps more. Every row it selects is therefore also older than
-- the trigger's `now() - 3 years`. A null p_now means now() (LEAST ignores nulls), and GREATEST
-- ignores the null event times of a row never withdrawn or deleted.
create function public.purge_consent_audit(p_now timestamptz)
returns integer
language sql
volatile
security definer
set search_path = ''
as $$
  with purged as (
    delete from public.consent_audit
    where greatest(granted_at, withdrawn_at, account_deleted_at)
      < least(p_now, pg_catalog.now()) - interval '3 years'
    returning 1
  )
  select count(*)::integer from purged
$$;

alter function public.purge_consent_audit(timestamptz) owner to postgres;

-- The default privileges already leave a new function executable by its owner only; the
-- revoke restates it next to the one grant. Only the jobs' role may run it, never fsa_api, so
-- a compromised API host cannot purge the proof of consent.
revoke all on function public.purge_consent_audit(timestamptz)
from public, anon, authenticated, service_role, fsa_api;

grant execute on function public.purge_consent_audit(timestamptz) to fsa_jobs;
