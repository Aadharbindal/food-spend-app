-- parse_feedback.resolved_at (*_feedback_resolved_at.sql, M2c-2 spec 6.10): set by the owner's
-- `fsa-jobs resolve-feedback`, together with status = 'resolved'. The check keeps the two in
-- step: a resolved row has a resolution time, an open row has none.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(9);

-- ---------------------------------------------------------------------------------------
-- Shape (4 tests).
select has_column('public', 'parse_feedback', 'resolved_at', 'parse_feedback.resolved_at exists');
select col_type_is(
  'public', 'parse_feedback', 'resolved_at', 'timestamp with time zone',
  'parse_feedback.resolved_at is a timestamptz'
);
select col_is_null(
  'public', 'parse_feedback', 'resolved_at', 'parse_feedback.resolved_at is nullable (open rows)'
);
select col_hasnt_default(
  'public', 'parse_feedback', 'resolved_at',
  'parse_feedback.resolved_at has no default (no report starts resolved)'
);

-- ---------------------------------------------------------------------------------------
-- The check (5 tests).
insert into auth.users (id, email)
values ('14141414-1414-4141-8141-141414141414', 'resolved-at@example.test');
insert into public.invoices (id, user_id, sha256)
values (
  '14141414-0000-4000-8000-000000000001', '14141414-1414-4141-8141-141414141414',
  repeat('a', 64)
);

prepare insert_feedback(public.feedback_status, timestamptz) as
  insert into public.parse_feedback (user_id, invoice_id, status, resolved_at)
  values (
    '14141414-1414-4141-8141-141414141414', '14141414-0000-4000-8000-000000000001', $1, $2
  );

select lives_ok(
  $$ execute insert_feedback('open', null) $$, 'an open report has no resolution time'
);
select lives_ok(
  $$ execute insert_feedback('resolved', now()) $$, 'a resolved report has a resolution time'
);
select throws_ok(
  $$ execute insert_feedback('resolved', null) $$, '23514', null,
  'a resolved report without a resolution time is refused'
);
select throws_ok(
  $$ execute insert_feedback('open', now()) $$, '23514', null,
  'an open report with a resolution time is refused'
);
select throws_ok(
  $$ update public.parse_feedback set status = 'resolved'
     where invoice_id = '14141414-0000-4000-8000-000000000001' and status = 'open' $$,
  '23514', null, 'resolving a report without setting its resolution time is refused'
);

select * from finish();
rollback;
