# Threat model: upload pipeline (M2b), data rights (M2c-1), jobs (M2c-2) and the Android app (M3)

Scope: the FastAPI service (`api/src/app/api`), its configuration (`app.config`), identity
helpers (`app.identity`: the verified caller, the subject hash, the Auth admin client), its
database writes (`app.db`), envelope encryption (`app.crypto`), invoice storage
(`app.storage`), the parser sandbox (`app.parsers.sandbox`) and the local Supabase project
(`supabase/`). It covers what exists at the end of M2c-2: `POST /v1/consent`,
`POST /v1/invoices` (M2b), and the data-rights routes `GET /v1/me/export`, `DELETE /v1/me`,
`GET /v1/invoices/{id}/pdf`, `DELETE /v1/invoices/{id}`, `PATCH /v1/orders/{id}`,
`DELETE /v1/orders/{id}` and `POST /v1/feedback` (M2c-1, section 2.11), the email-change
re-consent (M2c-2, section 2.12) and the maintenance jobs, `fsa-jobs` in `app.jobs`, with the
`fsa_jobs` database role and the deletion ledger (M2c-2, section 2.13), and what the Android app
keeps on the phone (M3, section 2.14). What the hosted
environments add (M4a) is in section 2.15. The breach procedure is
`docs/security/breach-runbook.md`; the jobs' operating guide is `docs/ops/jobs-runbook.md`.

Each control names the test that pins it. Test paths are under `api/tests/` unless they start
with `supabase/tests/` (pgTAP); in section 2.14 they are under `app/`. Residual risks are listed per threat and collected at the end.

## 1. Assets

| Asset | Where it lives | Protection at rest |
|---|---|---|
| Invoice PDFs | Storage bucket `invoices` (private), path `{user_id}/{invoice_id}/{attempt}` (one object per upload attempt) | Sealed with the user's DEK (AES-256-GCM); the bucket takes only sealed bytes up to the PDF cap plus the seal overhead |
| Redacted snapshots | `invoice_snapshots` | Sealed with the user's DEK; customer blocks are redacted before sealing (snapshot format v1) |
| Orders, items, charges | `orders`, `order_items`, `order_charges` | Plaintext under row-level security (owner reads only); no address, phone or customer name is ever parsed into them |
| Shared merchant data | `merchants`, `merchant_name_reports` | Readable by every signed-in user (`merchants`); reports are never readable by clients |
| Keys | `INVOICE_MASTER_KEYS`, `CONSENT_HMAC_KEYS` (API host env and the jobs' env file); wrapped DEKs in `user_keys` | Master keys only in the API's and the jobs' environment; DEKs only wrapped in the database |
| Tokens | Supabase access tokens (bearer), the service-role key (API host env and the jobs' env file) | Never logged or returned; the service-role key is used for Storage calls and the Auth admin API (read the account email, delete the Auth user) only |
| Consent evidence | `consent_audit`, `profiles`, `account_subject_hashes` (each hash an account consented under, with its window) | Append-only audit (purged only by `fsa_jobs`, 3 years after the last event); the subject is an HMAC of the email, never the email; `account_subject_hashes` has no client grant |
| Security events | `security_events` | Append-only for `fsa_api` (SELECT and INSERT only); purged only by `fsa_jobs` after 1 year; the subject is an HMAC of the email; `details` is a JSON object of at most 2 KB with counts and ids, plus the merchant's old name for `merchant_name_cleared` (a restaurant name, not a customer's), never customer personal data |
| Deletion ledger | One object `{user_id}` per deleted account, body `{"deleted_at"}` only. Hosted: a private bucket in the vault, a second Supabase project. Local: the Storage bucket `deletion-ledger` (private, JSON only, at most 256 bytes an object, no client policy) | No email or hash; kept for `BACKUP_WINDOW_DAYS` + 30 days. It survives a database restore because it is not in that database (section 2.13) |
| Database backups | A private bucket in the vault: `public`, `auth` and the migration history, sealed with AES-256-GCM under a key of their own | The orders of every account, emails and sign-in records. Deleted by `purge-backups` after 7 days (section 2.15) |
| The data export (in transit) | `GET /v1/me/export` response: every row the account holds, its decrypted snapshots, the merchants its orders name, its own consent rows and the account email | Not stored by the API; TLS in transit (M4), `Cache-Control: no-store`, sent as an attachment; never logged; no key material, `invoices.layout_fingerprint` or `invoices.storage_path` in it |
| A decrypted invoice PDF (in transit) | `GET /v1/invoices/{id}/pdf` response (the API opens the sealed blob with the user's DEK) | Not stored by the API in plaintext; no signed URL is ever issued (the DEK never leaves the API); `Cache-Control: no-store`, `Content-Disposition: attachment; filename="invoice.pdf"`; never logged |
| What the app keeps on the phone | The app's private storage: the session, an email address and code time during a sign-in, a pending consent, queued invoice copies, an opened PDF, an export file, fingerprints of shared files | Android's app sandbox, left out of Android's backup and of a move to a new phone; the session and the sign-in address are also encrypted with keys in the Android Keystore. Section 2.14 lists each with its lifetime |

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
    pooled connection checkout), up to 20 a minute per client address. After that the API answers
    429 and writes nothing (`app.api.auth_failures`, `api/test_auth_failures.py`). Every token is
    still verified first, so a valid one works from an address an attacker shares. The
    address is the one the platform's front end saw (`CF-Connecting-IP`), never one the client
    sent, and is not stored or logged. The count is per instance and in memory, and
    many addresses still get through: limits at the network's edge are SP7.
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
  - **The worker's isolation is Linux only.** There it marks itself unreadable and installs a
    seccomp filter before it reads the PDF: no new socket, program or process, no reading of
    another process, no signalling it. The filter lists what is refused, and the worker runs as
    the API's user, so a call nobody listed could still disturb the API (not read its secrets); a
    user of its own for the worker would close that. Without the filter the parse fails (`app.parsers.isolation`,
    `parsers/test_isolation.py`). On Windows, used for development only, none of this applies. The
    worker can still read the files of the API's user, which hold no secret in the image.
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
  - Squatting stays possible, but since M2c-2 the owner can undo it: `fsa-jobs
    clear-merchant-name <merchant_id>` clears the published name and its reports, audited as
    `merchant_name_cleared` (section 2.13). It is a CLI on the jobs' login, never a client path.
  - An ingest that reads the name as already published takes no lock
    (`test_an_ingest_that_cannot_publish_takes_no_lock`), so one report can land just after a
    clear. One report alone cannot publish: a second user must report the same name again.
  - Homoglyph names (letters from other scripts that look alike) pass a category check.
  - Fabricated GSTINs each create a merchant row, bounded only by the upload rate limit.
  - A published name survives deletion of the accounts that reported it.
- **Render-side obligation (M3 and the email work)**: merchant names are untrusted text. The app
  renders them as plain text only, email templates HTML-escape them, and M2c's
  `PATCH /v1/orders/{id}` never writes name reports.

### 2.5 Upload floods (denial of service)

- **Controls**
  - Rate limit: 120 uploads per user per hour, and rejected uploads count (consent: 10 per hour).
    Raised from 30 in M3 for heavy testers' first upload (100 or more invoices on day one); one
    parse per file is cheap, and the admission gate and in-flight cap below still bound the load.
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
- **Tests**: `api/test_upload.py` (`test_the_120th_upload_in_an_hour_is_allowed`,
  `test_upload_rate_limited_after_120`,
  `test_a_rejected_upload_counts_against_the_limit`,
  `test_waiting_uploads_hold_no_worker_thread_and_a_full_queue_is_refused`,
  `test_a_burst_cannot_overfill_the_parse_queue`, `test_every_answer_gives_its_admission_back`,
  `test_a_user_with_two_uploads_in_flight_is_refused`,
  `test_no_pooled_connection_is_held_while_the_parse_runs`), `api/test_admission.py`,
  `db/test_rate_limit.py` (`test_upload_bucket_allows_120_per_hour`,
  `test_rate_limit_concurrent_calls_are_exact`,
  `test_rate_limit_refuses_a_connection_inside_a_transaction`).
- **Residual**: the request body (at most about 5 MiB) is read before the admission gate, and
  there is no per-IP limit; many accounts can still load the parse queue. Edge rate limiting is
  an SP7 item.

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
  account's prefix delete) stay until the hourly `sweep-orphans` (section 2.13), which spares
  in-flight uploads by age. They stay sealed under the user's DEK meanwhile. A row left
  `processing` by a dead attempt is failed by the hourly `reset-stuck`.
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
  Deleting a user's key row crypto-shreds their PDFs and snapshots in the live database and
  bucket only: a database backup taken before the deletion holds both the sealed snapshots and
  the wrapped DEK, and the master key is not rotated on deletion, so whoever holds that backup
  and the master key can open them until the backup expires. The privacy notice (section 9)
  says so; after a restore, `replay-deletions` deletes the account again (section 2.13).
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
  database backup exposes them. Hosted backups are
  sealed before they are stored (section 2.15).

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
    (`parsers/test_sandbox.py::test_child_env_drops_secrets_and_keeps_allow_list`);
  - the API's login is in `fsa_api` only: it cannot update or delete `security_events` or
    execute the audit purge functions, so it cannot erase audit evidence (section 2.13).
  - The jobs' host holds the same keys (the jobs open and re-wrap sealed data) plus a login in
    `fsa_jobs`, which can purge events older than 1 year and `consent_audit` rows 3 years past
    their last event, nothing younger (the ages are fixed inside the functions). A compromised
    jobs host is as bad as a compromised API host, plus that purge.
  - M4b: the API and the jobs are two Render services, each with its own settings, so a break-in at
    the API does not reach the jobs' or the backup's login. Later: a KMS for the master key and a
    Storage role narrower than the secret key.

### 2.11 Data rights: export, account deletion, PDF view, corrections and deletes (M2c-1)

Shared rules: every route needs a valid token, and every route but `DELETE /v1/me` needs
a current `X-App-Version` and current consent. Every route answers `Cache-Control: no-store`. Each has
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
    `account_deleted_at is null`, `created_at >=` the profile's `created_at`, and (since M2c-2)
    a hash in the account's history written inside that hash's window (section 2.12); an
    account with an empty history owns no row (every consent records its hash, so only a
    profile that never consented has none). An email used again by a later account never shows the former
    account's rows.
  - Since M2c-2 the export needs current consent under the email Auth holds now: after an
    email change it answers 403 `consent_required` until the user consents again (section
    2.12). The account deletion does not need it.
  - The account email is the one Auth holds now, and so is the `export_requested` event's
    subject hash; an account Auth no longer knows answers 401.
  - It is sent as an attachment (`Content-Disposition: attachment;
    filename="food-spend-export.json"`) and writes one `export_requested` event.
- **Controls: the account deletion (`DELETE /v1/me`, `app.db.deletion.delete_account`)**
  - Recent sign-in (`amr`, 2.2). Consent is not required: withdrawing consent means deleting
    the account, so a user without current consent can still delete.
  - No current app version is required either: someone whose phone cannot take an update can still
    delete. This opens nothing to an attacker, because the header is whatever the client sends;
    the token, the recent sign-in and the rate limit are the guards, and they stay.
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
  `test_an_app_of_any_version_deletes_the_account`,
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
  - **Email change: closed in M2c-2** (section 2.12). `order_deleted`, `invoice_deleted`,
    `pdf_viewed` and `pdf_rejected` still hash the token's email (audit correlation only), so
    after a change one account's events split across two subject hashes.
  - **A blob put after the prefix delete.** An upload that claimed before the tombstone and
    puts its blob after step 4 leaves a blob no row names. It is unreadable (the DEK is
    shredded) and the hourly `sweep-orphans` removes it
    (`jobs/test_sweep_orphans.py::test_sweep_takes_a_blob_put_after_a_prefix_delete`).
  - **A DEK re-created after step 3.** Such an upload can also create a new `user_keys` row
    after the shred (`get_or_create_user_key` runs outside the profile lock). It lives until
    step 5's cascade, or until `finish-deletions` runs the steps again
    (`jobs/test_finish_deletions.py::test_finish_deletions_removes_a_dek_recreated_after_the_shred`):
    "no DEK left" holds after step 5, not after step 3.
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
  - **Hosted Storage list-v2.** `delete_user_prefix` and `sweep-orphans` (`InvoiceStore.list_all`)
    use Storage's list-v2 endpoint, and the sweep reads its `created_at`. The hosted Storage
    must support both (a deploy-time check). If it does not, step 4 fails loudly (500) and the
    retry or `finish-deletions` finishes it once fixed.
  - **An interrupted deletion with no retry: closed in M2c-2.** The daily `finish-deletions`
    finishes every deletion tombstoned more than 1 hour ago
    (`jobs/test_finish_deletions.py::test_finish_deletions_finishes_after_a_fault_at_each_step`).
    The tombstone locks the user out meanwhile.

### 2.12 An email change (M2c-2)

- **Threat**: Supabase Auth lets a signed-in client change its email (`PUT /auth/v1/user`,
  double confirmation on), although the app offers no such screen. Consent, export and deletion
  match `consent_audit` by the subject hash of an email, so before M2c-2 the rows written under
  an old address were missed by the export and left unmarked by the deletion. A naive fix (match
  every address the account ever had) would let an account see, or mark, rows that a later
  holder of its old address wrote.
- **Controls** (spec 5.5, `app.db.subject_hashes`)
  - `public.account_subject_hashes` records each hash an account consented under with the
    window it held the address (`first_seen_at`, `last_seen_at`; null while open). No client
    role has a grant; `fsa_api` may read, insert and set `last_seen_at` only; it goes with the
    profile by the cascade. The export includes it (the user's own data).
  - Recording a hash for an account closes the account's other open windows and every other
    account's open window on the same hash, at the database `now()` of the recording
    transaction, the time the consent's own audit row takes.
  - The consent gate (`require_consent`) also checks that the token email's hash, under any
    configured HMAC key, is in the account's history. If it is not, every consent-gated route
    (the export included) answers 403 `consent_required`, and the app shows the notice again.
  - An account with an empty history is refused (403 `consent_required`) like any address it
    never consented under; consenting records its hash. No address is ever recorded outside
    `POST /v1/consent`.
  - `POST /v1/consent` records only the email Auth holds now, read through the Auth admin client. A token whose email is not Auth's current one
    (a stale token) gets 401 `unauthorized` and records nothing; the client refreshes its
    session.
  - The export and the deletion match `consent_audit` rows inside the account's windows only
    (`app.db.consent_audit`): rows written under an old address are found and marked, rows a
    later holder of that address wrote are not.
  - Erasure is not gated on consent: `DELETE /v1/me` works without re-consent after an email
    change, and it still marks the rows of every window. The export needs the re-consent.
- **Tests**: `api/test_email_change.py` (`test_consent_records_the_subject_hash`,
  `test_after_an_email_change_the_gate_asks_for_consent_again`,
  `test_reconsent_after_an_email_change_restores_access`,
  `test_export_finds_consent_rows_under_the_old_address`,
  `test_delete_marks_consent_rows_under_the_old_address`,
  `test_an_account_with_no_history_must_consent_and_consenting_records_its_hash`,
  `test_a_later_holder_of_an_old_address_keeps_its_own_consent_rows`,
  `test_a_stale_token_cannot_consent`), `db/test_subject_hashes.py`
  (`test_recording_opens_one_window_and_again_changes_nothing`,
  `test_a_new_address_closes_the_accounts_other_window_where_its_own_opens`,
  `test_recording_an_address_closes_every_other_accounts_window_for_it`,
  `test_an_address_held_again_opens_a_new_window`),
  `api/test_me_delete.py::test_delete_without_current_consent_is_allowed`,
  `supabase/tests/013_account_subject_hashes_test.sql`.
- **Residual**
  - **Time-of-check gap.** The Auth read of the current email and the consent transaction are
    two steps; an email change between them records the address Auth held a moment earlier.
    The next request's gate check then asks for consent again.
  - **HMAC key rotation.** Recording a hash closes another account's window only for the hash
    under the same key: another account's open window on the same address under an older key's
    hash stays open until that account records again.
  - **Retiring an HMAC key** (removing its kid from `CONSENT_HMAC_KEYS`) forces re-consent for
    every account that has not consented since the rotation, and makes the `consent_audit` rows
    hashed under it unfindable. The breach runbook (3.4) keeps old kids.
  - Some events hash the token's email (section 2.11 residuals).

### 2.13 The maintenance jobs, the jobs role and the deletion ledger (M2c-2)

`fsa-jobs` (`app.jobs`) is a CLI the owner schedules on a host with the jobs' env file
(`api/.env.jobs`); it is never reachable from a client. `app.jobs` never imports `app.api`,
`fastapi` or `starlette` (`repo/test_layering.py`). Operating guide: `docs/ops/jobs-runbook.md`.

- **Controls: the database role**
  - `fsa_jobs` is a NOLOGIN group role, a member of `fsa_api`, so it inherits exactly the API's
    table grants and policies. Each environment creates its own login in it (locally
    `fsa_jobs_local`, `supabase/seed.sql`). The API's login stays in `fsa_api` only.
  - The two audit purge functions, `public.purge_security_events` and
    `public.purge_consent_audit`, are SECURITY DEFINER (owned by `postgres`, empty
    `search_path`) and executable by `fsa_jobs` only. The ages (1 year; 3 years after
    `greatest(granted_at, withdrawn_at, account_deleted_at)`) are fixed inside them and
    measured from `least(p_now, now())`, so a caller can only keep more, never purge younger
    rows.
  - `security_events` is append-only for `fsa_api` (DELETE and UPDATE revoked). The
    `consent_audit` trigger lets a DELETE through only as the function's owner and only for a
    row 3 years past its last event; a direct DELETE by `fsa_api` or `fsa_jobs` is refused. The
    gate is never a GUC, which `fsa_api` could set.
  - `security_events.details` is nullable, and a CHECK allows only a JSON object of at most
    2048 bytes. It holds the counts and ids of a job event: `job_run` (`{"command", "counts"}`),
    `feedback_resolved` (`{"feedback_id"}`), `merchant_name_cleared` (`{"merchant_id",
    "old_name"}`; a restaurant's name, not personal data). Never an email, a user's name, item
    text or a feedback note.
- **Controls: the run rules (`app.jobs.runner`)**
  - One run per command at a time: `pg_try_advisory_lock(hashtext('fsa-jobs:<command>'))`; a
    second run exits 0 `already_running`.
  - Each item in its own short READ COMMITTED transaction; no pooled connection is held across
    a Storage, Auth or sandbox call. A failed item is counted and the run goes on (exit 1).
  - A missing grant (`InsufficientPrivilege`) ends the run as `config_error` (exit 2); errors
    are logged by class and SQLSTATE, never by message. One JSON summary line on stdout.
  - A run that changed data writes one `job_run` event, also when it then failed.
  - `--dry-run` on every command; every job has a boundary test on a frozen clock, an
    idempotency test and a dry-run test.
- **Controls per job, with the test that pins each**

  | Job | Control | Tests |
  |---|---|---|
  | `reset-stuck` | One `UPDATE` with the claim predicate the upload's re-claim uses (`STALE_CLAIM` in `app.db.claims`), never a select then an update; a late attempt gets `ClaimLost` | `jobs/test_reset_stuck.py` (`test_reset_stuck_resets_only_rows_past_the_stale_threshold`, `test_a_late_attempt_after_reset_gets_claim_lost`) |
  | `sweep-orphans` | Deletes a blob only when no `invoices.storage_path` names it and it is older than `stale_processing_seconds`, aged from the later of its attempt time and Storage's `created_at`; a name of another shape is never deleted | `jobs/test_sweep_orphans.py` (`test_sweep_spares_a_blob_of_an_upload_stalled_after_put`, `test_sweep_keeps_a_named_blob_whatever_its_age`, `test_sweep_never_deletes_a_name_of_unknown_shape`, `test_sweep_keeps_a_fresh_blob_whose_attempt_time_is_far_in_the_past`, `test_an_object_of_unknown_age_is_kept`) |
  | `purge-pdfs` | `public.pdf_held_until` is the only held rule; re-checked under `lock_live_profile`; the row is marked before the blob is deleted; a tombstoned account is skipped | `jobs/test_purge_pdfs.py` (`test_purge_pdfs_boundary`, `test_an_open_pin_keeps_the_pdf_until_the_60_day_cap`, `test_a_pin_made_while_the_job_waits_on_the_lock_keeps_the_pdf`, `test_storage_failure_keeps_the_row_deleted_and_the_sweep_takes_the_blob`, `test_purge_pdfs_skips_a_tombstoned_profile`) |
  | `purge-failed` | Deletes only `failed` rows older than 90 days (their feedback by the cascade) | `jobs/test_purges.py` (`test_purge_failed_boundary`, `test_purge_failed_never_touches_parsed_or_processing_rows`) |
  | `purge-security-events`, `purge-consent-audit` | Only through the `fsa_jobs`-only functions; under the API's login the run exits 2 and deletes nothing | `jobs/test_purges.py` (`test_purge_security_events_boundary`, `test_purge_consent_audit_boundary`, `test_purge_with_the_api_login_exits_2_and_deletes_nothing`), `supabase/tests/010_retention_purges_test.sql`, `011_consent_audit_purge_test.sql` |
  | `finish-deletions` | Re-runs the idempotent deletion steps for profiles tombstoned more than 1 hour ago, with the email Auth holds now; writes the ledger entry; a gone Auth user counts as done | `jobs/test_finish_deletions.py` (`test_finish_deletions_finishes_after_a_fault_at_each_step`, `test_finish_deletions_leaves_a_deletion_younger_than_an_hour`, `test_finish_deletions_removes_a_dek_recreated_after_the_shred`) |
  | `replay-deletions` | Deletes again every account the ledger names whose Auth user is back; never extends an entry's retention | `jobs/test_replay_deletions.py` (`test_replay_deletes_an_account_a_restore_brought_back`, `test_replay_counts_a_still_deleted_account_as_already_gone`) |
  | `purge-deletion-ledger` | Removes entries older than `backup_window_days` + 30 days; an entry it cannot age is kept and counted failed | `jobs/test_replay_deletions.py` (`test_purge_deletion_ledger_boundary`, `test_the_ledger_retention_is_the_backup_window_plus_30_days`, `test_purge_counts_an_unreadable_entry_failed_and_goes_on`) |
  | `reparse` | Never touches a corrected order; never takes a worse-ranked parse; the source changes only for a strictly better rank; re-checks the order under its locks | `jobs/test_reparse.py` (`test_reparse_never_touches_a_corrected_order`, `test_reparse_skips_an_order_the_new_parse_ranks_worse`, `test_reparse_never_moves_an_invoice_to_another_order`, `test_reparse_rechecks_the_order_under_its_locks`, `test_an_equal_peer_never_takes_over_a_source_that_cannot_be_reparsed`) |
  | `rewrap-keys` | Re-wraps under the active kid, row locked, one transaction per row; the DEK and `dek_id` never change, so blobs still open; a dry run counts exactly what a run would | `jobs/test_rewrap_keys.py` (`test_rewrap_moves_every_key_to_the_active_kid_and_blobs_still_open`, `test_a_key_whose_kid_is_missing_from_settings_counts_failed_and_exits_1`, `test_a_dry_run_counts_a_key_whose_kid_is_missing_as_failed_and_exits_1`) |
  | `resolve-feedback` | Owner tool; audited `feedback_resolved` in the same transaction; writes no `job_run` | `jobs/test_owner_tools.py` (`test_resolve_feedback_releases_the_pin_for_purge_pdfs`, `test_the_owner_tools_never_write_a_job_run`), `supabase/tests/014_feedback_resolved_at_test.sql` |
  | `clear-merchant-name` | Owner tool; takes `FOR NO KEY UPDATE` on the merchant row (the publish lock), clears the name and its reports; audited `merchant_name_cleared` | `jobs/test_owner_tools.py` (`test_clear_merchant_name_lets_two_new_reports_publish_again`, `test_clear_merchant_name_waits_on_a_concurrent_publish`) |
  | `inactivity-report` | Read only; ids only with `--ids`, inside the one summary line | `jobs/test_owner_tools.py::test_inactivity_report_counts_only_accounts_idle_three_years` |
  | Every command | Exits 0 while its lock is held; logs no personal data | `jobs/test_every_command.py` (`test_every_command_exits_0_while_its_lock_is_held`, `test_every_command_logs_no_personal_data`) |

- **Controls: the deletion ledger** (spec 6.13, `app.storage.ledger`)
  - A database restore rewinds every table, so the record of a deletion must live where a
    restore cannot reach it. Hosted, it is a bucket in the vault, a second Supabase project; a
    hosted API or job does not start without it. The API signs in there as a user who can only
    add entries, never read or remove one (`supabase/hosted/vault.sql`). Locally it is the
    private Storage bucket `deletion-ledger`. Either holds one object `{user_id}` per deleted
    account, body `{"deleted_at": ...}` only (no email, no hash).
  - `DELETE /v1/me` and `finish-deletions` write it right after the tombstone commits. A failed
    put fails the step (500), and the retry or `finish-deletions` writes it.
  - Put-if-absent: the first deletion time stays, so a retry or a replay's new tombstone never
    extends its retention.
  - After a restore, `replay-deletions` is mandatory (breach runbook, section 5).
  - **Operator rule:** never delete an Auth user, a profile or a Storage prefix by hand; use
    `DELETE /v1/me` or `finish-deletions`. A hand-made delete writes no ledger entry, so a
    failed or skipped ledger put is never retried and a restore brings the account back
    unseen.
- **Controls: master-key rotation** (`rewrap-keys`)
  - The old master key may be removed only when every API instance runs with the new active
    kid **and** a later `rewrap-keys --dry-run` shows `would_rewrap` 0 and `failed` 0. A key
    created under the old kid during a run, or behind its cursor, is not visited by that run.
- **Tests (the role, the ledger and the details)**: `supabase/tests/009_jobs_role_test.sql`
  (the role, its membership, the `security_events` revoke, the `details` CHECK),
  `001_grants_test.sql`, `012_deletion_ledger_test.sql` (the bucket is private, no client
  policy), `db/test_security_events.py::test_record_security_event_stores_details`,
  `db/test_vault_rules.py`, `storage/test_vault.py`, `storage/test_ledger.py` (
  `test_ledger_body_holds_the_deletion_time_only`,
  `test_ledger_record_is_idempotent`, `test_an_entry_named_otherwise_is_refused_before_any_request`),
  `api/test_me_delete.py` (`test_delete_me_writes_a_ledger_entry`,
  `test_a_ledger_put_failure_answers_500_and_the_retry_writes_it`), `jobs/test_runner.py`
  (`test_a_second_run_while_the_lock_is_held_exits_0_already_running`,
  `test_an_insufficient_privilege_error_exits_2_naming_only_the_class`,
  `test_a_run_that_changed_data_writes_one_job_run_event`, `test_a_dry_run_writes_no_job_run_event`,
  `test_a_failing_audit_write_never_replaces_the_works_error`).
- **Residual**
  - **The restore was rehearsed on a local stack only.** The vault's rules and the sign-in
    were checked on the real vault on 2026-12-28, and a real backup was restored and its deletions
    replayed (breach runbook, section 5). A restore into a new hosted project has not been tried.
  - **A false ledger entry.** Whoever has the API's vault user can add an entry for an account that
    was not deleted. After a restore, `replay-deletions` would delete that account: the runbook has
    the ledger compared with the `account_deleted` events first. It can also change that user's own
    password and so lock the API out; the daily `finish-deletions`, with a user of its own, finishes
    the deletions that fail meanwhile.
  - **A compromised jobs host** holds the keys, the service-role key and a login that can purge
    events older than 1 year and `consent_audit` rows past 3 years (section 2.10).
  - **Inactivity.** `inactivity-report` only counts; the 48-hour warning email and the deletion
    after 3 years of inactivity come at SP7 (nobody can reach 3 years before then), so the notice's inactivity row is not enforced yet.

### 2.14 The phone: a lost phone, a shared phone, another app (M3)

The app holds a copy of what the user sees. The threats are somebody else with the phone, the
next user of the same phone, another app on it, and a request that goes out for the wrong user.
All app data is in the app's own storage, which Android keeps from other apps.

- **Controls**
  - **Session at rest.** The Supabase session is encrypted with AES-256 (CTR, a fresh IV for
    every write); the key is in SecureStore (Android Keystore) and is deleted with the session.
    A blob that cannot be read counts as no session.
    `src/lib/sessionStore.test.ts` ("stores the session encrypted and the key in SecureStore",
    "the stored blob is not the plain JSON", "removes both the blob and its key"),
    `src/lib/supabase.test.ts` ("creates the client with the encrypted session store and no URL
    session").
  - **No backup, no move to a new phone.** `allowBackup` is false. From Android 12 on that does not
    stop a phone-to-phone transfer on every make, so `dataExtractionRules` leave every folder of the
    app out of both the cloud backup and the transfer: `app.config.test.ts` ("keeps the Android
    settings the foundation spec requires", "leaves everything out of the backup and of the move to
    a new phone").
  - **No answers on the disk.** React Native's HTTP client caches answers in `cache/http-cache`,
    which a sign-out does not clear. Every request to Supabase and to the API says
    `Cache-Control: no-store`, and the client (OkHttp) then stores no answer, an error included:
    `src/lib/supabase.test.ts` ("keeps every answer out of the HTTP cache on the disk, and the
    headers of the request"), `src/lib/api.test.ts` ("sends Authorization and X-App-Version on every
    request"). The export is downloaded by a client that has no cache.
  - **An opened PDF.** The copy has a random folder and a plain name, is given to one viewer as a
    read-only content URI, and is deleted at every start, every return to the app and every
    sign-out. Nothing is written once the screen is gone: `src/lib/pdfCache.test.ts` ("writes the
    PDF to cache, opens it through a content URI, and clearPdfCache deletes it", "never names the
    cached file after the original file name", "clears at once and on every return to the
    foreground, until stopped", "writes and opens nothing once the screen is gone or the app is in
    the background").
  - **Queued copies.** Each has a random name, belongs to one user, and is deleted once it is
    uploaded or cancelled, on sign-out, and after 24 hours: `src/lib/uploadQueue.test.ts`
    ("deletes each file's copy after done or cancel", "deletes the queue and its files on
    sign-out", "deletes what was abandoned for 24 hours", "keeps no original name in a path",
    "never uploads a file under another account").
  - **Whose files.** Picking and sharing take time, and the user can change meanwhile. The owner
    is taken before the first wait and checked before a file is kept:
    `src/lib/queueOwner.test.ts`, `src/lib/shareIntake.test.ts` ("the user changes while a share
    is being taken"), `src/features/upload/pickInvoices.test.ts`.
  - **The export file**, and the spreadsheet and the picture of a month. Private cache, a name without the user in it, deleted when it cannot be
    shared, when a new one replaces it, at the next start, on a return to the app after 10
    minutes, and at once when the user leaves: `src/features/settings/settings.test.ts`
    ("exportMyData", "keepSharedFilesClear"),
    `src/features/account/ordersFile.test.ts`. The spreadsheet writes a name that starts like a
    formula as text, so that an invoice cannot run one: `src/features/account/spreadsheet.test.ts`.
  - **Share intake.** Any app can send the app a file. Only `application/pdf` and
    `application/octet-stream` are accepted, the content must start with `%PDF-`, at most 5 MB is
    kept, and the parser's sandbox (section 2.3) still has the last word; the share's own copies
    are cleared whatever happens: `app.config.test.ts` ("receives shared PDFs, one or many, and
    nothing else"), `src/lib/shareIntake.test.ts` ("rejects a shared file without the %PDF- magic
    and deletes its cache copy", "clears the cache after a copy that failed").
  - **Shared-file fingerprints.** Android can hand over an old share again. The SHA-256 of the
    last 500 shared files stays on the phone, also after a sign-out, so that an old share never
    goes to the next user. No name and no content is kept. The list of files that did not fit
    holds an account id and is deleted on sign-out: `src/lib/shareIntake.test.ts` ("when Android
    hands it over again after a restart, and says so", "remembers hashes and nothing else, and not
    without end", "leaves no user id on the phone after a sign-out, also during a share").
  - **App lock (0.2, off until the user turns it on).** The fingerprint, face or PIN of the phone,
    asked for by Android at every start and after a minute away; the app never sees it. Turning it
    on or off asks too. While it is on, `FLAG_SECURE` keeps the app out of screenshots and out of
    the list of open apps: `src/features/lock/lockedApp.test.tsx`,
    `src/features/account/phoneSettingsRoutes.test.tsx` ("locks the app when it is opened,
    whatever it is opened on", "stays locked when the settings cannot be read, and never
    writes over them").
  - **The weekly reminder** is made on the phone, says nothing about orders, and stops when the
    user leaves. The permission to receive messages from a server is taken out of the app:
    `src/lib/reminder.test.ts`, `app.config.test.ts` ("does not ask for what its libraries would
    add and it has no use for").
  - **The next user.** Leaving, in any of its ways, removes cached rows, the pending consent, the
    PDF and export copies, and the chosen Google account: `src/features/auth/authGate.test.tsx`
    ("nothing of the last user stays on the phone", with "%s deletes the opened PDF and the export
    file" for a sign-out, a session that ends and a change of user),
    `src/features/auth/googleButton.test.tsx`,
    `src/features/settings/settingsScreen.test.tsx` ("after account delete the session, the queue,
    the pending consent and the caches are wiped and the app shows Welcome").
  - **Requests for the right user.** A request that is sent again after a 401, 403 or 426 goes out
    only for the user who made it: `src/lib/api.test.ts` ("a 401 that comes after %s is not sent
    again" and its neighbours). An account delete is never sent as another user:
    `src/features/settings/settings.test.ts` ("is never sent as another user").
  - **Rights without the app.** Whoever is kept out, by a consent not given or an app too old, can
    still read the notice, sign out and delete the account:
    `src/features/settings/settingsScreen.test.tsx` ("the update screen"),
    `api/tests/api/test_app.py` (`test_every_route_but_the_account_deletion_needs_app_version`).
    A screen that fails to render keeps Settings in reach:
    `src/features/errors/errorScreens.test.tsx` ("leads to Settings, so export and account delete
    stay in reach").
  - **No logs.** The app sends no analytics and no crash reports, and ESLint refuses `console` in
    `src/`: `src/lib/analytics.test.ts` ("sends nothing in M3: no fetch, no return value"),
    `eslint.config.js` (`no-console`, run by the gate). An error screen shows the API's request ID
    and nothing of the request.
  - **Shared text is plain text.** Restaurant and dish names are drawn by React Native `Text`,
    which runs no markup, so a hostile merchant name (section 2.4) is only a wrong name.
- **Residual**
  - **An unlocked phone** shows everything the user sees: the app lock is off until the user turns it on, and it guards the screen, not the account:
    whoever knows the password still signs in elsewhere, and a phone without a lock of its own opens it. Deleting the
    account needs a sign-in from the last 5 minutes (section 2.11).
  - **React Native logs a render error itself**, message included, to the phone's own log, before our
    error screen shows. Other apps cannot read that log; someone with the phone unlocked and USB
    debugging on can. Our own error messages hold no name or address.
  - **A rooted or compromised phone** can read the app's storage and use its Keystore keys.
  - **AES-CTR has no authentication**: someone who can already write to the app's storage could
    change the stored session unnoticed. The server checks every token, so a changed one is
    refused.
  - **Files handed to other apps** (an opened PDF, a shared export) are theirs once they copy them.
  - **Queued PDFs are not encrypted by the app** while they wait (24 hours at most); they rely on
    the sandbox and the phone's own storage encryption.
  - **A public scheme.** Another app can open `spendish://` links. They only open screens: no link
    carries a session or changes data.
  - Seen in tests only so far, not on a phone: share intake, an opened PDF in a viewer, export,
    account delete and the wipe; that `cache/http-cache` holds no order rows, and that the built
    manifest names the transfer rules. Task 12 part B checks them.
  - **A move to an iPhone** (Android 16 QPR2 and later) has rules of its own, which need the ids of
    an iOS app. There is none yet, so none are set; they come with the iOS app.

### 2.15 The hosted setup (M4a to M4c: built, not deployed yet)

What is built for the hosted environments. The tests below ran against fakes and local
containers; "M4b" marks what is checked once the real project exists.

- **Controls**
  - **A hosted process refuses weak settings.** With `DEPLOYMENT=hosted`, which the image sets,
    the API and the jobs do not start without `https` to Supabase, `sslmode=verify-full` to the
    database, a vault that is another project than the main one and one parse at a time, or with
    the API docs on:
    `config/test_settings.py`. `fsa-backup` asks for the verified connection too.
  - **The image** (`api/Dockerfile`): base images pinned by digest, only the code and its lockfile
    in the build, a plain user (id 10001), and no shell left in front of the server, so no other
    process holds the secrets: `repo/test_image.py`, and `scripts/check-image`, which CI runs.
  - **The PDF worker** cannot open a socket, start a program or read another process:
    section 2.3.
  - **Refused tokens** are limited per client address before anything is written: section 2.1.
  - **The vault** (a second Supabase project) holds the ledger and the backups. The programs get no
    key that skips its rules: each signs in as a user of its own. The API adds ledger entries, the
    jobs keep the ledger and remove old backups, the backup adds backups. The rules, not the
    programs, decide that a backup is old enough: `db/test_vault_rules.py`.
  - **The job server** (`fsa-jobs-server`) is the one public way to start a job. A call is signed
    for one group and is good for 5 minutes; a group runs once in 30 minutes, one at a time. The
    server holds no login and no key of the app, logs nothing of a call, and reports an exit code
    only: `jobs/test_server.py`. The call waits for a moment in a table that every database login
    can read, so it holds a signature and never the key: `db/test_schedules.py`.
  - **Open sign-up, 100 accounts.** Auth asks `limit_new_accounts` before it makes an account; only
    accounts with a proven email count, so nobody fills the places with addresses that are not
    theirs. No role of the API or of the app may call it: `016_account_limit_test.sql`.
  - **Passwords** come on top of the email code, which always works too. Supabase Auth keeps only a
    hash. A new one ends every other session, a session opened by a password cannot change it
    without it, and one set before the address was proven is dropped: `api/test_accounts.py`. The
    app sets one only in a session just opened by a code, and never keeps it.
  - **Backups.** `fsa-backup` dumps `public`, `auth` and the migration history as `fsa_backup`, a
    role that reads everything and changes nothing (`015_backup_role_test.sql`). The dump is
    sealed (AES-256-GCM, a key of its own, bound to the object's name) before it leaves the
    process, and is never written to disk. The password is not among `pg_dump`'s arguments, and
    nothing secret is printed: `jobs/test_backup.py`. Its user may add backups but
    neither read nor delete them, and they go after 7 days (the vault, above).
  - **The app** accepts only `https` addresses in a release build: `src/lib/config.test.ts`.
  - **The testers' APK** is signed in a job that runs none of the app's packages and that the owner
    approves; the job that builds it cannot read the key. `scripts/sign-apk` signs only
    `app.spendish` in the expected version, not debuggable, and checks that the key is the pinned
    one. Artifacts of a public repository are public, so each APK, which holds the testers' link,
    is sealed with a passphrase before it is uploaded: `repo/test_android_release.py`.
- **Residual**
  - **The backup key.** Whoever has it and a backup reads every order, email and sign-in record.
    It is separate from the app's keys; the owner keeps a copy outside the cloud accounts, since
    without it no backup opens.
  - **The backup login** reads the whole database. It exists only in the backup job's settings.
  - **Invoice PDFs are not backed up.** Losing the whole project loses the held PDFs (30 days at
    most); the orders are in the database.
  - **An opened backup is plain data** on the computer that restores it: delete it afterwards
    (breach runbook, section 5).
  - **"No account uses this email"** at logging in tells whoever asks whether an address has an
    account. Accepted: without it somebody with a typing mistake waits for a code that never comes.
    The sign-in service limits how often one can ask.
  - **The limit can be overshot.** It is checked when an account is made, not when its email is
    proven, so accounts made before it was reached may be proven after. It protects the free plans,
    not data; the owner can turn sign-ups off at any time.
  - **A stolen session opened by a code** can set a new password within 24 hours of that sign-in
    (Supabase's idea of a recent one). The owner of the address gets the account back with a code,
    and a new password then ends the thief's session.
  - **Accounts whose email was never proven** stay in Auth until they are removed by hand
    (`docs/M2-backlog.md`). They hold an address and nothing else.
  - **Free hosting.** Render handles invoices in Singapore and holds the keys in its settings. Its
    free services sleep, share 750 hours a month and may stop until the next month.
  - **The signing key.** Whoever has it and its password can sign an update that replaces the app on a
    tester's phone and reads its data. Lost, no update can ever be signed. The owner keeps two copies
    apart from the password (release runbook, section 1.1).
  - **The build** runs the code of hundreds of npm and Gradle packages, pinned by lockfiles only for
    npm. What they put into the APK gets signed; the owner's test before each release is the check.
  - **The update link** opens the owner's shared folder. Android refuses another key's update of an
    installed app, but not a first install from a folder somebody took over.
  - **The owner's accounts** (Supabase, Render, GitHub, Gmail, the folder with the APK) each open a large part of all this:
    2-step verification on every one.
  - **No limit at the network's edge** (SP7): the instance cap, the per-user limits and the limit
    on refused tokens apply until then.

### 2.16 Orders by email (built, switched off until it is set up on the live service)

Anybody can send an email to anybody, so nothing in one is believed before its signature is.

| Threat | Control | Test |
|---|---|---|
| Somebody else calls the webhook | The service's secret `Authorization` header, compared in constant time; without the setting the route answers 404 | `test_only_the_service_may_send`, `test_without_the_service_nothing_is_offered` |
| A forged order email | DKIM of `swiggy.in` or `toingit.com` over the whole body, `From`, `Subject`, `Date` and `Content-Type`; RSA with SHA-256; no `l=`; every header read later occurs once and is one line (a lone carriage return hid a page of its own in an unsigned header: found in the review of 2027-01-02); "From" belongs to the signing domain (`app.identity.mail_sender`) | `tests/identity/test_mail_sender.py`, `test_any_other_email_leaves_nothing` |
| Guessing an account's address | 128 random bits, stored only as SHA-256; a wrong one is a 404 | `test_an_address_that_is_nobodys_is_refused_for_good` |
| A leaked address | It can only bring emails the delivery apps signed; the user replaces or removes it, and at most 100 emails a day count | `test_an_old_address_and_a_removed_one_are_nobodys`, `test_over_the_days_limit_the_sender_tries_later` |
| A real order email of somebody else, sent on to a leaked address | **Accepted**: it is signed, so it becomes an order the user did not make. They can delete it and replace the address | none |
| A phishing link shown as "Confirm in Gmail" | Only from an email signed by `google.com` and sent by Gmail's forwarding address, only to `https://mail(-settings)?.google.com/mail/vf-`; checked in the API, by the database and again in the app; kept for a day | `test_any_other_email_leaves_nothing`, `never takes a link that leads elsewhere` |
| A crafted email | Read only in the sandbox worker, like a PDF; at most 1 MiB and 8 attached bills, each parsed as an upload | `tests/parsers/test_mail.py`, `test_an_email_over_the_limit_is_refused` |
| Personal data in logs, in the stored email or at the service | The log says only why an email was dropped; answers are empty; what is stored has no `To` and no header of the way here, and is sealed | `test_logs_and_answers_say_nothing_about_the_user`, `test_what_was_added_on_the_way_is_not_handed_on` |
| The same email sent again | The stored content is the same bytes, so it is the same file | `test_the_same_email_again_adds_nothing` |

**Accepted:** after a change of the sign-in email, orders by email keep coming to the same account
before the notice is accepted again under the new address; the app shows nothing until then.

The receiving service sees whole emails and could invent none that pass the signature check, but it
could read them: that is the owner's decision of 2027-01-02, and notice v3 says it. It says that it
neither stores the contents nor shares them with OpenAI at present (its answer of 2027-01-02).

## 3. Residual risks (summary)

| Risk | Where it is handled next |
|---|---|
| Master key and Supabase secret key on the API host | Two services with settings of their own (M4b); later a KMS and a narrower Storage credential |
| P1 wrapped-name rule is a heuristic | More real samples (backlog m9); parser work in SP2/SP5 |
| The parser worker's isolation: built in M4a (Linux) | Works on Render (the trial of 2026-12-27: all isolation tests passed there) |
| Refused tokens: limited per client address since M4a, in memory and per instance | The address was checked behind Render's front end in the trial of 2026-12-27; edge limits at SP7 |
| R21 name squatting by two colluding accounts | Owner clears it with `fsa-jobs clear-merchant-name` (M2c-2, audited); one report can land just after a clear but cannot publish alone |
| Homoglyph and fabricated-GSTIN merchant names | Rendered as plain text (M3, section 2.14); revisit if abuse appears |
| No app lock: an unlocked phone shows the user's orders | Accepted for M3 (section 2.14); an optional lock is a product decision |
| Queued PDFs, an opened PDF and a fresh export are plain files in the app's storage | Accepted: short lives, Android's sandbox, no backup or transfer (section 2.14) |
| A stolen access token works until it expires (and can delete the account within 5 minutes of its sign-in) | Supabase token lifetime; `DELETE /v1/me` needs a recent `amr` sign-in |
| Order history in database backups: sealed since M4a (section 2.15). The backup key opens all of it | Kept apart from the app's keys; a real backup was restored on 2026-12-28 |
| No per-IP or per-network upload limit | SP7: edge rate limiting (needs a paid load balancer) |
| Blobs no row names (failed cleanups, earlier attempts, best-effort deletes after `DELETE /v1/orders` and `DELETE /v1/invoices`, `purge-pdfs` Storage failures) stay until swept | Hourly `sweep-orphans` (M2c-2), sparing in-flight uploads |
| Blob put after an account's prefix delete (unreadable; DEK shredded) | Hourly `sweep-orphans` (M2c-2) |
| A DEK re-created after the deletion's shred lives until step 5 | Step 5's cascade, or the daily `finish-deletions` (M2c-2) |
| An interrupted account deletion waits up to a day | The daily `finish-deletions` (M2c-2; tombstoned more than 1 hour ago) |
| Email change: time-of-check gap between the Auth read and the consent transaction; an HMAC rotation closes another account's window only for the same key's hash | Accepted (M2c-2, section 2.12) |
| Retiring an HMAC key forces re-consent for accounts not consented since the rotation | Keep old kids (breach runbook 3.4) |
| A compromised jobs host can purge audit rows past their retention age | A service of its own, reachable only by signed calls (section 2.15) |
| Inactivity deletion (3 years, 48-hour warning) is reported, not enforced | SP7 |
| Hosted Storage must support list-v2 (with `created_at`) for the prefix delete and the sweep | Deploy-time check (M4) |
| Ingest compares `uploaded_at` (set by the API host's clock) with the database's `clock_timestamp()`: clock skew beyond about the stale window (`STALE_PROCESSING_SECONDS`) makes every upload fail closed (500) | Deploy-time check (M4): the API host is NTP-synced with the database (backlog) |
| Shared merchants named only by a deleted user's orders stay | Accepted: shared reference data, not personal data |
