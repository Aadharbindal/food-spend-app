-- The private `deletion-ledger` Storage bucket (M2c-2 spec 6.13). Pinned by
-- supabase/tests/012_deletion_ledger_test.sql.
--
-- A database restore rewinds every table, so the record that an account was deleted must live
-- where a restore cannot reach it. Storage keeps its object metadata in this same database
-- (storage.objects), so a restore most likely rewinds this bucket too: M4 moves the ledger out
-- of the Supabase project (app.storage.ledger is the seam). One object per deleted account, named `{user_id}`, whose JSON body holds
-- the deletion time only (`{"deleted_at": "<ISO 8601>"}`, far under 256 bytes). No email, no
-- hash. `DELETE /v1/me` and `fsa-jobs finish-deletions` write it (app.storage.ledger);
-- `replay-deletions` reads it after a restore and `purge-deletion-ledger` removes old entries.
--
-- Declared in a migration for the reason 20261208120005_storage.sql gives. Only the API and the
-- jobs touch it, through the Storage HTTP API with the service-role key. No policy is created on
-- storage.objects for anon or authenticated: RLS is on there, so no client can list, read or
-- write anything in this bucket. Never add one.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('deletion-ledger', 'deletion-ledger', false, 256, array['application/json']);
