# Design: M2c-1 Data rights endpoints (Sub-project 1, milestone 2c, part 1)

Status: draft for owner approval, 2026-12-14.
Parent documents: `2026-12-06-foundation-zomato-parser-design.md` (foundation; 7.6 security, 7.7
privacy and data rights, 7.11 tests) and `2026-12-07-m2-backend-db-design.md` (M2 design; 7.1
M2c, 7.6 API conventions, 7.9 builder-check decisions). Where this document is silent, they rule.
Open items and hand-offs: `docs/M2-backlog.md`. Security record: `docs/security/threat-model.md`.

## 1. Intent and why

M2 design 7.1 defines M2c as "data rights and jobs". The owner split it (2026-12-14) into two
pull requests so each lands and is reviewed while it is still small:

- **M2c-1 (this document):** every endpoint a user needs to see, correct, export and erase their
  own data, plus the refactor the jobs will need.
- **M2c-2 (next):** the `fsa-jobs` commands (purge-pdfs, sweep-orphans, reset-stuck,
  purge-failed, reparse, rewrap-keys, resolve-feedback, R21 name clear, consent-audit purge,
  inactivity report) and the docs (breach runbook, privacy notice v1 draft, processors list).

Why it matters: the DPDP Act gives users the rights of access, correction and erasure, and its
main obligations apply from 13 May 2027. The app must offer "Export my data" and "Delete my
data" from day one (foundation goal 10), and Play requires an account-deletion path. Users only
trust an app with their order history if they can take it out and wipe it.

## 2. Goals

1. `GET /v1/me/export`: everything the user's account holds, as one JSON document, built from
   the database catalog so a new user table can never be silently left out.
2. `DELETE /v1/me`: tombstone, crypto-shred (the user's DEK), Storage prefix, every row, the auth
   user, and the `consent_audit` deletion record. Safe to retry at every step.
3. `PATCH /v1/orders/{id}`: a user's correction of their own order, audited per field in
   `order_corrections`, totals recomputed in the same transaction.
4. `POST /v1/feedback`: "Something's wrong" for one invoice, with an optional PDF pin.
5. `GET /v1/invoices/{id}/pdf`: the owner's own original PDF, decrypted and streamed, never after
   it expired or was deleted.
6. `DELETE /v1/orders/{id}` and `DELETE /v1/invoices/{id}`: erasure of one item (M2 design 7.9).
7. M6 layering: `Settings` moves to `app.config`, `pool_of` moves into `app.api`, so `app.db`,
   `app.crypto` and `app.storage` stop importing the HTTP package (the jobs need them in M2c-2).
8. The two Minor findings from the M2b final re-review (section 7.10).

## 3. Non-goals

- Any `fsa-jobs` command (M2c-2). Until then nothing removes orphan blobs, expired PDFs or old
  failed rows; no hosted data exists, so nothing is at risk.
- The privacy notice text, breach runbook and processors list (M2c-2).
- Email notifications of any kind (SMTP is M4).
- A web deletion page (M4 reuses `DELETE /v1/me`).
- Any app screen (M3).

## 4. Anti-goals (failure even if it works)

- An export that misses a table holding the user's data, or one that contains another user's
  data, a key, a wrapped DEK, a ciphertext or a hash a user cannot use.
- A deletion that leaves the user's rows, readable blobs or DEK behind, or that cannot be
  finished after a crash part-way.
- Any endpoint that lets user A read, change or delete user B's data (IDOR).
- A correction that feeds R21 merchant-name publishing.
- Decrypted PDF bytes or export contents in any log line.

## 5. Constraints

Everything in the parent documents still applies: error model and codes (M2 7.6), JWT
verification, consent gate, Postgres rate limits, `X-App-Version`, the redacting logger, no
mocks for Postgres, Auth or Storage, coverage floors (`app.api`, `app.db`, `app.crypto`,
`app.storage`, and from now `app.config`, at 90% branch), `scripts/check` green, signed
Conventional Commits, `/security-review` before merge, zero duplicated code.

The M2b upload protocol must stay intact (backlog "Upload protocol hand-offs"): every writer
that can race an upload takes the profile lock through `lock_live_profile` first.

## 6. Approaches considered

The owner handed the "how" to the builder; the calls below are the builder's and are marked.

**Deletion: synchronous in the request (chosen) vs. queued to a job.** Synchronous gives the user
an answer that means "done", needs no queue, and the data per user is small (an MVP user has
tens to hundreds of invoices). A queue would add a jobs dependency to M2c-1 and an "in
progress" state the app must show. Retry safety comes from ordering and idempotent steps, plus
a resumable endpoint (7.3). M2c-2 adds `finish-deletions` as a backstop for a deletion the
client never retried.

**Export: one JSON response (chosen) vs. an async file with a download link.** One response is
simplest and fits the data size; the 5/day rate limit bounds the cost. A file would need
Storage objects holding plaintext personal data, which the design avoids everywhere else.

**Recent sign-in: the `amr` claim (chosen) vs. `iat`.** M2 design 7.7 said `iat`. Probing the
local stack (2026-12-14) showed Supabase re-issues `iat` on every token refresh (every hour by
default), while `amr[].timestamp` keeps the time of the actual sign-in across refreshes. So `iat`
would let any session older than 5 minutes delete the account after a silent refresh. This
document replaces that rule (7.3).

**Rebuilding an order after its source invoice is deleted: from the next invoice's snapshot,
else its PDF (chosen) vs. always delete the whole order.** M2 design 7.9 already decided the
rebuild; the alternative is recorded only because it is simpler. The rebuild reuses the
parser's snapshot replay (M2 design 7.2) and the M2b ingest code, so it adds little new logic,
and M2c-2's `reparse` job reuses the same helper.

## 7. Design

### 7.1 Shared rules for every M2c-1 endpoint *(call)*

- Every endpoint needs a valid token, `X-App-Version`, and current consent, except
  `DELETE /v1/me`, which must also work for a user who withdrew consent or whose deletion was
  interrupted (7.3).
- Every read and write is scoped to the caller's `user_id` from the verified token. A row of
  another user is answered exactly like a missing row: 404 `not_found`. Never 403: it would
  confirm the ID exists.
- Every endpoint that writes takes `lock_live_profile` first, in a READ COMMITTED transaction,
  so it is ordered against uploads and deletions the same way ingest is.
- New rate-limit buckets: `export` 5 per day, `delete` 3 per hour (foundation 7.6);
  `pdf` 60 per hour, `correction` 60 per hour, `feedback` 30 per hour, `item_delete` 60 per
  hour *(call: generous for a human, a bound for a script)*.
- New `security_events`: `export_requested`, `account_deleted`, `order_deleted`,
  `invoice_deleted`, `pdf_viewed` *(call: PDF views are personal-document access, worth one row
  each)*. Each carries the subject hash, never an ID or a name.
- Response bodies are pydantic models with `extra="forbid"`; `api/openapi.json` is regenerated.

### 7.2 `GET /v1/me/export` *(call unless marked)*

- **Catalog-driven.** The export reads the catalog: every table in schema `public` with a
  `user_id` column, plus `profiles` (keyed by `id`). A committed registry maps each such table
  to how it is exported (`rows`, or `excluded` with a written reason). A test fails when a table
  exists in the catalog but not in the registry, so a new table is never silently skipped.
- **Content:** each included table as a list of row objects, ordered by `created_at`, inside
  one JSON document with `schema_version: 1` and `exported_at`. Money stays integer paise.
- **Never exported (excluded, with the reason in the registry):** `user_keys` (wrapped key
  material), `invoice_snapshots.ciphertext` (exported instead as the decrypted, redacted
  document, see below) and `rate_limits` (operational counters, no personal data).
  `invoices.sha256` is included: it lets the user match a file they hold.
- **Snapshots:** each stored snapshot is decrypted with the user's DEK and included as its JSON
  document under its invoice. It is already redacted (foundation 7.4).
- **Outside `public` user tables:**
  - `merchants` rows that the user's orders reference are included (shared table, but the user
    needs the name and GSTIN their orders point to).
  - `consent_audit` rows matching the user's subject hash are included (their own consent proof),
    but only this account's: rows not marked `account_deleted_at` and no older than the
    account's profile. `consent_audit` has no user ID and outlives its account, so an email
    used again by a later account has the same subject hash; without this bound the new
    account would see the former account's rows, and another user's data never appears (7.1).
  - `security_events` are not included: they hold no personal data beyond the subject hash, and
    exporting them would expose internal detection signals *(call)*.
  - The account email from `auth.users` is included as `account.email`.
- **PDFs:** listed (invoice ID, `pdf_expires_at`, `pdf_deleted_at`, whether a PDF is held), not
  embedded. The app fetches one through 7.6.
- **Headers:** `Cache-Control: no-store`, `Content-Disposition: attachment;
  filename="food-spend-export.json"`.
- **Audit:** `export_requested` security event; rate bucket `export`.
- **Reads** run under `as_user` (RLS) wherever RLS allows; the catalog query and the
  `consent_audit` lookup run as `fsa_api`, filtered by the user's ID or subject hash.

### 7.3 `DELETE /v1/me` *(call unless marked)*

**Recent sign-in.** The newest `amr[].timestamp` in the token must be within 5 minutes of the
server clock; otherwise 403 `reauth_required` (a new stable error code). This replaces M2 design
7.7's `iat` rule (section 6). A token without `amr` is refused the same way.

**Steps, in order.** Each step is idempotent, so the same request can be repeated after a
failure at any point:

1. **Tombstone.** Under `lock_live_profile`'s lock (taken without refusing a tombstone here),
   set `profiles.tombstoned_at` if it is null, and commit. From this commit on, every other
   endpoint and the upload claim refuse the user (401), and any in-flight ingest ends in
   recovery (M2b).
2. **Deletion record.** Set `consent_audit.account_deleted_at` on the user's rows, with
   `and account_deleted_at is null` in the `UPDATE` (backlog T9R retry-safe audit), and write the
   `account_deleted` security event once. This step needs the email (for the subject hash), so
   it runs before the auth user is deleted.
3. **Crypto-shred.** Delete the `user_keys` row. From here every sealed PDF and snapshot of the
   user, including any copy in a backup, is unreadable.
4. **Storage prefix.** List and delete every object under `{user_id}/`. A blob put by an upload
   that claimed before the tombstone and lands after this step is left to M2c-2's
   `sweep-orphans`; it is unreadable after step 3.
5. **Auth user.** Delete the user through the Auth admin API. The `on delete cascade` foreign
   keys remove every row in every user table. A 404 from Auth counts as done.
6. **Answer** 204.

**Resuming.** The `DELETE /v1/me` dependency accepts a tombstoned profile and a missing profile
(both mean "deletion started"), but still requires a valid token, the recent-sign-in check, and
the `delete` rate bucket. After step 5 the token is still a valid JWT until it expires, but
nothing remains; a repeat answers 204. Consent is not required: withdrawing consent means
deleting the account (foundation 7.7), so a user without current consent must still be able to
delete.

**Backstop.** M2c-2 adds `fsa-jobs finish-deletions`: it repeats steps 2 to 5 for every profile
tombstoned more than an hour ago. M2c-1 records this hand-off in the backlog.

**Shared names.** A user's `merchant_name_reports` rows are deleted by the cascade. A merchant
name already published (R21) stays: it is the restaurant's public trading name, printed for
every customer, not the user's personal data *(call)*.

### 7.4 `PATCH /v1/orders/{id}` (M2 design 7.9 rules) *(call unless marked)*

- **Body:** optional order fields (`ordered_at`, `merchant_name_raw`), a list of item changes
  keyed by item ID (`raw_name`, `variant_raw`, `quantity`, `unit_price`, `line_total`,
  `is_veg`) and a list of charge changes keyed by charge ID (`kind`, `amount`). Unknown keys
  are refused (422). Every item or charge ID must belong to this order, or the whole request is
  404 `not_found`. Adding or removing lines is not supported in v1 *(call: keeps the audit
  simple; a user who needs it deletes the invoice and uploads again)*.
- **Validation:** money is integer paise; `quantity` > 0 (numeric, as in the schema, so 0.5 kg
  stays valid); `line_total` ≥ 0; charge amounts
  follow the existing table checks (a discount is never positive). The parser's arithmetic rule
  does not bind (the user is the authority), but the database checks do.
- **Write:** one transaction: `lock_live_profile`, lock the order, compare each field, update it
  in place, write one `order_corrections` row per changed field (`field_path` such as
  `items.<id>.quantity`, old and new value as JSON), recompute the order's totals from the child
  rows with the shared SQL aggregate ingest uses. Unchanged fields write nothing; a request that
  changes nothing answers 200 with the order and writes no row.
- **Never** writes `merchant_name_reports` (backlog "Order corrections"; R21 stays fed only by
  parsed invoices). Pinned by a test.
- **Answer:** 200 with the corrected order (items and charges).
- An order with any correction is skipped by M2c-2's `reparse`, and ingest never replaces its
  children: a later, better-ranked invoice of the same order still attaches to the order, but
  the source (the invoice the children name) and the items and charges stay as the user
  corrected them
  *(call: corrections are never overwritten, M2 design 7.9)*. This changes ingest's "adopt"
  step by one condition, pinned by a test.

### 7.5 `POST /v1/feedback` *(call unless marked)*

- **Body:** `invoice_id`, optional `field_path` (≤ 200 chars), optional `note` (≤ 2000 chars,
  matching the table check), `pin_pdf` (default false).
- **Pin rules (M2 design 7.9):** a PDF can be pinned only when the invoice is `parsed` or
  `needs_review` and its PDF is still held (`pdf_deleted_at` null and `pdf_expires_at` in the
  future); otherwise 409 `pdf_not_available`, a new error code, and no feedback row is written.
  A failed invoice gets the same 409 (the app asks the user to try again).
- **Pin timestamp (backlog T8R pin time), per feedback row:** a forward migration adds
  `parse_feedback.pinned_at timestamptz` and drops the unused `invoices.pinned_for_feedback`
  boolean, so the fact is stored once. An invoice's PDF is pinned while at least one of its
  feedback rows is `open` with `pinned_at` within the last 60 days; resolving that feedback, or
  60 days passing, releases it. A new pin on an invoice that already has an open pin takes the
  earliest open pin's `pinned_at`, so the 60-day cap cannot be extended *(call)*. M2c-2's
  `purge-pdfs` enforces it.
- **Answer:** 201 with the feedback ID and status `open`.

### 7.6 `GET /v1/invoices/{id}/pdf` *(call unless marked)*

- Owner only: the row is read with the caller's `user_id`; another user's ID is 404.
- 404 `not_found` when the invoice has no PDF (failed, deleted or expired: `storage_path` null,
  `pdf_deleted_at` set, or `pdf_expires_at` in the past). The response never says which.
- Reads the sealed blob, opens it with the user's DEK and the `pdf|` AAD, and returns the bytes
  with `Content-Type: application/pdf`, `Cache-Control: no-store`, `Content-Disposition:
  attachment; filename="invoice.pdf"` (never the original file name, which is not stored).
- "Short-lived" (M2 design 7.1) means the response itself: no signed URL is ever issued, since
  the stored object is ciphertext and the DEK never leaves the API.
- A blob that fails to open (wrong key, corrupted) is a 500 with the error class logged only.
- Audit: `pdf_viewed`; rate bucket `pdf`.

### 7.7 `DELETE /v1/orders/{id}` *(call unless marked)*

- One transaction: `lock_live_profile`, lock the order, collect its invoices' `storage_path`s,
  delete the order (children, invoices and snapshots go by cascade; the source-invoice foreign
  keys are satisfied because the children go with the order), write `order_deleted`. Commit.
- After commit, delete each collected blob, best effort; a failure is logged (operation and
  status only) and left to `sweep-orphans`.
- An upload of the same order that commits later creates a new order: deletion is not a block
  list *(call: re-uploading is the user's own choice)*.
- Answer 204; another user's order or a missing one is 404.

### 7.8 `DELETE /v1/invoices/{id}` *(call unless marked)*

- One transaction: `lock_live_profile`, lock the invoice's order (if any), then:
  - **Not the source** (or no order): delete the invoice; its snapshot cascades.
  - **The source:** delete the order's children, delete the invoice, then pick the next source
    among the order's remaining invoices by the M2b ranking (combined over other kinds, parsed
    over needs_review, ties keep the earliest). Rebuild the children from that invoice's
    snapshot (replayed through the parser, M2 design 7.2) or, without a snapshot, from its PDF
    if still held (decrypted and parsed in the sandbox, outside the transaction, then a second
    transaction re-checks that the order and the chosen invoice are unchanged before writing).
    Recompute the totals. If no remaining invoice can be rebuilt, delete the order too.
  - **A corrected order** (any `order_corrections` row): the rebuild still happens, since the
    corrected lines belonged to the deleted invoice; the correction rows stay as the audit
    trail *(call)*.
- After commit, delete the removed invoice's blob, best effort, as in 7.7.
- Write `invoice_deleted` (and `order_deleted` if the order went too).
- **Duplicate upload race (backlog "Invoice delete vs duplicate"):** if a duplicate upload's
  claim found the row and the row is deleted before `_stored_result` reads it, the upload keeps
  today's answer, 409 `upload_in_progress` (a retry then uploads afresh), never 500. Pinned with
  the fault hook *(call)*.
- Answer 204, or 404 for a missing or foreign invoice. An invoice still `processing` answers
  409 `invoice_processing` *(call: deleting under a live upload would race its ingest; the user
  retries in a moment)*.
- **Shared helper:** the rebuild ("choose source, replay, write children, recompute totals") is
  one function in `app.db`, reused by M2c-2's `reparse`. It reuses ingest's existing child
  writer and totals aggregate; no logic is copied.

### 7.9 M6 settings layering *(call)*

- New package `app.config` holds `Settings`, `KEY_BYTES` and `key_bytes` (moved, not copied,
  from `app.api.settings`; `app.api.settings` is removed and every import updated).
- `pool_of` (which needs `fastapi.Request`) moves from `app.db.pool` to `app.api.dependencies`.
  Built: it lives in `app.api.state`, because `app.api.dependencies` imports `app.api.auth`,
  which needs `pool_of`, so that home would be an import cycle.
- A repo test pins the layering: no module under `app.db`, `app.crypto`, `app.storage` or
  `app.config` imports `app.api` or `fastapi`.
- Done first, as its own commit, so every later commit builds on the final layout.

### 7.10 M2b final re-review Minors *(call)*

- **m1:** the re-claim of a `failed` row requires `uploaded_at < now`, so two attempts can never
  share a claim token (and blob path), even with a repeated clock value. Frozen-clock test.
- **m2:** the failed-parse branch of the upload takes the profile lock through
  `lock_live_profile`, so a tombstone found there answers 401 like the other two paths.

### 7.11 Decisions from the builder check *(call)*

These settle the builder check of 2026-12-14 and override any earlier text in this document.

**`DELETE /v1/me` dependency chain.** The route has its own caller dependency: it verifies the
JWT and the recent sign-in exactly as `current_caller` does, but admits a tombstoned or missing
profile, and takes its own pooled connection. The `delete` rate bucket is taken only while the
auth user still exists (the `rate_limits` foreign key needs it). Once step 5 is done, a repeat
does no database write and answers 204.

**DEK re-created after step 3.** An upload that claimed before the tombstone can still create a
`user_keys` row after step 3 (`get_or_create_user_key` runs outside the profile lock). Step 5's
cascade, or the M2c-2 backstop, removes it. "No DEK left" is guaranteed after step 5, not after
step 3. The fault tests expect exactly this.

**Layering (7.9) moves more.** Besides `Settings`, `KEY_BYTES`, `key_bytes` and `pool_of`, the
refactor also moves:
- `Caller`, the verified-claims type that `as_user` needs;
- `normalise_email` and `subject_hash`.

These move into a new `app.identity` module with no FastAPI import, so `app.db` deletion code
and M2c-2 jobs can use them.

**Rebuild after deleting a source invoice: parse first, then one transaction.** When the next
source has no snapshot, the API first decides the candidate and parses its PDF outside any
transaction, under the upload admission gate and parse limiter. One transaction then:
- locks the profile and the order;
- re-checks that the order's invoices and the chosen candidate are unchanged;
- deletes the invoice and the old children, writes the new children and recomputes the totals.

So no intermediate state is ever committed and no repair job is needed. If the re-check fails
because a concurrent upload changed the order, the request repeats the choice once and then
answers 409 `invoice_processing`.

**"Corrected" is a column, not row existence.** A forward migration adds
`orders.corrected_at timestamptz`.
- `PATCH` sets it.
- Ingest's adopt step and M2c-2 `reparse` skip the order's children while it is set.
- Ingest's conflict check is skipped for a corrected order: the user is the authority, so a new
  parsed invoice keeps its own status.
- A rebuild after the corrected order's source invoice is deleted clears `corrected_at`. It also
  takes every field, order-level ones included, from the new source.

The user removed the invoice their corrections were made on. The `order_corrections` rows stay
as the audit history.

**When a PDF counts as held.** A PDF is held when:
- `storage_path` is set and `pdf_deleted_at` is null; and
- either `pdf_expires_at` is in the future, or the invoice is pinned by open feedback (7.5).

One SQL predicate defines this. `GET /v1/invoices/{id}/pdf`, the export's PDF list (which
reports the computed "held until" date) and the feedback pin check all use it, and M2c-2
`purge-pdfs` uses it too.

**`consent_audit` lookup.** Deletion step 2 and the export compute the user's subject hash under
every key in the HMAC keyring (`consent_hmac_keys`), not only the active one, and match any of
them. If a user changes their email, rows hashed from the old address are not found. The app
offers no email change. If M3 adds one, it must re-record consent under the new address. This
is recorded as a residual risk in the threat model.

### 7.12 New error codes *(call)*

`reauth_required` (403), `pdf_not_available` (409), `invoice_processing` (409). Added to
`ApiErrorCode` with fixed safe messages and listed per route in the OpenAPI document.

### 7.13 Tests (foundation 7.11, M2 design 7.8)

- **Catalog-driven deletion:** after `DELETE /v1/me`, every table in the export registry holds
  zero rows for the user, the Storage prefix is empty, `user_keys` has no row, the auth user is
  gone, and `consent_audit.account_deleted_at` is set. The same test runs the request twice, and
  once with a fault injected after each step followed by a retry.
- **Catalog-driven export:** contains every registry table marked `rows`, no excluded column, no
  other user's row, no key material, and decrypts every stored snapshot.
- **Recent sign-in:** tokens with an old `amr` timestamp, a fresh `iat` and an old `amr` (the
  refresh case), and no `amr` are all refused.
- **IDOR:** user A requests B's order, invoice, PDF and feedback target; every answer is 404 and
  nothing of B's changes.
- **Races:** deletion against an in-flight upload (stalled at each fault point); invoice delete
  against a duplicate upload; correction against an upload of the same order.
- **Source rebuild:** delete the source with a snapshot-holding next invoice, with only a
  PDF-holding one, and with none (order deleted).
- **Corrections:** per-field audit rows, totals recomputed, no-op request writes nothing, never
  writes `merchant_name_reports`.
- **Feedback pins:** pin allowed, refused for failed/expired/deleted, re-pin keeps `pinned_at`.
- **Log privacy:** the M2b capture test extends to every new endpoint: no PDF bytes, export
  content, email or names in any log line.

## 8. Backlog disposition

Closed by M2c-1: M6 settings layering, T8R pin time, T9R retry-safe audit (for `DELETE /v1/me`),
Invoice delete vs duplicate, Order corrections, `DELETE /v1/me` vs in-flight uploads (the
tombstone ordering), and the two re-review Minors.
Added for M2c-2: `finish-deletions` backstop (7.3); `purge-pdfs` honours `pinned_at` (7.5);
`reparse` reuses the rebuild helper and skips corrected orders (7.4, 7.8).

## 9. What the owner must do

Nothing before M2c-1 finishes.

## 10. Left to the builder

- Exact request and response field names beyond those fixed above, and the module layout
  (expected: `app/api/routers/me.py`, `orders.py`, `feedback.py`; `app/db/export.py`,
  `deletion.py`, `corrections.py`, `rebuild.py`).
- How the export registry is written (a Python mapping is expected), and the test-isolation
  mechanics.
- The order of commits after the M6 refactor.
