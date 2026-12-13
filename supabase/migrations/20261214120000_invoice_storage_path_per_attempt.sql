-- Each upload attempt stores its PDF at a path of its own (M2b final fix wave). Pinned by
-- supabase/tests/002_rls_test.sql and api/tests/storage/test_store.py.
--
-- Before, every attempt at an invoice used `{user_id}/{invoice_id}`. A failed attempt's late
-- cleanup could then delete the blob that a retry of the same file had just put there, and the
-- retry would commit a row naming a missing object. Now the path is
-- `{user_id}/{invoice_id}/{attempt}`, where `{attempt}` is the attempt's claim token
-- (`invoices.uploaded_at` when it claimed the row) in UTC to the microsecond, written
-- `YYYYMMDDTHHMMSSffffffZ` (api/src/app/storage/store.py, storage_path). An attempt only ever
-- deletes its own path; blobs no row names are left to the orphan sweep (M2c).
--
-- The CHECK keeps both earlier rules: no PDF for a failed invoice (M2 design 7.9), and a path
-- only inside the owner's prefix and the invoice's own folder. The attempt segment is matched
-- strictly (digits, `T`, `Z`), so no `/`, `..` or other character can follow the folder. UUID
-- text is hex digits and hyphens, which have no special meaning in a regular expression.
-- No hosted data exists yet, and every local row is rebuilt by `db reset`.
alter table public.invoices
  drop constraint invoices_storage_path_own_prefix,
  add constraint invoices_storage_path_own_attempt check (
    storage_path is null
    or (
      status <> 'failed'
      and storage_path ~ ('^' || user_id::text || '/' || id::text || '/[0-9]{8}T[0-9]{12}Z$')
    )
  );

comment on column public.invoices.storage_path is
  'The sealed PDF of the attempt that produced this result: {user_id}/{invoice_id}/{attempt} '
  'in the private invoices bucket; null when no PDF is kept.';
