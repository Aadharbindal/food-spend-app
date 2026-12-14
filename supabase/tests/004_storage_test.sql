-- The private `invoices` Storage bucket (M2 design 7.1 M2a, foundation spec 7.4): PDFs are
-- read and written only by the API through the Storage HTTP API with the service-role key.
-- No client role (anon, authenticated) can list, read or upload an object in it, because
-- storage.objects has RLS on and no policy grants them anything.
begin;

-- `supabase test db` installs pgTAP; this line only makes the file runnable on its own.
set local client_min_messages = warning;
create extension if not exists pgtap with schema extensions;

select plan(15);

select results_eq(
  $$
    select name, public, file_size_limit, allowed_mime_types
    from storage.buckets
    where id = 'invoices'
  $$,
  $$values ('invoices'::text, false, (5 * 1024 * 1024 + 32)::bigint, array['application/pdf'])$$,
  'the invoices bucket is private, limited to a sealed 5 MiB PDF (5 MiB + 32 bytes) and to PDFs'
);

select is(
  (
    select array_agg(c.relname::text order by c.relname)
    from pg_class c
    where c.relnamespace = 'storage'::regnamespace
      and c.relkind in ('r', 'p')
      and not c.relrowsecurity
  ),
  null::text[],
  'RLS is on for every Storage table (storage.objects and storage.buckets included)'
);

-- Any policy for a client role on the Storage tables could open the bucket, so none may exist.
select is(
  (
    select array_agg(format('%s.%s', tablename, policyname)::text)
    from pg_policies
    where schemaname = 'storage'
      and (roles && array['anon', 'authenticated', 'public']::name[])
  ),
  null::text[],
  'no Storage policy applies to anon, authenticated or PUBLIC'
);

-- The API reaches Storage over HTTP, never through its database role.
select ok(
  not has_table_privilege('fsa_api', 'storage.objects', 'SELECT, INSERT, UPDATE, DELETE')
  and not has_table_privilege('fsa_api', 'storage.buckets', 'SELECT, INSERT, UPDATE, DELETE'),
  'fsa_api has no privilege on the Storage tables'
);

-- One stored PDF of user A, written as postgres (the platform's own write path is the
-- Storage API; this only gives the client checks below a row to look for).
insert into auth.users (id, email)
values ('11111111-1111-4111-8111-111111111111', 'storage-a@example.test');
insert into storage.objects (bucket_id, name, owner, owner_id)
values (
  'invoices',
  '11111111-1111-4111-8111-111111111111/a0000000-0000-4000-8000-000000000001',
  '11111111-1111-4111-8111-111111111111',
  '11111111-1111-4111-8111-111111111111'
);

-- Storage's own statement trigger refuses every direct DELETE on storage.objects unless this
-- flag is set. It is set here so the DELETE attempts below reach RLS, the real gate.
set local storage.allow_delete_query = 'true';

-- anon (5 tests).
set local role anon;
select is_empty(
  $$select 1 from storage.objects where bucket_id = 'invoices'$$,
  'anon cannot see any object in the invoices bucket'
);
select is_empty(
  $$select 1 from storage.buckets where id = 'invoices'$$,
  'anon cannot see the invoices bucket'
);
select throws_ok(
  $$insert into storage.objects (bucket_id, name)
    values ('invoices', 'anon/a0000000-0000-4000-8000-000000000002')$$,
  '42501',
  null,
  'anon cannot upload into the invoices bucket'
);
select lives_ok(
  $$update storage.objects set name = name || '-moved' where bucket_id = 'invoices'$$,
  'an anon UPDATE in the invoices bucket runs but matches no row'
);
select lives_ok(
  $$delete from storage.objects where bucket_id = 'invoices'$$,
  'an anon DELETE in the invoices bucket runs but matches no row'
);
reset role;

-- authenticated, as the object's own owner (5 tests).
set local role authenticated;
set local request.jwt.claims = '{"sub": "11111111-1111-4111-8111-111111111111", "role": "authenticated"}';
select is_empty(
  $$select 1 from storage.objects where bucket_id = 'invoices'$$,
  'a signed-in user cannot see objects in the invoices bucket, not even their own'
);
select is_empty(
  $$select 1 from storage.buckets where id = 'invoices'$$,
  'a signed-in user cannot see the invoices bucket'
);
select throws_ok(
  $$insert into storage.objects (bucket_id, name, owner_id)
    values ('invoices',
      '11111111-1111-4111-8111-111111111111/a0000000-0000-4000-8000-000000000002',
      '11111111-1111-4111-8111-111111111111')$$,
  '42501',
  null,
  'a signed-in user cannot upload into the invoices bucket, not even into their own prefix'
);
select lives_ok(
  $$update storage.objects set name = name || '-moved' where bucket_id = 'invoices'$$,
  'a signed-in user''s UPDATE in the invoices bucket runs but matches no row'
);
select lives_ok(
  $$delete from storage.objects where bucket_id = 'invoices'$$,
  'a signed-in user''s DELETE in the invoices bucket runs but matches no row'
);
reset role;

-- The UPDATE and DELETE attempts above changed nothing (1 test).
select results_eq(
  $$select name from storage.objects where bucket_id = 'invoices'$$,
  $$values ('11111111-1111-4111-8111-111111111111/a0000000-0000-4000-8000-000000000001'::text)$$,
  'user A''s object survived every client UPDATE and DELETE unchanged'
);

select * from finish();
rollback;
