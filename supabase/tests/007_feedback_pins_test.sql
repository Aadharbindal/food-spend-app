-- Feedback pins and the held-PDF predicate (20261214130000_feedback_pin_time.sql, M2c-1 spec
-- 7.5 and 7.11 "When a PDF counts as held"):
-- * parse_feedback.pinned_at replaces the unused invoices.pinned_for_feedback;
-- * feedback_pin_cap, active_pin_started_at and pdf_held_until are the one definition of the
--   60-day pin cap and of "held", executable by fsa_api only (pre-flight F2).
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(34);

-- Allows this (rolled-back) transaction to act as fsa_api, as in 003_functions_test.sql.
grant fsa_api to postgres with set true, inherit false;
-- pgTAP lives in the extensions schema, which fsa_api (unlike the client roles) cannot use.
grant usage on schema extensions to fsa_api;

-- ---------------------------------------------------------------------------------------
-- Columns (4 tests).
select hasnt_column(
  'public', 'invoices', 'pinned_for_feedback', 'invoices.pinned_for_feedback is gone'
);
select has_column('public', 'parse_feedback', 'pinned_at', 'parse_feedback.pinned_at exists');
select col_type_is(
  'public', 'parse_feedback', 'pinned_at', 'timestamp with time zone',
  'parse_feedback.pinned_at is a timestamptz'
);
select col_is_null('public', 'parse_feedback', 'pinned_at', 'parse_feedback.pinned_at is nullable');

-- ---------------------------------------------------------------------------------------
-- Shape of the three functions (6 tests). 003_functions_test.sql checks that every public
-- function is SECURITY INVOKER with an empty search_path.
select function_returns(
  'public', 'feedback_pin_cap', array[]::text[], 'interval', 'feedback_pin_cap returns interval'
);
select function_returns(
  'public', 'active_pin_started_at', array['uuid', 'uuid', 'timestamp with time zone'],
  'timestamp with time zone', 'active_pin_started_at returns timestamptz'
);
select function_returns(
  'public', 'pdf_held_until', array['uuid', 'uuid', 'timestamp with time zone'],
  'timestamp with time zone', 'pdf_held_until returns timestamptz'
);
select volatility_is(
  'public', 'feedback_pin_cap', array[]::text[], 'immutable', 'feedback_pin_cap is immutable'
);
select volatility_is(
  'public', 'active_pin_started_at', array['uuid', 'uuid', 'timestamp with time zone'], 'stable',
  'active_pin_started_at is stable'
);
select volatility_is(
  'public', 'pdf_held_until', array['uuid', 'uuid', 'timestamp with time zone'], 'stable',
  'pdf_held_until is stable'
);

-- ---------------------------------------------------------------------------------------
-- Privileges (12 tests): fsa_api only; never a client role, never PUBLIC.
select function_privs_are(
  'public', f.name, f.args, r.role_name, r.privs,
  format('privileges of %s on %s', r.role_name, f.name)
)
from (values
  ('feedback_pin_cap', array[]::text[]),
  ('active_pin_started_at', array['uuid', 'uuid', 'timestamp with time zone']),
  ('pdf_held_until', array['uuid', 'uuid', 'timestamp with time zone'])
) as f(name, args)
cross join (values
  ('fsa_api', array['EXECUTE']),
  ('authenticated', array[]::text[]),
  ('anon', array[]::text[])
) as r(role_name, privs);

select ok(
  not has_function_privilege('public', p.oid, 'EXECUTE'),
  format('PUBLIC may not execute %s', p.proname)
)
from pg_proc p
where p.pronamespace = 'public'::regnamespace
  and p.proname in ('feedback_pin_cap', 'active_pin_started_at', 'pdf_held_until');

-- ---------------------------------------------------------------------------------------
-- Fixture, written as postgres (the owner). "Now" is 2026-12-14 12:00 UTC throughout.
-- User A's invoices, each parsed with a PDF path unless noted:
--   a..01 held: expires in 10 days
--   a..02 expired a day ago; open pins 10 and 5 days old
--   a..03 expired; its only pin (10 days old) is resolved
--   a..04 expired; its only open pin is 61 days old
--   a..05 expires in 10 days, but the PDF was deleted an hour ago
--   a..06 expires in 10 days, but no PDF path
--   a..07 expires in 10 days; an open pin 1 day old holds it longer (59 days)
insert into auth.users (id, email)
values
  ('11111111-1111-4111-8111-111111111111', 'pins-a@example.test'),
  ('22222222-2222-4222-8222-222222222222', 'pins-b@example.test');

insert into public.invoices
  (id, user_id, sha256, status, snapshot_status, storage_path, pdf_expires_at, pdf_deleted_at)
select
  v.id,
  '11111111-1111-4111-8111-111111111111',
  encode(sha256(v.id::text::bytea), 'hex'),
  'parsed',
  'stored',
  case when v.has_pdf
    then '11111111-1111-4111-8111-111111111111/' || v.id::text || '/20261201T000000000000Z'
  end,
  timestamptz '2026-12-14 12:00+00' + v.expires_in,
  timestamptz '2026-12-14 12:00+00' + v.deleted_in
from (values
  ('a0000000-0000-4000-8000-000000000001'::uuid, true, interval '10 days', null::interval),
  ('a0000000-0000-4000-8000-000000000002', true, interval '-1 day', null),
  ('a0000000-0000-4000-8000-000000000003', true, interval '-1 day', null),
  ('a0000000-0000-4000-8000-000000000004', true, interval '-1 day', null),
  ('a0000000-0000-4000-8000-000000000005', true, interval '10 days', interval '-1 hour'),
  ('a0000000-0000-4000-8000-000000000006', false, interval '10 days', null),
  ('a0000000-0000-4000-8000-000000000007', true, interval '10 days', null)
) as v(id, has_pdf, expires_in, deleted_in);

-- A resolved report has its resolution time (014_feedback_resolved_at_test.sql).
insert into public.parse_feedback (user_id, invoice_id, status, pinned_at, resolved_at)
select
  '11111111-1111-4111-8111-111111111111',
  v.invoice_id,
  v.status::public.feedback_status,
  timestamptz '2026-12-14 12:00+00' - v.age,
  case when v.status = 'resolved' then timestamptz '2026-12-14 12:00+00' end
from (values
  ('a0000000-0000-4000-8000-000000000002'::uuid, 'open', interval '10 days'),
  ('a0000000-0000-4000-8000-000000000002', 'open', interval '5 days'),
  ('a0000000-0000-4000-8000-000000000003', 'resolved', interval '10 days'),
  ('a0000000-0000-4000-8000-000000000004', 'open', interval '61 days'),
  ('a0000000-0000-4000-8000-000000000007', 'open', interval '1 day')
) as v(invoice_id, status, age);

-- ---------------------------------------------------------------------------------------
-- The predicate as the API calls it (12 tests).
set local role fsa_api;

select is(public.feedback_pin_cap(), interval '60 days', 'a pin lasts at most 60 days');

select is(
  public.active_pin_started_at(
    'a0000000-0000-4000-8000-000000000002', '11111111-1111-4111-8111-111111111111',
    '2026-12-14 12:00+00'
  ),
  timestamptz '2026-12-04 12:00+00',
  'the active pin starts at the earliest open pin'
);
select is(
  public.active_pin_started_at(
    'a0000000-0000-4000-8000-000000000004', '11111111-1111-4111-8111-111111111111',
    '2026-12-14 12:00+00'
  ),
  null,
  'a pin past the cap is not active'
);

select is(
  public.pdf_held_until(v.invoice_id, v.user_id, '2026-12-14 12:00+00'),
  v.expected,
  v.description
)
from (values
  (
    'a0000000-0000-4000-8000-000000000001'::uuid, '11111111-1111-4111-8111-111111111111'::uuid,
    timestamptz '2026-12-24 12:00+00', 'a PDF before its expiry is held until it'
  ),
  (
    'a0000000-0000-4000-8000-000000000002', '11111111-1111-4111-8111-111111111111',
    '2027-02-02 12:00+00', 'an expired PDF with an open pin 10 days old is held 50 more days'
  ),
  (
    'a0000000-0000-4000-8000-000000000003', '11111111-1111-4111-8111-111111111111',
    null, 'an expired PDF whose pin is resolved is not held'
  ),
  (
    'a0000000-0000-4000-8000-000000000004', '11111111-1111-4111-8111-111111111111',
    null, 'an expired PDF whose open pin is 61 days old is not held'
  ),
  (
    'a0000000-0000-4000-8000-000000000005', '11111111-1111-4111-8111-111111111111',
    null, 'a deleted PDF is not held'
  ),
  (
    'a0000000-0000-4000-8000-000000000006', '11111111-1111-4111-8111-111111111111',
    null, 'an invoice without a PDF path holds nothing'
  ),
  (
    'a0000000-0000-4000-8000-000000000007', '11111111-1111-4111-8111-111111111111',
    '2027-02-11 12:00+00', 'a pin that ends after the expiry holds the PDF until the pin ends'
  ),
  (
    'a0000000-0000-4000-8000-000000000001', '22222222-2222-4222-8222-222222222222',
    null, 'another user''s id finds nothing'
  )
) as v(invoice_id, user_id, expected, description);

select is(
  public.pdf_held_until(
    'a0000000-0000-4000-8000-000000000001', '11111111-1111-4111-8111-111111111111',
    '2026-12-24 12:00+00'
  ),
  null,
  'nothing is held from the instant it expires'
);

reset role;

select * from finish();
rollback;
