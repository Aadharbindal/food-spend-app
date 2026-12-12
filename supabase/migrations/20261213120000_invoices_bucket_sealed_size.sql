-- Lets the invoices bucket hold a sealed 5 MiB PDF (M2b Task 6). Pinned by
-- supabase/tests/004_storage_test.sql and api/tests/storage/test_store.py.
--
-- The API stores each PDF encrypted (api/src/app/crypto/envelope.py), which adds 32 bytes:
-- a 4-byte format header, a 12-byte nonce and a 16-byte GCM tag. The upload cap stays exactly
-- 5 MiB (5,242,880 bytes, global constraints), so the bucket must take 5 MiB + 32 bytes; with
-- the old 5 MiB limit a PDF right at the cap would pass the API and then be refused by Storage.
-- The limit must equal MAX_OBJECT_BYTES in api/src/app/storage/store.py.
--
-- The MIME allow-list stays ['application/pdf']: Storage checks only the declared content type,
-- and the API declares a sealed PDF as application/pdf.
update storage.buckets
set file_size_limit = 5 * 1024 * 1024 + 32
where id = 'invoices';
