-- The private Storage bucket for invoice PDFs (foundation spec 7.4, M2 design 7.1 M2a).
-- Pinned by supabase/tests/004_storage_test.sql.
--
-- Declared in a migration rather than in config.jsonc `storage.buckets`: with CLI 3.5.0 the
-- config file only creates buckets locally (`supabase start`, or `supabase seed buckets` run by
-- hand against a remote project), while a migration is applied the same way everywhere
-- (`db reset` locally, `db push` hosted), so the bucket and its limits cannot drift.
--
-- Objects are stored at `{user_id}/{invoice_id}` (invoices.storage_path). Only the API touches
-- them, through the Storage HTTP API with the service-role key. No policy is created on
-- storage.objects for anon or authenticated: RLS is on there, so with no policy a client can
-- neither list, read nor upload anything in this bucket. Never add one; a PDF reaches its
-- owner only through the API (`GET /v1/invoices/{id}/pdf`, M2c).
--
-- The lifecycle columns stay NULL: Storage only lets its own service role set them.
insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('invoices', 'invoices', false, 5 * 1024 * 1024, array['application/pdf']);
