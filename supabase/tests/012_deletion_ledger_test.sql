-- The private `deletion-ledger` Storage bucket (*_deletion_ledger_bucket.sql, M2c-2 spec 6.13):
-- one JSON object per deleted account, written and read only by the API and the jobs through
-- the Storage HTTP API with the service-role key. No client role can see, list, read or upload
-- anything in it: storage.objects has RLS on, and no policy names the bucket or a client role
-- (004 pins that no Storage policy applies to anon, authenticated or PUBLIC at all).
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(8);

select results_eq(
  $$
    select name, public, file_size_limit, allowed_mime_types
    from storage.buckets
    where id = 'deletion-ledger'
  $$,
  $$values ('deletion-ledger'::text, false, 256::bigint, array['application/json'])$$,
  'the deletion-ledger bucket is private, limited to 256 bytes and to JSON'
);

-- No policy on the Storage tables mentions the bucket, whoever it is for.
select is(
  (
    select array_agg(format('%s.%s', tablename, policyname)::text)
    from pg_policies
    where schemaname = 'storage'
      and (
        coalesce(qual, '') like '%deletion-ledger%'
        or coalesce(with_check, '') like '%deletion-ledger%'
      )
  ),
  null::text[],
  'no Storage policy names the deletion-ledger bucket'
);

-- One ledger entry, written as postgres (the platform's own write path is the Storage API;
-- this only gives the client checks below a row to look for).
insert into storage.objects (bucket_id, name)
values ('deletion-ledger', '22222222-2222-4222-8222-222222222222');

-- anon (3 tests).
set local role anon;
select is_empty(
  $$select 1 from storage.objects where bucket_id = 'deletion-ledger'$$,
  'anon cannot see any entry of the deletion ledger'
);
select is_empty(
  $$select 1 from storage.buckets where id = 'deletion-ledger'$$,
  'anon cannot see the deletion-ledger bucket'
);
select throws_ok(
  $$insert into storage.objects (bucket_id, name)
    values ('deletion-ledger', '33333333-3333-4333-8333-333333333333')$$,
  '42501',
  null,
  'anon cannot write into the deletion ledger'
);
reset role;

-- authenticated (3 tests).
set local role authenticated;
set local request.jwt.claims = '{"sub": "22222222-2222-4222-8222-222222222222", "role": "authenticated"}';
select is_empty(
  $$select 1 from storage.objects where bucket_id = 'deletion-ledger'$$,
  'a signed-in user cannot see any entry of the deletion ledger, not even one named for them'
);
select is_empty(
  $$select 1 from storage.buckets where id = 'deletion-ledger'$$,
  'a signed-in user cannot see the deletion-ledger bucket'
);
select throws_ok(
  $$insert into storage.objects (bucket_id, name)
    values ('deletion-ledger', '22222222-2222-4222-8222-222222222222-again')$$,
  '42501',
  null,
  'a signed-in user cannot write into the deletion ledger'
);
reset role;

select * from finish();
rollback;
