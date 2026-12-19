# M2c-2: Jobs and Privacy Docs — Design

Status: draft for owner approval (19 Dec 2026). Branch `feat/m2c2-jobs`, cut from `main` at the
M2c-1 merge (`9c344a5`).

Sources this design argues from:
- `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md` §7.6 (breach
  readiness), §7.7 (privacy, retention schedule, processors) and D2 (snapshot retention).
- `docs/superpowers/specs/2026-12-07-m2-backend-db-design.md` §7.1 (M2c scope) and §7.9 (re-parse,
  feedback pins, failed rows).
- `docs/superpowers/specs/2026-12-14-m2c1-data-rights-design.md` §1 (the M2c-2 list), §7.3
  (deletion backstop), §7.5 (pins) and §7.8 (rebuild).
- `docs/M2-backlog.md`: "M2c-2 hand-offs", "Upload protocol hand-offs", "T9R audit purge",
  "R21 name clear", "Consent notice hash" and "Re-parse and snapshots".
- `docs/security/threat-model.md` 2.11 (email change).

## 1. Intent

M2c-1 made each data right work at the moment a user asks for it. Some things it starts can only
be finished later, and some promises in the privacy notice are about time:
- a PDF is gone after 30 days;
- a failed row is gone after 90 days;
- an interrupted account deletion still finishes;
- an orphaned blob does not linger.

M2c-2 builds the jobs that keep those promises, the owner tools the notice relies on, and the
documents the notice itself is. After M2c-2, every row of the retention schedule (foundation
§7.7) has code that enforces it and a test that proves it. The notice can then be published at
staging (M4) without a single claim that the code does not back.

Why now: DPDP obligations are live from 13 May 2027. The jobs must exist before any real user
data sits in a hosted database. The notice hash is also a stand-in until this milestone
(backlog "Consent notice hash").

## 2. Goals

1. **`fsa-jobs`**, one CLI (typer, already a dependency) with these commands:

   | Command | Kind | What it enforces |
   |---|---|---|
   | `purge-pdfs` | scheduled | Original PDF: 30 days, longer only while a feedback pin holds it (60-day cap) |
   | `purge-failed` | scheduled | Failed-invoice rows: 90 days |
   | `purge-security-events` | scheduled | `security_events`: 1 year (DPDP Rule 6) |
   | `purge-consent-audit` | scheduled | `consent_audit`: 3 years after the row's last event |
   | `sweep-orphans` | scheduled | Blobs that no row names (upload leftovers, best-effort deletes that failed, puts after a prefix delete) |
   | `reset-stuck` | scheduled | Upload rows stuck in `processing` past the stale threshold |
   | `finish-deletions` | scheduled | Backstop: account deletions tombstoned over 1 hour ago and still unfinished |
   | `reparse` | owner, on a parser release | Re-parses older invoices with the current parser and never overwrites a correction |
   | `rewrap-keys` | owner, on master-key rotation | Re-wraps every DEK under the active master key |
   | `resolve-feedback <id>` | owner | Resolves a feedback row; its pin is then released |
   | `clear-merchant-name <merchant_id>` | owner | Clears a squatted published merchant name (R21), audited |
   | `inactivity-report` | owner | Lists accounts past 3 years of inactivity; report only until SMTP (M4) |
   | `replay-deletions` | owner, after a backup restore | Re-deletes accounts that a restore brought back, from the deletion ledger |
| `purge-deletion-ledger` | scheduled | Deletion-ledger entries: backup window plus 30 days |

2. **Email-change decision** (threat model 2.11), closed in code. See section 5.
3. **Documents:**
   - `docs/legal/privacy-notice-v1.md`, with its real version label and SHA-256 set in
     `.env.example`;
   - `docs/legal/processors.md`;
   - `docs/security/breach-runbook.md`;
   - `docs/ops/jobs-runbook.md`, giving each job's cadence, flags, exit codes and what to do on
     failure.
4. **Updates** to the threat model, the backlog, `PROGRESS.md` and `CLAUDE.md`. `PROGRESS.md`
   records **M2 complete**.

## 3. Non-goals

- **A scheduler.** Where and how the scheduled commands run (host cron, a platform scheduler, a
  CI schedule) depends on the API host chosen at M4. The runbook gives the cadence; M4 wires it.
- **Any email.** The inactivity warning email and breach notification emails need SMTP (M4).
- **Any `/v1` endpoint, or any client grant, for the owner tools.**
- **The Hindi notice.** It comes before the production launch, not now.
- **Swiggy or any new parser.** That is SP2.

## 4. Anti-goals

These would make M2c-2 a failure even if every test passed:
- **A job deletes something still promised to the user.** Examples: a PDF under an open pin, a
  blob an in-flight upload is about to name, or an order the user corrected being overwritten by
  `reparse`.
- **A job copies a rule that already exists.** The held predicate, the claim fence, the rebuild
  and the deletion steps each have exactly one implementation. A second copy drifts.
- **A job prints or logs personal data** (emails, names, item text, storage paths, keys).
- **The notice claims something the code does not do.**

## 5. Decisions

### 5.1 Shape: one `fsa-jobs` CLI over `app.db`, `app.storage` and `app.crypto` *(call)*

Considered:
- **(A) A typer CLI. Each command is a thin function over the existing packages.** The commands
  run on a host with the jobs' own database login. Chosen.
- **(B) In-database `pg_cron` plus SQL functions.** Rejected: SQL cannot reach Storage, the Auth
  admin API, or the HMAC and master keys (which live in the app's settings, never in the
  database), and four jobs need them.
- **(C) Admin HTTP endpoints called by a cron.** Rejected: they add an attack surface. The
  backlog's R21 row says owner paths are "never exposed to clients".

Layout:
- `api/src/app/jobs/` has one module per job and `cli.py` (the typer app). It is registered as
  `fsa-jobs = "app.jobs.cli:main"`.
- `app.jobs` imports `app.config`, `app.identity`, `app.db`, `app.storage`, `app.crypto` and
  `app.parsers`, **never `app.api`**. The layering test extends to it.
- Anything a job and a route both need moves down into those packages; for example, the
  held-PDF open moves from `app.api.held_pdf` into `app.db`/`app.crypto` if `reparse` needs it.
  No copies.

### 5.2 A separate database role for jobs *(call)*

The migration creates `fsa_jobs`, a NOLOGIN role that is a member of `fsa_api`, so it inherits
exactly the API's table grants. It is the only role that may:
- execute the `consent_audit` purge function (section 6.4);
- execute the security-events purge function (section 6.3).

Today `fsa_api` can still `delete` and `update` `security_events` (the blanket grant in
`20261208063248_rls_policies.sql`), and no API code does either. The same migration revokes
DELETE and UPDATE on `security_events` from `fsa_api`, so the table is append-only for the API.
pgTAP pins the revoke.

Each environment gets its own login role in `fsa_jobs`. The local `seed.sql` adds
`fsa_jobs_local`. The API's own login is a member of `fsa_api` only, so a compromised API host
cannot purge audit evidence. pgTAP pins both grants.

### 5.3 Settings: the API's `Settings`, with the jobs' own `DATABASE_URL` *(call)*

The jobs need the same keys and Supabase URLs as the API. They read the same `Settings` class
from an env file whose `DATABASE_URL` uses the jobs login; `api/.env.jobs.example` documents
this (alongside the existing `api/.env.example`). There is no second settings class.

### 5.4 Shared run rules *(call)*

Every command follows these rules:
- **Audit detail column.** A forward migration adds `security_events.details jsonb` (nullable,
  CHECK: a JSON object of at most 2 KB). It holds the counts and ids of the job events below,
  never personal data; the threat model and the notice say so.
- **One run at a time.** Each command takes a session advisory lock named after the command,
  with `pg_try_advisory_lock`. A second run that finds the lock held exits 0 and says the job is
  already running; a scheduler overlap is not an error.
- **Frozen-clock testable.** "Now" comes from one injectable clock, as in the API. Each job has a
  frozen-clock test of the boundary: one second before the cutoff is kept, one second after is
  removed.
- **Small transactions, per item.** A job selects candidates in bounded batches (default 500,
  `--batch-size`), then handles each item in its own short READ COMMITTED transaction. No pooled
  connection is held across a Storage or Auth call, the rule M2c-1 set.
  - A deterministic per-item failure is counted and the job moves on.
  - The run exits 1 if any item failed, 0 otherwise.
- **`--dry-run`** on every command that deletes or changes data. It reports what it would do and
  changes nothing.
- **Output.** One JSON summary line on stdout per run: the command, counts per outcome, and the
  duration. Logs use the API's redacting JSON logger and carry no email, name, item text, storage
  path or key; ids are UUIDs only.
- **Audited.** Each run that changes data writes one `security_events` row, `job_run`, with the
  command name and the counts.
- **Idempotent.** Running a command twice in a row changes nothing the second time. Every job
  has a test that pins this.

### 5.5 The email-change decision: re-consent on change, and remember every hash *(call; owner approves)*

The problem (threat model 2.11): Supabase Auth lets a signed-in client change its email even
though the app has no screen for it. Consent, export and deletion match `consent_audit` rows by
the hash of the email Auth holds now, so rows written under an old address are missed.

Considered:
- **(A) Block email change** with a trigger on `auth.users` that refuses an email update.
  - Cheap.
  - It touches Supabase's own schema.
  - A user who truly changes address must delete the account and lose their history.
  - It does not fix rows already written.
- **(B) Re-consent on change, and keep the account's hash history.** Chosen.
  - A new table `public.account_subject_hashes (user_id, subject_hash, hmac_key_id,
    first_seen_at)` records every hash an account has consented under. It has no client grant;
    the export includes it.
  - `POST /v1/consent` adds the current hash.
  - The consent gate (`require_consent`) also checks that the token email's hash, under any
    configured HMAC key, is in the account's list. If it is not, the answer is 403
    `consent_required`. The app then shows the notice again, and the new consent records the new
    address.
  - Export and deletion match `consent_audit` by **every** hash in the list, together with the
    current Auth email. This closes the residual: old rows are found.
  - There is no backfill. No hosted data exists yet, and a migration cannot compute an HMAC
    (the key lives in the app's settings, not in the database). A profile with an empty
    history, which can only be one created before this migration, is treated as follows:
    - The gate accepts it once.
    - In the same transaction, under `lock_live_profile`, the gate records the token email's
      current hash.
    - From then on the normal rule applies.
- **(C) Keep the residual.** Rejected: the notice promises erasure, and a known miss is not
  acceptable once real data exists.

The cost of (B): one more read in the consent gate (it already reads `profiles`), and a
re-consent prompt for a user who changed address. That prompt is honest: the consent record
must name the person.

## 6. Job details

Every job below obeys section 5.4. "Older than X" is measured from the database clock passed in
as `now`.

### 6.1 `purge-pdfs`

Purpose: delete each original PDF once the 30-day window is over and no open feedback pin holds
it (the 60-day cap applies).

Candidates are invoices with `storage_path is not null`, `pdf_deleted_at is null`, and
`public.pdf_held_until(...) is null` at `now`. The function returns NULL when the PDF is no
longer held. That function is the only held predicate; it is not reimplemented.

For each candidate:
1. Take `lock_live_profile`. A tombstoned profile is skipped; `finish-deletions` owns it.
2. Re-check `pdf_held_until` under the lock. A held read after a lock wait sees an old snapshot
   (M2c-1 Task 2 Minor 1).
3. Set `pdf_deleted_at` and, in the same `UPDATE`, set `storage_path` to null. Commit.
4. Delete the blob, using the path read under the lock. If the Storage delete fails, no row names
   the blob any more and the PDF route already refuses it, so `sweep-orphans` removes it later.

The snapshot stays (D2).

### 6.2 `purge-failed`

Purpose: remove failed-invoice rows after 90 days.

It deletes `invoices` rows with `status = 'failed'` and `uploaded_at < now - 90 days`, in one
statement per batch. A failed row never has a stored PDF (M2 §7.9), so no blob work is needed;
any stray blob is `sweep-orphans`' job.

### 6.3 `purge-security-events`

Purpose: keep `security_events` for 1 year only (DPDP Rule 6).

It deletes `security_events` rows older than 1 year through a SECURITY DEFINER function owned by
`postgres` and granted to `fsa_jobs` only. The age is fixed in the function, not passed in, so the
caller cannot shorten it. `fsa_api` has no DELETE on the table (section 5.2).

### 6.4 `purge-consent-audit`

Purpose: remove `consent_audit` rows 3 years after their last event (backlog T9R).

A forward migration does two things:
- `create or replace` the append-only trigger function, so that a DELETE is allowed only when:
  - `current_user` is the function owner, reached through a SECURITY DEFINER purge function
    owned by `postgres` and granted to `fsa_jobs` only; **and**
  - `greatest(granted_at, withdrawn_at, account_deleted_at) < now() - interval '3 years'`.
- Never use a GUC as the gate, because `fsa_api` could set it.

pgTAP pins all four ways this can go:
- the function deletes an old row;
- the function refuses a young row;
- a direct DELETE by `fsa_api` is still refused;
- `fsa_api` cannot execute the function.

### 6.5 `sweep-orphans`

Purpose: delete blobs that no invoice row names, without ever touching an upload still in
flight.

It lists the bucket with the list-v2 endpoint that `delete_user_prefix` already uses, through a
new `InvoiceStore.list_all` that shares that pagination code (no copy). An object is deleted
only when both hold:
- **No row names it.** No invoice row's `storage_path` equals the object's name.
- **It is old enough.** Its attempt timestamp (the last path segment,
  `YYYYMMDDTHHMMSSffffffZ`) is older than `stale_processing_seconds`. A name that does not parse
  falls back to the object's `created_at`.

Never use a shorter threshold. Between its put and its ingest commit, an in-flight upload's blob
is named by no row, and the age is the only thing that spares it.

Required test: sweep while an upload is stalled at the `after_put` fault point; the blob
survives. Further tests cover a blob left by a failed best-effort delete, a blob put after a
prefix delete, and an object name that does not fit the path shape (reported, never deleted
blindly).

### 6.6 `reset-stuck`

Purpose: unstick upload rows left in `processing` by a crashed or abandoned attempt.

It runs one `UPDATE ... SET status = 'failed', error_code = 'pdf_unprocessable' WHERE status =
'processing' AND uploaded_at <= now - stale_processing_seconds`. This is the same claim-token
predicate the re-claim uses, in one statement, never a select followed by an update. A late
attempt then gets `ClaimLost`.

The predicate is not copied. `_CLAIM_AGAIN` lives in `app.api.upload` today; its stale-claim
predicate moves down into `app.db`, and both the upload and this job use it. The blob is left to
`sweep-orphans`.

### 6.7 `finish-deletions`

Purpose: finish account deletions that were interrupted (M2c-1 spec §7.3).

For every profile with `tombstoned_at < now - 1 hour`, it runs `app.db.deletion.delete_account`
with the email Auth holds now, read through `user_email`; with no email, step 2 marks nothing.
Steps 2 to 5 are idempotent, so re-running is safe.

This also removes a DEK that an in-flight upload re-created after step 3. Auth users that are
already gone count as done.

### 6.8 `reparse [--order <id>]`

Purpose: bring invoices parsed by an older parser up to the current one, without ever
overwriting a user's correction.

**The unit of work is one order**, because `rebuild_order` re-derives the source and its peers
together. Candidates are orders with at least one invoice whose `parser_version` is not equal
to the current parser's version string. Equality, not semver: the current version is the only
one that counts.

For each candidate order, in one transaction under `lock_live_profile` and the order lock:
- **Skip** it when the order has `corrected_at` set, with reason `corrected`. Nothing about it
  changes.
- Re-parse every invoice of the order that has a source: the snapshot, or the held PDF while it
  exists. An invoice with neither is left as it is and counted `no_source`. The user is told
  this in the notice: re-parsing needs the PDF or a snapshot.
- **Skip** the whole order with reason `worse` when the best new parse ranks below the order's
  current source (`source_rank`). A parser regression then changes nothing.
- Otherwise:
  - write each re-parsed invoice's parse fields (`parser_version`, `status`,
    `review_reasons`, `confidence`, `layout_fingerprint`, `doc_kind`) through one new shared
    writer in `app.db`, which ingest also uses, so there is no second copy;
  - run `rebuild_order` with the chosen next source, reusing `app.db.rebuild`
    (`rebuild_candidates`, `replay_snapshot`, `rebuild_order`) and `app.db.order_children`.

Parsed or `needs_review` invoices with no order (`order_id` null) are reported as `no_order` and
left alone. Creating an order is ingest's job.

An order whose every invoice was re-parsed drops out of the candidate set. An order with a
`no_source` invoice stays a candidate, but each later run reports it and changes nothing, so the
job is still idempotent in what it writes.

Re-parsing from a held PDF also **stores the new snapshot**. This closes M2c-1 Task 6 M3. It
deletes the old snapshot before changing `snapshot_status`, as the backlog's "Re-parse and
snapshots" row requires.

Every skipped invoice is reported with its reason. Corrections are never overwritten.

### 6.9 `rewrap-keys`

Purpose: let the owner rotate the master key without breaking any encrypted data.

It re-wraps every `user_keys` row whose `master_key_id` is not `active_master_kid` under the active
master key. The row is locked, unwrapped under its own kid, wrapped under the active kid, and
the kid updated, in one transaction per row.

`dek_id` is unchanged, so no blob or snapshot AAD changes. Once it has run, the old master key
can be removed from the settings; the runbook gives the order of steps. The command is
idempotent.

### 6.10 `resolve-feedback <feedback_id>`

Purpose: let the owner close a feedback report and release its PDF pin.

It sets the feedback row's `status` to `resolved` and its new `resolved_at` column (forward
migration). The pin is then released, and the next
`purge-pdfs` run applies the normal rule.

It answers "not found" or "already resolved" without changing anything, and writes a
`feedback_resolved` security event.

### 6.11 `clear-merchant-name <merchant_id>`

Purpose: let the owner clear a merchant name that colluding accounts published (R21).

It locks the merchant row `FOR NO KEY UPDATE`, which is the lock `upsert_merchant` takes before
publishing, so the two cannot interleave. It then sets `name_raw` to null and clears that
merchant's name reports, so two users must report again. It writes a `merchant_name_cleared`
event with the merchant id and the old name. A restaurant name is not personal data.

### 6.12 `inactivity-report`

Purpose: show the owner which accounts have been inactive for 3 years.

It prints the count of accounts whose `profiles.last_active_at` is older than 3 years, and, with
`--ids`, their user ids. `last_active_at` already exists and is kept by ingest and consent;
M2c-2 also sets it on a correction and on feedback, so "activity" means anything the user did.

It deletes nothing. The 48-hour warning email and the deletion come at M4.

### 6.13 `replay-deletions` and the deletion ledger

Purpose: after a backup restore, delete again every account the restore brought back.

A database restore rewinds every table, `consent_audit` included. So the record of a deletion
must live **outside the database**. The foundation spec's "replayed from
`consent_audit.account_deleted_at`" cannot work, and this design replaces it.

- **The ledger.** A new private Storage bucket, `deletion-ledger`, holds one object per deleted
  account, named `{user_id}`. The object's body holds the deletion time only. A user id is a
  random UUID and the body holds no email or hash.
- **When it is written.** `delete_account` writes the object right after step 1 (the tombstone)
  commits, as part of the `tombstone` step, with an idempotent upsert put. If the put fails, the
  step fails, the request answers 500, and the retry (or `finish-deletions`) writes it again.
  This adds one Storage call to `DELETE /v1/me`.
- **Replay.** `replay-deletions` lists the ledger, then tombstones and runs `delete_account` for
  every listed user id that still has a profile or an Auth user.
- **Retention.** Ledger objects are kept for the backup window plus 30 days.
  `purge-deletion-ledger`, run daily, removes older ones; after that a restore cannot bring the
  account back anyway. The backup window is a setting (`backup_window_days`), documented with
  the provider's value at M4.
- **Assumption, checked at M4.** A Supabase database backup or PITR restore does not rewind
  Storage objects. The breach runbook says to verify this for the chosen plan. If it does
  rewind them, keep the ledger in a separate store.

`replay-deletions` has a `--dry-run` like every other command. The breach runbook makes it a
mandatory step after any restore.

## 7. Documents

- **`docs/legal/privacy-notice-v1.md`** covers everything foundation §7.7 lists:
  - the data collected, each item's purpose and how long it is kept, taken from the retention
    table;
  - the processors;
  - how to withdraw (withdrawal = account deletion, with export offered first);
  - the rights to access, correction, erasure, grievance and nomination, and how to complain to
    the Data Protection Board;
  - "upload only your own orders";
  - the 30-day PDF rule and the 60-day pin cap;
  - the backup window;
  - pseudonymous consent evidence;
  - 18+ only.

  The grievance email is a marked placeholder, which the owner provides before staging. The
  version label is `v1-draft`. The SHA-256 of the file's exact bytes goes into `api/.env.example`
  (`CONSENT_NOTICE_SHA256`). A repo test recomputes it, so an edit without a hash bump fails the
  gate.
- **`docs/legal/processors.md`** has the vendor table from foundation §7.7 plus DPA links, with
  each region and data category. The M4 choices (OTP email provider, API host) stay marked
  "chosen at M4".
- **`docs/security/breach-runbook.md`** covers:
  - detection: which `security_events` to watch;
  - containment;
  - key rotation, step by step, for the service-role key, the JWT signing key, the master key
    (with `rewrap-keys`) and the HMAC key (keep old kids for matching);
  - restore followed by `replay-deletions`;
  - the DPDP clock: intimation to affected users without delay, and a detailed report to the
    Board within 72 hours, with templates.
- **`docs/ops/jobs-runbook.md`**: for every command, its cadence (for example `reset-stuck` and
  `sweep-orphans` hourly, the purges daily), its flags, exit codes and env file, and what a
  failure means and what to do.

## 8. Testing

These are what "done" means:
- **Per job:**
  - a frozen-clock boundary test (just before is kept, just after is removed);
  - an idempotency test (a second run changes nothing);
  - a dry-run test (nothing changes);
  - a concurrency test (a second run while the lock is held exits 0);
  - a log-privacy capture.
- **Interaction tests with the API:**
  - `sweep-orphans` against an upload stalled at `after_put`;
  - `reset-stuck` against a late attempt (`ClaimLost`);
  - `purge-pdfs` against a pin made during the run (it waits on the lock, then re-checks);
  - `reparse` never touches a corrected order;
  - `finish-deletions` after a fault at each deletion step.
- **pgTAP 009 and later:**
  - the `fsa_jobs` role and its grants;
  - the audit purge;
  - the security-events revoke and its purge function;
  - `security_events.details`;
  - `parse_feedback.resolved_at`;
  - the `account_subject_hashes` grants and RLS (no client access);
  - the `deletion-ledger` bucket (private, no client policy).
- **Deletion ledger:** `DELETE /v1/me` writes the entry. A fault on the ledger put answers 500
  and the retry finishes. `replay-deletions` deletes a restored account, which is simulated by
  re-creating the profile and the Auth user from the ledger id.
- **Email change, end to end:** consent, change the Auth email, the gate answers 403, re-consent,
  then the export and the delete both find the rows hashed under the old address.
- **Coverage:** a new `app.jobs` floor at 90%, like the other packages.
- **Gate:** the full `bash scripts/check` passes, then `/security-review` and a final whole-branch
  review.

## 9. Left to the builder

These choices are left to the builder:
- module names inside `app.jobs`;
- the exact typer option names, beyond those named here;
- how many tasks the plan splits into;
- batch defaults;
- whether `purge-security-events` needs a SECURITY DEFINER function, which depends on the
  existing grants;
- the security event names, other than those named here.

Each choice is recorded in the plan.

## 10. Risks

- **`reparse` is the riskiest job, because it rewrites orders.** Mitigations: it reuses the
  rebuild code M2c-1 already proved, it skips corrected orders, it never accepts a worse-ranked
  result, and it supports `--dry-run`.
- **`sweep-orphans` versus in-flight uploads.** The rule and the stalled-upload test come from
  the backlog, word for word.
- **The audit purge loosens an append-only trigger.** Mitigation: the gate is the function owner
  plus the age, never a GUC, and all four cases are pinned in pgTAP.
- **Hosted Storage list-v2.** It is still the deploy check listed in the backlog.
