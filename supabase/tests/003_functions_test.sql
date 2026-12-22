-- Functions and triggers in `public` (M2 design 7.1 M2a, foundation spec 7.4):
-- * every function has an empty search_path and is SECURITY INVOKER, except the audit purge
--   functions, which are SECURITY DEFINER and executable by fsa_jobs only (010, 011); no client
--   role (nor PUBLIC) may execute any of them; fsa_api may execute take_rate_limit and the
--   feedback-pin functions (feedback_pin_cap, active_pin_started_at, pdf_held_until; 007) only;
-- * take_rate_limit counts calls per (user, bucket) window atomically;
-- * consent_audit is append-only, except for setting withdrawn_at / account_deleted_at once;
-- * a snapshot is only stored for an invoice of the same user whose snapshot_status is
--   `stored` (backlog I2), and such an invoice cannot leave `stored` while the snapshot exists.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(39);

-- Allows this (rolled-back) transaction to act as fsa_api, as in 002_rls_test.sql.
grant fsa_api to postgres with set true, inherit false;
-- pgTAP lives in the extensions schema, which fsa_api (unlike the client roles) cannot use.
grant usage on schema extensions to fsa_api;

-- ---------------------------------------------------------------------------------------
-- Shape and privileges of every function in public (6 tests).
select has_function(
  'public',
  'take_rate_limit',
  array['uuid', 'text', 'integer', 'interval'],
  'take_rate_limit(uuid, text, integer, interval) exists'
);
select function_returns(
  'public',
  'take_rate_limit',
  array['uuid', 'text', 'integer', 'interval'],
  'boolean',
  'take_rate_limit returns boolean'
);

select is(
  (
    select array_agg(p.proname::text order by p.proname)
    from pg_proc p
    where p.pronamespace = 'public'::regnamespace
      and (
        p.proconfig is distinct from array['search_path=""']
        -- The audit purge functions must delete what their callers may not (010, 011).
        or (
          p.prosecdef
          and p.oid not in (
            'public.purge_security_events(timestamptz)'::regprocedure,
            'public.purge_consent_audit(timestamptz)'::regprocedure
          )
        )
      )
  ),
  null::text[],
  'every public function has an empty search_path and, but for the audit purges, is INVOKER'
);

select is(
  (
    select array_agg(format('%s: %s', r.role_name, p.oid::regprocedure)::text)
    from pg_proc p
    cross join (values ('public'), ('anon'), ('authenticated'), ('service_role')) r(role_name)
    where p.pronamespace = 'public'::regnamespace
      and has_function_privilege(r.role_name, p.oid, 'EXECUTE')
  ),
  null::text[],
  'no public function is executable by PUBLIC, anon, authenticated or service_role'
);

-- Trigger functions run with the trigger, whoever fires it; nobody needs EXECUTE on them.
select is(
  (
    select array_agg(p.oid::regprocedure::text order by p.proname)
    from pg_proc p
    where p.pronamespace = 'public'::regnamespace
      and has_function_privilege('fsa_api', p.oid, 'EXECUTE')
  ),
  array[
    'active_pin_started_at(uuid,uuid,timestamp with time zone)',
    'feedback_pin_cap()',
    'pdf_held_until(uuid,uuid,timestamp with time zone)',
    'take_rate_limit(uuid,text,integer,interval)'
  ],
  'fsa_api may execute take_rate_limit and the feedback-pin functions, and no other'
);

select is(
  (
    select array_agg(t.tgname::text order by t.tgname)
    from pg_trigger t
    where t.tgrelid in (
        'public.consent_audit'::regclass,
        'public.invoice_snapshots'::regclass,
        'public.invoices'::regclass
      )
      and not t.tgisinternal
  ),
  array[
    'consent_audit_append_only',
    'consent_audit_no_truncate',
    'invoice_keeps_stored_while_snapshot_exists',
    'snapshot_requires_stored_status'
  ],
  'the guard triggers are installed'
);

-- Fixture: two users, written as postgres (the owner) before switching to fsa_api.
insert into auth.users (id, email)
values
  ('11111111-1111-4111-8111-111111111111', 'fn-a@example.test'),
  ('22222222-2222-4222-8222-222222222222', 'fn-b@example.test');

-- ---------------------------------------------------------------------------------------
-- Client roles cannot call take_rate_limit (2 tests).
set local role anon;
select throws_ok(
  $$select public.take_rate_limit(
    '11111111-1111-4111-8111-111111111111', 'upload', 10, interval '1 minute')$$,
  '42501',
  null,
  'anon cannot call take_rate_limit'
);
reset role;

set local role authenticated;
set local request.jwt.claims = '{"sub": "11111111-1111-4111-8111-111111111111", "role": "authenticated"}';
select throws_ok(
  $$select public.take_rate_limit(
    '11111111-1111-4111-8111-111111111111', 'upload', 10, interval '1 minute')$$,
  '42501',
  null,
  'authenticated cannot call take_rate_limit'
);
reset role;

-- ---------------------------------------------------------------------------------------
-- take_rate_limit as the API calls it (14 tests): limit 3 per minute for user A's uploads.
set local role fsa_api;

select ok(
  public.take_rate_limit('11111111-1111-4111-8111-111111111111', 'upload', 3, interval '1 minute'),
  format('call %s of 3 is within the limit', n)
)
from generate_series(1, 3) n;

select ok(
  not public.take_rate_limit(
    '11111111-1111-4111-8111-111111111111', 'upload', 3, interval '1 minute'
  ),
  format('call %s of 3 is over the limit', n)
)
from generate_series(4, 5) n;

select ok(
  public.take_rate_limit('11111111-1111-4111-8111-111111111111', 'export', 3, interval '1 minute')
  and public.take_rate_limit(
    '22222222-2222-4222-8222-222222222222', 'upload', 3, interval '1 minute'
  ),
  'another bucket and another user have their own windows'
);

select is(
  (
    select count
    from public.rate_limits
    where user_id = '11111111-1111-4111-8111-111111111111' and bucket = 'upload'
  ),
  4,
  'the count stops one past the limit, so refused calls cannot overflow it'
);

-- The window started more than a minute ago: the next call opens a new one.
update public.rate_limits
set window_start = now() - interval '61 seconds'
where user_id = '11111111-1111-4111-8111-111111111111' and bucket = 'upload';
select ok(
  public.take_rate_limit('11111111-1111-4111-8111-111111111111', 'upload', 3, interval '1 minute'),
  'the first call after the window is within the limit again'
);
select results_eq(
  $$
    select count, window_start = now()
    from public.rate_limits
    where user_id = '11111111-1111-4111-8111-111111111111' and bucket = 'upload'
  $$,
  $$values (1, true)$$,
  'the new window starts now with a count of 1'
);

select throws_ok(sql, '22023', null, description)
from (values
  (
    $$select public.take_rate_limit(
      '11111111-1111-4111-8111-111111111111', 'upload', 0, interval '1 minute')$$,
    'a limit below 1 is refused'
  ),
  (
    $$select public.take_rate_limit(
      '11111111-1111-4111-8111-111111111111', 'upload', 3, interval '0 seconds')$$,
    'a window that is not positive is refused'
  ),
  (
    $$select public.take_rate_limit(null, 'upload', 3, interval '1 minute')$$,
    'a null argument is refused'
  ),
  (
    $$select public.take_rate_limit(
      '11111111-1111-4111-8111-111111111111', '', 3, interval '1 minute')$$,
    'an empty bucket name is refused'
  ),
  (
    $$select public.take_rate_limit(
      '11111111-1111-4111-8111-111111111111', 'upload', 1000001, interval '1 minute')$$,
    'a limit above 1,000,000 is refused (so p_limit + 1 cannot overflow)'
  )
) as c(sql, description);

-- ---------------------------------------------------------------------------------------
-- consent_audit is append-only (9 tests).
insert into public.consent_audit
  (id, subject_hash, hmac_key_id, notice_version, age_confirmed, granted_at)
values
  ('c0000000-0000-4000-8000-000000000001', repeat('a', 64), 'test-hmac-kid', 'v1', true, now());

select throws_ok(
  $$delete from public.consent_audit where id = 'c0000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: rows cannot be deleted',
  'a consent_audit row cannot be deleted'
);
select throws_ok(
  $$update public.consent_audit set subject_hash = repeat('b', 64)
    where id = 'c0000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'subject_hash cannot be changed'
);
select throws_ok(
  $$update public.consent_audit set withdrawn_at = now(), notice_version = 'v2'
    where id = 'c0000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'setting withdrawn_at together with another column is refused'
);
select lives_ok(
  $$update public.consent_audit set withdrawn_at = now() - interval '1 hour'
    where id = 'c0000000-0000-4000-8000-000000000001'$$,
  'withdrawn_at can be set once'
);
select throws_ok(
  $$update public.consent_audit set withdrawn_at = now()
    where id = 'c0000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'a set withdrawn_at cannot be changed'
);
select throws_ok(
  $$update public.consent_audit set withdrawn_at = null
    where id = 'c0000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'a set withdrawn_at cannot be cleared'
);
select lives_ok(
  $$update public.consent_audit set account_deleted_at = now()
    where id = 'c0000000-0000-4000-8000-000000000001'$$,
  'account_deleted_at can be set once'
);
select throws_ok(
  $$update public.consent_audit set account_deleted_at = now() + interval '1 day'
    where id = 'c0000000-0000-4000-8000-000000000001'$$,
  '23001',
  'consent_audit is append-only: only withdrawn_at and account_deleted_at may be set, once',
  'a set account_deleted_at cannot be changed'
);

reset role;
-- Even the owner cannot empty the table without first dropping the trigger in a migration.
select throws_ok(
  'truncate public.consent_audit',
  '23001',
  'consent_audit is append-only: rows cannot be deleted',
  'consent_audit cannot be truncated, even by its owner'
);

-- ---------------------------------------------------------------------------------------
-- Snapshots only for a `stored` invoice of the same user (5 tests), and that invoice stays
-- `stored` while its snapshot exists (3 tests).
set local role fsa_api;

insert into public.invoices (id, user_id, sha256, status, snapshot_status)
values
  (
    'a0000000-0000-4000-8000-000000000001', '11111111-1111-4111-8111-111111111111',
    repeat('1', 64), 'parsed', 'stored'
  ),
  (
    'a0000000-0000-4000-8000-000000000002', '11111111-1111-4111-8111-111111111111',
    repeat('2', 64), 'parsed', 'skipped_unplaced_line'
  ),
  (
    'b0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222',
    repeat('3', 64), 'parsed', 'stored'
  );

select throws_ok(
  $$insert into public.invoice_snapshots (invoice_id, user_id, ciphertext, schema_version)
    values ('a0000000-0000-4000-8000-000000000002', '11111111-1111-4111-8111-111111111111',
      '\x00', 1)$$,
  '23514',
  null,
  'no snapshot for an invoice whose snapshot_status is skipped_unplaced_line'
);
select lives_ok(
  $$insert into public.invoice_snapshots (invoice_id, user_id, ciphertext, schema_version)
    values ('a0000000-0000-4000-8000-000000000001', '11111111-1111-4111-8111-111111111111',
      '\x00', 1)$$,
  'a snapshot for a stored invoice of the same user is accepted'
);
select throws_ok(
  $$insert into public.invoice_snapshots (invoice_id, user_id, ciphertext, schema_version)
    values ('b0000000-0000-4000-8000-000000000001', '11111111-1111-4111-8111-111111111111',
      '\x00', 1)$$,
  '23503',
  null,
  'no snapshot under another user''s invoice'
);
select throws_ok(
  $$update public.invoice_snapshots set invoice_id = 'a0000000-0000-4000-8000-000000000002'
    where invoice_id = 'a0000000-0000-4000-8000-000000000001'$$,
  '23514',
  null,
  'a snapshot cannot be moved to an invoice that is not stored'
);
select lives_ok(
  $$update public.invoice_snapshots set ciphertext = '\x01'
    where invoice_id = 'a0000000-0000-4000-8000-000000000001'$$,
  'a stored invoice''s snapshot can be rewritten (e.g. re-encrypted)'
);

select throws_ok(
  $$update public.invoices set snapshot_status = 'skipped_unplaced_line'
    where id = 'a0000000-0000-4000-8000-000000000001'$$,
  '23514',
  null,
  'an invoice with a snapshot cannot leave snapshot_status stored'
);
select throws_ok(
  $$update public.invoices
    set status = 'failed', error_code = 'pdf_unprocessable', snapshot_status = null
    where id = 'a0000000-0000-4000-8000-000000000001'$$,
  '23514',
  null,
  'an invoice with a snapshot cannot become failed'
);
delete from public.invoice_snapshots where invoice_id = 'a0000000-0000-4000-8000-000000000001';
select lives_ok(
  $$update public.invoices set snapshot_status = 'skipped_unplaced_line'
    where id = 'a0000000-0000-4000-8000-000000000001'$$,
  'once its snapshot is deleted, the invoice may leave snapshot_status stored'
);

reset role;

select * from finish();
rollback;
