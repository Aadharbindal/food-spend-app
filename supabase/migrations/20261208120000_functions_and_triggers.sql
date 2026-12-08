-- Functions and triggers (foundation spec 7.4, M2 design 7.1 M2a). Pinned by
-- supabase/tests/003_functions_test.sql.
--
-- Every function here is SECURITY INVOKER: it runs with the caller's privileges and RLS, so it
-- can never do more than its caller already may. `set search_path = ''` plus fully qualified
-- names means no caller-controlled schema can shadow a table, type or operator they use.
--
-- The default privileges (roles migration) leave a new function executable by its owner only.
-- take_rate_limit is granted to fsa_api below. Trigger functions get no grant: Postgres does
-- not check EXECUTE when a trigger fires, only when the trigger is created (by the owner).

-- ---------------------------------------------------------------------------------------
-- Rate limiting

-- Counts one call for (p_user, p_bucket) and says whether it is within p_limit calls per
-- p_window. A fixed window: it opens at the first call and is replaced by a new one at the
-- first call after it ends. Atomic under concurrency: the upsert on the primary key takes the
-- row lock, so concurrent calls for the same user and bucket are counted one after another.
-- The count stops at p_limit + 1, so a client hammering a closed window cannot overflow it;
-- p_limit is capped at 1,000,000 (far above any real limit) so p_limit + 1 cannot overflow.
-- Call it in its own short READ COMMITTED transaction (the default), as the API does:
-- * `now()` is the transaction start, so a long transaction would see a stale clock;
-- * under REPEATABLE READ or SERIALIZABLE, concurrent calls for the same user and bucket fail
--   with 40001 (serialization failure) instead of waiting for the row lock.
create function public.take_rate_limit(
  p_user uuid,
  p_bucket text,
  p_limit integer,
  p_window interval
)
returns boolean
language plpgsql
security invoker
set search_path = ''
as $$
declare
  call_count integer;
begin
  if p_user is null or p_bucket is null or p_limit is null or p_window is null then
    raise exception 'take_rate_limit: every argument is required' using errcode = '22023';
  end if;
  if p_bucket = '' or p_limit < 1 or p_limit > 1000000 or p_window <= interval '0' then
    raise exception
      'take_rate_limit: p_bucket must be non-empty, p_limit 1..1000000, p_window positive'
      using errcode = '22023';
  end if;

  insert into public.rate_limits as r (user_id, bucket, window_start, count)
  values (p_user, p_bucket, pg_catalog.now(), 1)
  on conflict (user_id, bucket) do update
    set
      window_start = case
        when r.window_start <= pg_catalog.now() - p_window then pg_catalog.now()
        else r.window_start
      end,
      count = case
        when r.window_start <= pg_catalog.now() - p_window then 1
        else least(r.count + 1, p_limit + 1)
      end
  returning r.count into call_count;

  return call_count <= p_limit;
end
$$;

grant execute on function public.take_rate_limit(uuid, text, integer, interval) to fsa_api;

-- ---------------------------------------------------------------------------------------
-- consent_audit is append-only

-- The proof of consent and deletion must not be rewritten. A row can only gain its
-- withdrawal time and its account-deletion time, each once (NULL -> a value); every other
-- column stays as inserted, and rows are never deleted or truncated. The other columns are
-- compared as one JSON object, so a column added later is protected without editing this.
-- Writers must therefore filter on the NULL they fill (`... where subject_hash = $1 and
-- account_deleted_at is null`, likewise `withdrawn_at is null`): a retried write then updates
-- 0 rows instead of raising, which keeps DELETE /v1/me retry-safe (foundation 7.7).
create function public.consent_audit_append_only()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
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

create trigger consent_audit_append_only
  before update or delete on public.consent_audit
  for each row execute function public.consent_audit_append_only();

create trigger consent_audit_no_truncate
  before truncate on public.consent_audit
  for each statement execute function public.consent_audit_append_only();

-- ---------------------------------------------------------------------------------------
-- Snapshots only for stored invoices

-- A redacted snapshot may exist only for an invoice whose snapshot_status is `stored` (M2
-- design 7.2 and 7.5), owned by the same user. The (invoice_id, user_id) foreign key already
-- enforces the owner; checking it here too gives one clear error before the foreign key runs.
-- FOR SHARE locks the invoice row until commit, so its snapshot_status cannot change between
-- this check and the snapshot being committed.
create function public.snapshot_requires_stored_status()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
declare
  invoice_user uuid;
  invoice_snapshot_status public.snapshot_status;
begin
  select i.user_id, i.snapshot_status
  into invoice_user, invoice_snapshot_status
  from public.invoices i
  where i.id = new.invoice_id
  for share;

  if invoice_user is distinct from new.user_id then
    raise exception 'invoice_snapshots: invoice % does not belong to the snapshot''s user',
      new.invoice_id
      using errcode = '23503';
  end if;
  if invoice_snapshot_status is distinct from 'stored'::public.snapshot_status then
    raise exception 'invoice_snapshots: invoice % has snapshot_status %, not stored',
      new.invoice_id, coalesce(invoice_snapshot_status::text, 'null')
      using errcode = '23514';
  end if;

  return new;
end
$$;

create trigger snapshot_requires_stored_status
  before insert or update on public.invoice_snapshots
  for each row execute function public.snapshot_requires_stored_status();

-- The same invariant from the invoice's side: while a snapshot exists, its invoice cannot leave
-- snapshot_status `stored` (a status change that clears or replaces it, e.g. to `failed`, is
-- caught the same way). Re-parse and similar flows delete the snapshot first. The UPDATE's row
-- lock serialises with the snapshot trigger's FOR SHARE, so neither side can slip past the
-- other.
create function public.invoice_keeps_stored_while_snapshot_exists()
returns trigger
language plpgsql
security invoker
set search_path = ''
as $$
begin
  if old.snapshot_status = 'stored'::public.snapshot_status
    and new.snapshot_status is distinct from old.snapshot_status
    and exists (select 1 from public.invoice_snapshots s where s.invoice_id = old.id)
  then
    raise exception
      'invoices: invoice % has a snapshot, so snapshot_status must stay stored (delete the '
      'snapshot first)', old.id
      using errcode = '23514';
  end if;

  return new;
end
$$;

create trigger invoice_keeps_stored_while_snapshot_exists
  before update of snapshot_status, status on public.invoices
  for each row execute function public.invoice_keeps_stored_while_snapshot_exists();
