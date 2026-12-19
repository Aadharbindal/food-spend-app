# Threat model: upload pipeline (M2b) and data rights (M2c-1)

Scope: the FastAPI service (`api/src/app/api`), its configuration (`app.config`), identity
helpers (`app.identity`: the verified caller, the subject hash, the Auth admin client), its
database writes (`app.db`), envelope encryption (`app.crypto`), invoice storage
(`app.storage`), the parser sandbox (`app.parsers.sandbox`) and the local Supabase project
(`supabase/`). It covers what exists at the end of M2c-1: `POST /v1/consent`,
`POST /v1/invoices` (M2b), and the data-rights routes `GET /v1/me/export`, `DELETE /v1/me`,
`GET /v1/invoices/{id}/pdf`, `DELETE /v1/invoices/{id}`, `PATCH /v1/orders/{id}`,
`DELETE /v1/orders/{id}` and `POST /v1/feedback` (M2c-1, section 2.11). The jobs (M2c-2), the
app (M3) and the hosted environments (M4) get their own sections when they are built.

Each control names the test that pins it. Test paths are under `api/tests/` unless they start
with `supabase/tests/` (pgTAP). Residual risks are listed per threat and collected at the end.

## 1. Assets

| Asset | Where it lives | Protection at rest |
|---|---|---|
| Invoice PDFs | Storage bucket `invoices` (private), path `{user_id}/{invoice_id}/{attempt}` (one object per upload attempt) | Sealed with the user's DEK (AES-256-GCM); the bucket takes only sealed bytes up to the PDF cap plus the seal overhead |
| Redacted snapshots | `invoice_snapshots` | Sealed with the user's DEK; customer blocks are redacted before sealing (snapshot format v1) |
| Orders, items, charges | `orders`, `order_items`, `order_charges` | Plaintext under row-level security (owner reads only); no address, phone or customer name is ever parsed into them |
| Shared merchant data | `merchants`, `merchant_name_reports` | Readable by every signed-in user (`merchants`); reports are never readable by clients |
| Keys | `INVOICE_MASTER_KEYS`, `CONSENT_HMAC_KEYS` (API host env); wrapped DEKs in `user_keys` | Master keys only in the API's environment; DEKs only wrapped in the database |
| Tokens | Supabase access tokens (bearer), the service-role key (API host env) | Never logged or returned; the service-role key is used for Storage calls and the Auth admin API (read the account email, delete the Auth user) only |
| Consent evidence | `consent_audit`, `profiles` | Append-only audit; the subject is an HMAC of the email, never the email |
| The data export (in transit) | `GET /v1/me/export` response: every row the account holds, its decrypted snapshots, the merchants its orders name, its own consent rows and the account email | Not stored by the API; TLS in transit (M4), `Cache-Control: no-store`, sent as an attachment; never logged; no key material, `invoices.layout_fingerprint` or `invoices.storage_path` in it |
| A decrypted invoice PDF (in transit) | `GET /v1/invoices/{id}/pdf` response (the API opens the sealed blob with the user's DEK) | Not stored by the API in plaintext; no signed URL is ever issued (the DEK never leaves the API); `Cache-Control: no-store`, `Content-Disposition: attachment; filename="invoice.pdf"`; never logged |

## 2. Actors and controls

### 2.1 Another signed-in user (IDOR, cross-user reads)

- **Controls**
  - The API connects as a member of `fsa_api` (NOLOGIN group role, no BYPASSRLS). Every query
    carries an explicit `user_id` predicate, and reads made for a user run through `as_user`
    so row-level security applies as well.
  - Clients (the `authenticated` role through PostgREST) read only their own rows and write
    nothing.
  - Storage paths are built only by `storage_path(user_id, invoice_id)`; any other path is refused.
    The bucket is private and anon has no access.
  - A duplicate upload is keyed on `(user_id, sha256)`, so another user's identical PDF never
    answers with someone else's result.
  - Every M2c-1 route that names a row (`GET /v1/invoices/{id}/pdf`, `DELETE /v1/invoices/{id}`,
    `PATCH /v1/orders/{id}` and the item and charge IDs in its body, `DELETE /v1/orders/{id}`,
    the `invoice_id` of `POST /v1/feedback`) reads it with the caller's `user_id`. Another
    user's row is answered exactly like a missing one, 404 `not_found`, never 403, and nothing
    of theirs changes.
  - The export reads every registered table and the merchants under `as_user`; the reads that
    run as `fsa_api` (the catalog, `consent_audit`, `user_keys`, snapshots, the held-PDF
    functions) each carry an explicit `user_id` or subject-hash predicate.
  - The SQL functions `pdf_held_until`, `active_pin_started_at` and `feedback_pin_cap` are
    executable by `fsa_api` only (no client role, not PUBLIC), so clients cannot probe another
    user's invoices through them.
- **Tests**: `api/test_upload.py::test_user_b_cannot_see_user_a_upload`,
  `real/test_real_upload.py` (the owner reads back through PostgREST with their own token),
  `storage/test_store.py::test_a_path_not_built_by_storage_path_is_refused`,
  `storage/test_store.py::test_anon_cannot_read_stored_object`,
  `supabase/tests/001_grants_test.sql`, `002_rls_test.sql`, `004_storage_test.sql`.
  M2c-1: `api/test_data_rights.py::test_user_a_cannot_touch_user_bs_data` (user A's token on
  every new route with user B's IDs, including B's item and charge in a PATCH of A's own order:
  every answer is 404 and B's rows and blobs are unchanged),
  `api/test_data_rights.py::test_export_holds_every_rows_table` (no other user's ID anywhere in
  the export), `db/test_export_build.py::test_other_users_rows_never_appear`, the per-route
  cases (`api/test_pdf_view.py::test_no_pdf_is_404`,
  `api/test_invoice_delete.py::test_delete_another_users_invoice_is_404`,
  `api/test_orders_patch.py::test_patch_another_users_order_is_404`,
  `api/test_orders_patch.py::test_a_line_of_another_order_is_404`,
  `api/test_orders_delete.py::test_delete_another_users_order_is_404_and_changes_nothing`,
  `api/test_feedback.py::test_feedback_on_another_users_invoice_is_404`,
  `db/test_orders.py::test_read_order_of_another_user_or_none_is_none`), and
  `supabase/tests/007_feedback_pins_test.sql` (the functions' privileges).

### 2.2 A stolen or forged token

- **Controls**
  - Tokens verify only against the Supabase JWKS, with asymmetric algorithms only (no HS256, no
    `none`). `aud`, `role`, `iss`, `exp` (zero leeway), `iat` (60 s future skew), `sub` (UUID)
    and `email` are all checked.
  - The JWKS is cached for 10 minutes; an unknown `kid` refetches at most once a minute, so a
    flood of made-up `kid`s cannot hammer Supabase. A JWKS outage is a 500, never a 401.
  - A tombstoned profile is rejected (account deletion in progress, ruling R3).
  - Uploads and data writes need current consent (`require_consent`).
  - Tokens and auth headers are never logged (2.7).
  - **Deleting the account needs a recent sign-in.** `DELETE /v1/me` refuses with 403
    `reauth_required` unless the newest `amr[].timestamp` in the token is at most 5 minutes
    before the server clock and at most 60 s (`IAT_FUTURE_SKEW`) ahead of it. A token without a
    usable `amr` is refused, and so is one where any `amr` entry lacks a numeric timestamp.
    `iat` does not count: a refreshed token has a fresh `iat` but keeps the sign-in's `amr`, so
    a token refreshed from a stolen refresh token cannot delete the account once its sign-in is
    more than 5 minutes old.
- **Tests**: `api/test_auth.py`, `api/test_auth_claims.py` (every rejection path,
  `test_jwks_refresh_is_rate_limited`, `test_tombstoned_user_is_rejected`,
  `test_recent_sign_in_accepts_amr_within_5_minutes`, `test_recent_sign_in_refusals`,
  `test_recent_sign_in_accepts_a_timestamp_up_to_the_skew_ahead`),
  `api/test_me_delete.py::test_stale_sign_in_is_403_reauth_required`,
  `api/test_consent.py::test_require_consent_blocks_until_current`.
- **Residual**
  - A stolen, still-valid access token works until it expires (Supabase default 1 hour). There
    is no server-side revocation list. Within 5 minutes of a sign-in it can also delete the
    account.
  - **Each rejected token costs one `auth_failed` insert** into `security_events` (and one
    pooled connection checkout). There is no rate limit on authentication failures in M2b, so
    an unauthenticated flood of bad tokens turns into database writes. Mitigation before launch
    (M4): rate limiting at the edge or proxy in front of the API, and a cap or sampling on the
    event.
  - A hard-deleted user (after `DELETE /v1/me` step 5, or an operator delete) has no profile row
    and keeps a valid token until expiry. Every guarded route answers it 401 `unauthorized`: the
    rate limit, the first dependency of each, cannot reference the gone Auth user
    (`app.db.rate_limit.UserGone`, 23503). Only `/v1/health` and a repeat `DELETE /v1/me` (204)
    answer otherwise (ruling R3;
    `api/test_me_delete.py::test_a_deleted_accounts_token_is_401_on_every_guarded_route`,
    `db/test_rate_limit.py::test_a_user_gone_from_auth_raises_user_gone`).

### 2.3 A malicious PDF

- **Controls**
  - Size: hard cap 5 MiB (5,242,880 bytes), enforced while streaming, before buffering, and at
    once when `Content-Length` already says more. The file name is never read.
  - Type: bytes must start with `%PDF-` whatever the declared content type (415 `not_a_pdf`, a
    `pdf_rejected` event, no row).
  - Parsing runs in a sandboxed child process: started isolated (`python -I`) in an empty temp
    directory with an allow-listed environment (no secrets, no `PYTHONPATH`), a 15 s wall-clock
    timeout with a process-tree kill, a memory cap, an output cap, a 10-page limit, and refusal
    of encrypted and image-only PDFs. Every failure is a `pdf_unprocessable` outcome.
  - The parsed result is validated (money is integer paise, totals must reconcile) before
    anything is stored; a failed outcome keeps no PDF.
  - Customer data never reaches parsed output: header allow-lists, customer-block redaction and
    the P1 wrapped-name rule decide what a snapshot may hold (2.8).
- **Tests**: `parsers/test_sandbox.py` (`test_flate_bomb_is_contained`,
  `test_timeout_is_unprocessable`, `test_output_beyond_cap_is_unprocessable`,
  `test_child_env_drops_secrets_and_keeps_allow_list`, `test_worker_runs_isolated`,
  `test_eleven_pages`, `test_encrypted_pdf`), `api/test_upload.py`
  (`test_file_too_large_is_rejected_before_buffering`,
  `test_declared_content_length_over_the_cap_is_rejected_unread`,
  `test_request_over_the_cap_is_rejected_while_streaming`,
  `test_not_a_pdf_is_415_and_creates_no_row`, `test_failed_invoice_stores_no_pdf`),
  `tests/fixtures/hostile` (synthetic hostile PDFs).
- **Residual**
  - **No OS network sandbox for the parser.** The worker has no secrets in its environment, but
    on Windows and in the default Linux setup it can still open network connections. A parser
    exploit (pdfplumber/pdfminer) could reach the network or the local filesystem with the API
    user's rights. Before launch: run the worker in a container or under seccomp/network
    namespaces with no egress.
  - The POSIX worker deadline if the caller itself is killed (backlog "P1 leftovers").

### 2.4 A crafted PDF used against shared data (R21 merchant-name squatting)

- **Threat**: two colluding accounts (Sybil cost: two email sign-ups and consent) upload crafted
  PDFs that carry any public GSTIN (there is no checksum or registry check) and the same chosen
  `Restaurant Name:`. Under R21 the second report publishes the name to `merchants.name_raw`,
  which every signed-in user can read, and R21 never overwrites a published name.
- **Controls**
  - The 2-user rule: a name is published only when two distinct users report the same
    normalised name for a `(platform, GSTIN/FSSAI)` key, and the first published name wins.
  - A name is reported only when it is publishable: whitespace collapsed, at most 100
    characters (before and after normalisation), and no character in the Unicode categories
    Cc, Cf, Co, Cs, Cn, Zl or Zp (bidi overrides, zero-width characters, BOM, NUL, private
    use). An unsafe name is not reported at all; the user's own order keeps the printed name.
  - The same bound in the database: the `merchant_name` domain (migration
    `20261213130000_merchant_name_checks.sql`) refuses those characters and lengths, so a
    bypass of the Python rule fails closed.
  - The publish lock: a publish takes `FOR NO KEY UPDATE` on the merchant row and re-checks
    `name_raw is null`, so two concurrent publishes cannot both win; ingests that cannot publish
    take no lock.
  - Clients cannot write `merchants` or `merchant_name_reports`; the upload rate limit and the
    consent gate bound how fast one account can report.
- **Tests**: `db/test_merchants.py` (`test_name_published_only_after_two_users`,
  `test_an_unpublishable_name_is_not_reported`, `test_a_name_of_the_maximum_length_is_published`,
  `test_the_database_refuses_every_character_the_name_rule_refuses`,
  `test_concurrent_first_reports_make_one_merchant_and_publish`,
  `test_an_ingest_that_cannot_publish_takes_no_lock`),
  `supabase/tests/006_merchant_names_test.sql`, `001_grants_test.sql`.
- **Residual**
  - Squatting stays possible until M2c's owner-only, audited "clear published merchant name"
    command exists (backlog "R21 name clear"); there is no unpublish path yet.
  - Homoglyph names (letters from other scripts that look alike) pass a category check.
  - Fabricated GSTINs each create a merchant row, bounded only by the upload rate limit.
  - A published name survives deletion of the accounts that reported it.
- **Render-side obligation (M3 and the email work)**: merchant names are untrusted text. The app
  renders them as plain text only, email templates HTML-escape them, and M2c's
  `PATCH /v1/orders/{id}` never writes name reports.

### 2.5 Upload floods (denial of service)

- **Controls**
  - Rate limit: 30 uploads per user per hour, and rejected uploads count (consent: 10 per hour).
    `take_rate_limit` runs in its own READ COMMITTED autocommit call, so it is exact under
    concurrency.
  - Admission gate: at most `max_concurrent_parses + max_waiting_parses` uploads (default 2 + 6)
    between admission and answer; one more is refused with 429 and `Retry-After` before it
    claims a row. The check and the take happen with no `await` in between, and the place is
    given back in a `finally`.
  - Async parse limiter: at most `max_concurrent_parses` sandboxed parses run at once; waiting
    uploads hold no worker thread, so a queue cannot starve other routes.
  - Per-user in-flight cap: a user with `MAX_UPLOADS_IN_FLIGHT = 2` uploads processing gets 429.
  - No pooled connection is held while the body streams, the sandbox parses or Storage is
    called.
- **Tests**: `api/test_upload.py` (`test_upload_rate_limited_after_30`,
  `test_a_rejected_upload_counts_against_the_limit`,
  `test_waiting_uploads_hold_no_worker_thread_and_a_full_queue_is_refused`,
  `test_a_burst_cannot_overfill_the_parse_queue`, `test_every_answer_gives_its_admission_back`,
  `test_a_user_with_two_uploads_in_flight_is_refused`,
  `test_no_pooled_connection_is_held_while_the_parse_runs`), `api/test_admission.py`,
  `db/test_rate_limit.py` (`test_rate_limit_concurrent_calls_are_exact`,
  `test_rate_limit_refuses_a_connection_inside_a_transaction`).
- **Residual**: the request body (at most about 5 MiB) is read before the admission gate, and
  there is no per-IP limit; many accounts can still load the parse queue. Edge rate limiting is
  an M4 item.

### 2.6 Races and retries (atomicity, stale re-claims)

- **Controls**
  - One ingest transaction (READ COMMITTED) writes the order, children, totals and snapshot; a
    fault at any step leaves no partial order, and the blob is deleted only after the row is
    marked failed.
  - A claim sets the row's `uploaded_at` to now, and that value is the attempt's claim token.
    A row left `processing` by a request that died is re-claimed once it is
    `stale_processing_seconds` old (and settings refuse a stale window shorter than the longest
    parse wait). An attempt whose row was claimed again can no longer mark it failed or write its
    result: the stale re-claim fence.
  - Concurrent uploads of the same bytes by one user make one invoice; two ingests by one user
    run one after the other (the profile row is locked `FOR NO KEY UPDATE`, by the one helper
    `app.db.profiles.lock_live_profile` that the claim and the ingest share).
  - An account deletion that lands after `current_caller` let an upload in is still refused:
    the claim and the ingest refuse a tombstoned profile under that lock, and the upload answers
    401 `unauthorized` like `current_caller`. An ingest refused this way is recovered like any
    failure (row marked failed, blob deleted).
  - Each upload attempt stores its PDF at its own path, `{user_id}/{invoice_id}/{attempt}`
    (the attempt is its claim token in UTC), and only ever deletes that path, only if it put a
    blob that no row names. A failed attempt's late cleanup therefore cannot delete a retry's
    blob. A failed row names no PDF (the `invoices_storage_path_own_attempt` CHECK also pins
    the path shape and refuses a path on a failed row).
- **Residual**: blobs no row names (a recovery whose mark or Storage delete failed, an earlier
  attempt's blob when a retry fails or succeeds, or an upload that put its blob after an
  account's prefix delete) wait for the M2c `sweep-orphans` job, which must spare in-flight
  uploads by age (`docs/M2-backlog.md`, upload protocol hand-offs). They
  stay sealed under the user's DEK meanwhile.
- **Tests**: `api/test_upload.py` (`test_fault_at_each_step_leaves_no_partial_order`,
  `test_a_fault_after_the_commit_keeps_the_committed_upload`,
  `test_concurrent_same_bytes_create_one_invoice`, `test_stale_processing_row_is_reparsed`,
  `test_a_late_attempt_never_touches_a_row_claimed_again`,
  `test_a_request_cancelled_while_it_claims_releases_the_claim_at_once`,
  `test_an_upload_tombstoned_before_its_claim_is_refused_and_leaves_no_row`,
  `test_an_upload_tombstoned_before_its_ingest_is_refused_and_keeps_nothing`,
  `test_a_failed_reparse_names_no_blob_and_never_touches_an_earlier_attempts`,
  `test_a_late_recovery_never_deletes_a_retrys_blob`), `storage/test_store.py`
  (`test_each_attempt_has_its_own_path`, `test_a_path_not_built_by_storage_path_is_refused`),
  `supabase/tests/002_rls_test.sql` (the storage-path CHECK cases), `db/test_ingest.py`
  (`test_ingest_refuses_a_row_this_attempt_no_longer_holds`, `test_fault_rolls_back_everything`,
  `test_two_ingests_by_one_user_run_one_after_the_other`), `db/test_profiles.py`
  (`test_a_live_profile_is_locked_until_the_transaction_ends`,
  `test_a_tombstoned_or_missing_profile_is_refused`).

### 2.7 Logs and errors (leaks through observability)

- **Controls**
  - Structured JSON logs with a request ID. `RedactingFilter` masks emails, Indian mobile
    numbers, JWTs, Supabase secret keys and bearer tokens in messages and fields, and exception
    text is never formatted (an exception message can quote user data).
  - The upload logs error classes, SQLSTATEs and Storage statuses only, never the file, its
    name, order contents or exception text.
  - `httpx`/`httpcore` are held at WARNING, so request URLs (with ids) are not logged at INFO.
  - Error bodies are `{"error": {"code", "message", "request_id"}}` and never echo input;
    settings validation hides input values; `Caller`, `UserKey` and the store hide their
    secrets in `repr`.
  - Run uvicorn with `--no-access-log`: the app writes its own redacted line per request.
  - `/docs`, `/redoc` and `/openapi.json` are served only when `EXPOSE_API_DOCS` is true (local
    development); elsewhere they are 404.
- **Tests**: `api/test_log_privacy.py::test_logs_hold_no_pdf_text_names_tokens_or_emails`
  (uploads a synthetic PDF full of PII markers under a PII-like file name, then since M2c-1 also
  views the PDF, exports, sends a feedback note, corrects the order, deletes an invoice and an
  order and deletes the account, and checks every log line of the `app` and root loggers: no
  email, token, file name, service-role key, PDF text, export content, feedback note, merchant
  or dish name, order ID or database error text), `api/test_logging.py`
  (`test_redacting_filter_masks`, `test_exception_text_is_never_formatted`,
  `test_httpx_does_not_log_request_urls_at_info`), `storage/test_store.py`
  (`test_storage_errors_carry_no_key_url_path_or_body`), `api/test_app.py`
  (`test_api_docs_are_hidden_by_default`), `real/test_support.py` (real-sample test failures
  never print a value).

### 2.8 Personal data inside stored text (P1)

- **Controls**: snapshots are redacted documents; header and footer lines are kept only from
  allow-lists; customer blocks are dropped; a free-text field that shares a word with the
  customer name is stubbed. The P1 rule skips the snapshot when a wrapped item name has a
  continuation line that does not look like part of a dish name (it could be a customer
  instruction).
- **Tests**: `parsers/test_redaction.py`, `parsers/test_pipeline.py`,
  `real/test_real_samples.py::test_real_samples_leak_no_customer_data` (local only).
- **Residual**: **the P1 rule is a heuristic.** It narrows the risk of customer text inside a
  wrapped item name and does not close it; such text could reach `order_items.raw_name` and the
  snapshot. The real-sample set is 5 invoices from one city.

### 2.9 A leaked backup

- **Controls**: PDFs and snapshots are sealed under per-user DEKs (envelope encryption below),
  and the DEKs are stored only wrapped by a master key that is not in the database or the
  bucket. A database or bucket backup alone does not open them. The consent audit holds an HMAC
  of the email, not the email.
- **Envelope encryption**: one DEK per user (32 random bytes), wrapped with AAD
  `dek|user_id|master_key_id`; each blob is `FSA1` + nonce + AES-256-GCM ciphertext and tag with
  AAD `pdf|invoice_id|user_id|dek_id` (the PDF) or `snapshot|invoice_id|user_id|dek_id` (the
  snapshot), so a blob moved to another invoice or user, a snapshot ciphertext placed at the
  PDF's Storage path (or the reverse), or a wrapped DEK copied to another row or relabelled with
  another kid, does not open. The master keyring may
  hold old kids: a DEK unwraps under the kid stored in its row, so re-wrapping under a new
  master kid (M2c `rewrap-keys`) changes only `wrapped_dek` and `master_key_id`, never an AAD.
  Deleting a user's key row crypto-shreds their PDFs and snapshots.
- **Tests**: `crypto/test_envelope.py` (`test_wrong_aad_fails`,
  `test_invoice_aad_names_kind_invoice_user_and_dek_id`,
  `test_a_snapshot_does_not_open_as_the_pdf_of_its_invoice`, `test_decrypt_error_reveals_nothing`),
  `crypto/test_keys.py` (`test_wrap_aad_is_dek_user_and_kid`,
  `test_unwrap_with_anything_else_fails`, `test_unwrap_with_old_master_kid`,
  `test_concurrent_get_or_create_makes_one_key`), `db/test_ingest.py`
  (`test_snapshot_decrypts_to_the_same_document`),
  `storage/test_store.py::test_bucket_accepts_ciphertext_only_under_the_pdf_content_type`,
  `supabase/tests/005_user_keys_test.sql`.
- **Residual**: orders, items, charges and merchant names are plaintext in the database (they
  hold no address, phone or customer name, but they are the user's spending history). A
  database backup exposes them. Hosted backups must be encrypted and access-controlled (M4).

### 2.10 A compromised API host

- **Residual (accepted for M2b)**: **the master key and the service-role key live on the API
  host**, in its environment. Whoever controls the host can unwrap every DEK, read and delete
  every blob through the service-role key, and act as `fsa_api` in the database. The controls
  only limit the blast radius:
  - the service-role key is used only for Storage calls and the Auth admin API (since M2c-1:
    read an account's email, delete an Auth user), never logged, never in errors or OpenAPI
    (`storage/test_store.py::test_repr_hides_the_key_and_url`,
    `test_a_transport_failure_is_a_storage_error_naming_nothing_secret`,
    `identity/test_auth_admin.py::test_auth_admin_error_hides_key_and_url`);
  - `fsa_api` has no BYPASSRLS and cannot run DDL (`001_grants_test.sql`);
  - the parser sandbox gets none of these secrets
    (`parsers/test_sandbox.py::test_child_env_drops_secrets_and_keeps_allow_list`).
  - Later: a KMS or secrets manager for the master key, a Storage role narrower than the service
    role, and host hardening (M4).

### 2.11 Data rights: export, account deletion, PDF view, corrections and deletes (M2c-1)

Shared rules: every route needs a valid token and `X-App-Version`, and every route but
`DELETE /v1/me` needs current consent. Every route answers `Cache-Control: no-store`. Each has
its own rate bucket (`export` 5 per day, `delete` 3 per hour, `pdf` 60, `correction` 60,
`feedback` 30 and `item_delete` 60 per hour). Every write that can race an upload takes
`lock_live_profile` in a READ COMMITTED transaction (deletion step 1 takes `lock_profile`, which
admits a tombstone). The security events `export_requested`, `account_deleted`,
`order_deleted`, `invoice_deleted` and `pdf_viewed` carry the caller's subject hash, never an
ID or a name. Cross-user access is in 2.1, log privacy in 2.7.

- **Controls: the export (`GET /v1/me/export`)**
  - It is driven by the catalog: `app.db.export.user_tables` lists every `public` table with a
    `user_id` column (plus `profiles`), and the export fails closed when that list differs from
    `EXPORT_REGISTRY` (a table missing from the registry, or a registered table that is gone),
    so a new table is never silently left out.
  - A snapshot or key that does not open is a 500 logged exactly as the PDF route and the
    invoice delete log it (`app.api.held_pdf.sealed_data_must_open`: the error class only).
  - It holds no key material: `user_keys` is excluded, snapshots are exported decrypted and
    redacted (never their ciphertext), and `invoices.layout_fingerprint` and
    `invoices.storage_path` are omitted. `consent_audit` rows are exported without their
    `subject_hash` and `hmac_key_id`.
  - `consent_audit` is bounded to this account's life (`app.db.consent_audit.OWN_CONSENT_AUDIT`):
    the subject hash under any key of the HMAC ring, plus `account_deleted_at is null`, plus
    `created_at >=` the profile's `created_at`. An email used again by a later account never
    shows the former account's rows.
  - The account email is the one Auth holds now, and so is the `export_requested` event's
    subject hash; an account Auth no longer knows answers 401.
  - It is sent as an attachment (`Content-Disposition: attachment;
    filename="food-spend-export.json"`) and writes one `export_requested` event.
- **Controls: the account deletion (`DELETE /v1/me`, `app.db.deletion.delete_account`)**
  - Recent sign-in (`amr`, 2.2). Consent is not required: withdrawing consent means deleting
    the account, so a user without current consent can still delete.
  - The `delete` rate limit is charged before the Auth read, so a call past the limit never
    reaches Auth.
  - It hashes the email Auth holds now, not the token's: an older token's address may by now
    be another account's.
  - Five steps in a fixed order (`DELETION_STEPS`: `tombstone`, `audit`, `shred`, `storage`,
    `auth_user`), each idempotent and each on a short connection of its own. The tombstone
    commits first, so every other route and the upload refuse the user from then on (the
    upload's claim and ingest refuse a tombstone under the same lock). The shred (deleting
    `user_keys`) commits before the Storage and Auth deletes, so a later failure never leaves
    ciphertext next to its key. A failure at any step answers 500 with the earlier steps
    committed; a retry by the same (tombstoned or vanished) caller finishes the rest, and once
    everything is gone a repeat answers 204 and writes nothing.
  - `POST /v1/consent` takes the profile lock too (READ COMMITTED), and its profile upsert
    refuses a tombstone, so a consent racing step 1 either commits its `consent_audit` row
    before the tombstone (step 2 then marks it) or answers 401 and writes nothing.
  - The `account_deleted` event is written once, by the transaction that sets the tombstone, so
    retries and two concurrent deletes never write a second one.
  - Step 2 marks only this account's `consent_audit` rows, with `and account_deleted_at is null`
    in the `UPDATE` (retry-safe under the append-only trigger).
  - `InvoiceStore.delete_user_prefix` lists the whole `{user_id}/` prefix first (list-v2, page
    by page), refuses any listed name outside `{user_id}/` before deleting anything, and
    requires `hasNext` on every page: a page of another shape fails the listing instead of
    ending it early, so a prefix delete never reports success with objects left.
- **Controls: the PDF view, corrections and deletes**
  - `GET /v1/invoices/{id}/pdf` serves a PDF only while `public.pdf_held_until` says it is held
    (one SQL predicate, shared with the export's PDF list and the feedback pin check); otherwise
    404 without saying why. The bytes are opened with the user's DEK and the `pdf|` AAD; a blob
    that does not open is a 500 with the error class logged only. Each view writes one
    `pdf_viewed` event; a refused view writes none.
  - `PATCH /v1/orders/{id}` audits each changed field in `order_corrections`, never writes
    `merchant_name_reports` (a correction cannot feed R21 publishing), and sets
    `orders.corrected_at`, so ingest never replaces a corrected order's children.
  - `DELETE /v1/orders/{id}` and `DELETE /v1/invoices/{id}` delete rows in one transaction and
    the blobs after the commit, best effort; an invoice still `processing` answers 409
    `invoice_processing`. A source-invoice delete rebuilds the order from the next invoice in
    one transaction after a re-check; a rebuild that fails by chance (a parse that may pass, a
    Storage or database error, a key or snapshot that does not open) is a 500 that changes
    nothing, never an order deleted.
  - A duplicate upload whose row is deleted before it reads the stored result answers 409
    `upload_in_progress`, never 500.
- **Tests**: the export: `db/test_export_build.py` (`test_registry_covers_every_user_table`,
  `test_a_table_missing_from_the_registry_fails_the_export`, `test_every_rows_table_is_exported`,
  `test_invoices_omit_internal_columns`, `test_snapshot_is_decrypted_under_its_invoice`,
  `test_consent_audit_found_under_an_old_hmac_key`,
  `test_a_former_accounts_consent_audit_is_not_exported`),
  `api/test_data_rights.py::test_export_holds_every_rows_table` (no key column anywhere, no
  omitted audit or invoice column), `api/test_export_route.py`
  (`test_export_answers_with_headers_and_event`, `test_an_account_gone_from_auth_is_401`,
  `test_export_requires_consent`, `test_export_rate_limited_after_5_per_day`,
  `test_the_event_hashes_the_email_auth_holds_now`,
  `test_a_snapshot_that_does_not_open_is_500_logged_like_the_pdf_route`).
  The account deletion: `api/test_data_rights.py`
  (`test_delete_me_leaves_nothing_for_any_registry_table`, run once and twice,
  `test_delete_me_fault_after_each_step_then_retry_finishes`), `api/test_me_delete.py`
  (`test_the_event_name_and_steps_are_pinned`, `test_the_steps_run_in_order`,
  `test_a_failure_after_each_step_is_finished_by_a_retry`,
  `test_repeat_after_completion_answers_204_without_writes`,
  `test_a_deleted_accounts_token_is_401_on_every_guarded_route`,
  `test_tombstoned_profile_can_resume_deletion`,
  `test_delete_without_current_consent_is_allowed`,
  `test_the_email_auth_holds_now_is_hashed_not_the_tokens`,
  `test_another_accounts_consent_rows_stay_unmarked`,
  `test_a_rate_limited_delete_never_calls_auth`, `test_delete_me_rate_limited_after_3`,
  `test_two_deletes_at_once_both_answer_204_with_one_event`,
  `test_delete_holds_one_pooled_connection_at_a_time`,
  `test_deletion_against_an_in_flight_upload`), `api/test_consent.py`
  (`test_consent_tombstoned_after_the_caller_check_is_401_and_writes_nothing`,
  `test_consent_waiting_on_a_tombstone_insert_is_401_and_writes_nothing`), `db/test_deletion.py`
  (`test_a_tombstone_inserted_meanwhile_is_not_set_twice`,
  `test_without_an_email_nothing_is_marked_and_the_event_has_no_subject`),
  `storage/test_store.py` (`test_delete_user_prefix_removes_every_attempt`,
  `test_delete_user_prefix_pages_through_the_listing`,
  `test_delete_user_prefix_refuses_a_name_outside_the_prefix`,
  `test_a_list_page_of_another_shape_is_a_storage_error`).
  The PDF view, corrections and deletes: `api/test_pdf_view.py`
  (`test_owner_gets_the_original_pdf`, `test_pinned_pdf_is_served_after_expiry`,
  `test_no_pdf_is_404`, `test_blob_that_fails_to_open_is_500`),
  `db/test_corrections.py::test_correction_never_writes_merchant_name_reports`,
  `db/test_ingest.py::test_a_corrected_order_keeps_its_children_and_status`,
  `api/test_invoice_delete.py` (`test_processing_invoice_is_409_invoice_processing`,
  `test_a_parse_that_may_pass_is_500_and_never_deletes_the_order`,
  `test_a_snapshot_that_fails_to_replay_is_500_and_changes_nothing`,
  `test_duplicate_upload_racing_invoice_delete_answers_409`),
  `api/test_orders_delete.py::test_blob_delete_failure_still_answers_204`,
  `supabase/tests/007_feedback_pins_test.sql` (the held predicate and the 60-day pin cap),
  `supabase/tests/008_order_corrected_at_test.sql`.
- **Residual**
  - **Email change.** Supabase Auth lets a signed-in client change its email
    (`PUT /auth/v1/user`; double confirmation is on). The app offers no such screen, but the
    premise of spec 7.11 ("the app offers no email change") does not hold at the Auth layer.
    The consent hash and the export and deletion matching follow the email Auth holds now, so
    `consent_audit` rows hashed under an old address are missed by both the export and the
    deletion (they are not marked `account_deleted_at`). `account_deleted` and
    `export_requested` hash the email Auth holds now. `order_deleted`, `invoice_deleted`,
    `pdf_viewed` and `pdf_rejected` hash the token's email (audit correlation only), and so does
    `POST /v1/consent` for its `consent_audit` row: after a change, one account's events split
    across two subject hashes. Open decision for M2c-2 or launch: block email change in Auth, or
    re-record consent on a change.
  - **A blob put after the prefix delete.** An upload that claimed before the tombstone and
    puts its blob after step 4 leaves a blob no row names. It is unreadable (the DEK is
    shredded) and waits for M2c-2's `sweep-orphans`.
  - **A DEK re-created after step 3.** Such an upload can also create a new `user_keys` row
    after the shred (`get_or_create_user_key` runs outside the profile lock). It lives until
    step 5's cascade (or M2c-2's `finish-deletions`): "no DEK left" holds after step 5, not
    after step 3.
  - **A stalled upload during the deletion.** A repeat upload paused after its claim, before it
    reads its stored result, while `DELETE /v1/me` runs, answers a transient 409
    `upload_in_progress` (`api/test_me_delete.py::test_deletion_against_an_in_flight_upload`).
    The client's retry then gets 401: while the account is tombstoned
    (`api/test_auth.py::test_tombstoned_user_is_rejected`), and once it is gone
    (`api/test_me_delete.py::test_a_deleted_accounts_token_is_401_on_every_guarded_route`).
  - **Orphaned merchants.** Shared `merchants` rows named only by a deleted user's orders stay.
    They are shared reference data (a restaurant's public trading details), not personal data.
  - **A rebuild failure.** A snapshot that no longer replays on an invoice-delete rebuild
    answers 500 and changes nothing; the user cannot delete that source invoice until the
    parser is fixed. It is never a silent order loss.
  - **An unreadable peer.** During a rebuild, a peer invoice that cannot be read keeps its
    stored conflict flag (`app.api.invoice_deletion`); it is not re-checked against the new
    source.
  - **Hosted Storage list-v2.** `delete_user_prefix` uses Storage's list-v2 endpoint. The hosted
    Storage must support it (a deploy-time check). If it does not, step 4 fails loudly (500) and
    the retry or `finish-deletions` finishes it once fixed.
  - **An interrupted deletion with no retry.** Until M2c-2's `finish-deletions` backstop exists,
    a deletion that failed after the tombstone finishes only when the user calls
    `DELETE /v1/me` again. The tombstone already locks the user out.

## 3. Residual risks (summary)

| Risk | Where it is handled next |
|---|---|
| Master key and service-role key on the API host | M4: KMS / secrets manager, narrower Storage credential |
| P1 wrapped-name rule is a heuristic | More real samples (backlog m9); parser work in SP2/SP5 |
| No OS network sandbox for the parser worker | Before launch (M4): container or seccomp/namespaces, no egress |
| Each bad token costs one `auth_failed` insert; no auth-failure rate limit | M4: edge rate limiting; cap or sample the event |
| R21 name squatting by two colluding accounts | M2c: owner-only, audited clear command |
| Homoglyph and fabricated-GSTIN merchant names | Render as plain text (M3); revisit if abuse appears |
| A stolen access token works until it expires (and can delete the account within 5 minutes of its sign-in) | Supabase token lifetime; `DELETE /v1/me` needs a recent `amr` sign-in |
| Plaintext order history in database backups | M4: encrypted, access-controlled hosted backups |
| No per-IP or per-network upload limit | M4: edge rate limiting |
| Blobs no row names (failed cleanups, earlier attempts, best-effort deletes after `DELETE /v1/orders` and `DELETE /v1/invoices`) stay until swept | M2c-2: `sweep-orphans`, sparing in-flight uploads |
| Blob put after an account's prefix delete (unreadable; DEK shredded) | M2c-2: `sweep-orphans` |
| A DEK re-created after the deletion's shred lives until step 5 | Step 5's cascade; M2c-2: `finish-deletions` |
| An interrupted account deletion waits for the user's retry | M2c-2: `finish-deletions` (tombstoned more than 1 hour ago) |
| Auth lets a client change its email; old-address `consent_audit` rows are missed by export and delete | M2c-2 or launch: block email change in Auth, or re-record consent on a change |
| Hosted Storage must support list-v2 for the prefix delete | Deploy-time check (M4) |
| Shared merchants named only by a deleted user's orders stay | Accepted: shared reference data, not personal data |
