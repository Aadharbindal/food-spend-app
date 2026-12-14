-- A stable id for each per-user data key (M2b, backlog T8R key id).
-- Invoice PDFs and snapshots are sealed with AAD `invoice_id|user_id|dek_id`. Naming the DEK's
-- own id rather than `master_key_id` means re-wrapping a DEK under a new master key changes no
-- AAD. Pinned by supabase/tests/005_user_keys_test.sql.
--
-- Grants are unchanged: fsa_api already holds SELECT, INSERT, UPDATE, DELETE on every public
-- table (20261208063248_rls_policies.sql) and no client role has any access to user_keys.
-- The volatile default is evaluated per existing row, so each gets its own id.
alter table public.user_keys
  add column dek_id uuid not null default gen_random_uuid();

alter table public.user_keys
  add constraint user_keys_dek_id_key unique (dek_id);

comment on column public.user_keys.dek_id is
  'Id of this data key; named in the AAD of every blob it seals (never the master key id).';
