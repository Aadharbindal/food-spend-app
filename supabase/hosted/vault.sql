-- The vault: a second Supabase project, which holds what a restore of the main one must not rewind
-- (the deletion ledger) or lose (the encrypted backups). M4 design 5.3.
--
-- Not a migration, and never run on the main project. Run it as a whole in the vault project's SQL
-- editor; running it again is safe. api/tests/db/test_vault_rules.py tests it.
--
-- Three users sign in here, and each may do only what is below. After adding a user in the
-- dashboard (Authentication, "Add user", confirmed), give it its role. Users cannot change their
-- own app_metadata:
--
--   update auth.users
--   set raw_app_meta_data = raw_app_meta_data || '{"vault_role": "api"}'   -- or jobs, or backup
--   where email = '...';
--
-- Sign-ups must be off in this project.

begin;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values
  ('deletion-ledger', 'deletion-ledger', false, 256, array['application/json']),
  ('backups', 'backups', false, 50000000, array['application/octet-stream'])
on conflict (id) do update
set public = excluded.public,
    file_size_limit = excluded.file_size_limit,
    allowed_mime_types = excluded.allowed_mime_types;

drop policy if exists "vault: add a ledger entry" on storage.objects;
create policy "vault: add a ledger entry" on storage.objects
for insert to authenticated
with check (
  bucket_id = 'deletion-ledger'
  and (select auth.jwt() -> 'app_metadata' ->> 'vault_role') in ('api', 'jobs')
);

drop policy if exists "vault: read the ledger" on storage.objects;
create policy "vault: read the ledger" on storage.objects
for select to authenticated
using (
  bucket_id = 'deletion-ledger'
  and (select auth.jwt() -> 'app_metadata' ->> 'vault_role') = 'jobs'
);

drop policy if exists "vault: remove a ledger entry" on storage.objects;
create policy "vault: remove a ledger entry" on storage.objects
for delete to authenticated
using (
  bucket_id = 'deletion-ledger'
  and (select auth.jwt() -> 'app_metadata' ->> 'vault_role') = 'jobs'
);

drop policy if exists "vault: add a backup" on storage.objects;
create policy "vault: add a backup" on storage.objects
for insert to authenticated
with check (
  bucket_id = 'backups'
  and (select auth.jwt() -> 'app_metadata' ->> 'vault_role') = 'backup'
);

-- The age is decided here and not by the job, so that neither a wrong clock nor a stolen login can
-- remove a backup that is still needed.
drop policy if exists "vault: see an expired backup" on storage.objects;
create policy "vault: see an expired backup" on storage.objects
for select to authenticated
using (
  bucket_id = 'backups'
  and created_at < now() - interval '7 days'
  and (select auth.jwt() -> 'app_metadata' ->> 'vault_role') = 'jobs'
);

drop policy if exists "vault: remove an expired backup" on storage.objects;
create policy "vault: remove an expired backup" on storage.objects
for delete to authenticated
using (
  bucket_id = 'backups'
  and created_at < now() - interval '7 days'
  and (select auth.jwt() -> 'app_metadata' ->> 'vault_role') = 'jobs'
);

commit;
