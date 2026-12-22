# M2c-2 Jobs and Privacy Docs Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `fsa-jobs`, the jobs that make every row of the retention schedule true. It also closes the email-change residual with re-consent and a hash history, adds a deletion ledger that survives a backup restore, and writes the privacy notice, the processors list, the breach runbook and the jobs runbook. With this, M2 is complete.

**Architecture:**
- **One typer CLI, `app.jobs`.** It is thin over `app.db`, `app.storage`, `app.crypto` and `app.parsers`, and it never imports `app.api` (the layering test is extended to cover it).
- **One shared runner** (`app.jobs.runner`) enforces the run rules: the advisory lock, the injected clock, dry-run, per-item transactions, a JSON summary, the `job_run` event and the exit codes.
- **A separate database role, `fsa_jobs`.** It is a member of `fsa_api` and is the only role that can run the two purge functions. `fsa_api` loses DELETE and UPDATE on `security_events`.
- **Moved, never copied.** Every rule a route already owns moves down into `app.db` or `app.storage`: the stale-claim predicate, the held-PDF read and the invoice parse fields.

**Tech Stack:** Python 3.13/uv, typer (already a dependency), psycopg 3 + psycopg_pool, httpx, cryptography, local Supabase (the CLI is pinned in `package.json`), pgTAP. Check any Storage endpoint shape against the local stack before relying on it.

**Spec:** docs/superpowers/specs/2026-12-19-m2c2-jobs-and-privacy-docs-design.md. Also read `docs/M2-backlog.md` ("M2c-2 hand-offs", "Upload protocol hand-offs", T9R, R21, "Re-parse and snapshots") and `docs/security/threat-model.md`.

## Global Constraints

- **Git.** Work on branch `feat/m2c2-jobs`. Commits are signed Conventional Commits with no AI attribution line. Run `bash scripts/check` before every commit and expect `All checks passed.` (about 20 minutes; run it in the background). Push only when the owner asks.
- **Layering.** `app.jobs` never imports `app.api`, `fastapi` or `starlette`. Add `app.jobs` to `LOWER_LAYERS` in `api/tests/repo/test_layering.py`.
- **Migrations.** Forward-only new files (`npx supabase migration new <name>`). Each one gets pgTAP in `supabase/tests/009_*` onward. A merged migration is never edited.
- **Roles.** Jobs connect through a login role in `fsa_jobs`; locally that is `fsa_jobs_local`, created in `supabase/seed.sql` the same way as `fsa_api_local`. The API's login stays in `fsa_api` only.
- **Run rules** (spec 5.4). Every command:
  - takes `pg_try_advisory_lock(hashtext('fsa-jobs:<command>'))`. If the lock is held, it exits 0 with `"outcome": "already_running"`;
  - uses one injected clock (`FakeClock` in tests);
  - handles each item in its own short `read_committed_transaction`, and holds no pooled connection across a Storage, Auth or sandbox call;
  - offers `--dry-run` if it changes data;
  - prints exactly one JSON summary line on stdout: `{"command", "outcome", "counts", "seconds"}`;
  - writes one `job_run` security event with `details = {"command", "counts"}` when it changed data.
- **Exit codes.** `0` when every item succeeded or nothing was to do; `1` when any item failed; `2` on a configuration or permission error (for example a missing grant). A code-2 error message names the error class only.
- **Batches.** The default batch size is 500 (`--batch-size`, minimum 1).
- **Never print or log** emails, names, item or merchant text, feedback notes, storage paths, keys, tokens or PDF bytes. Ids are UUIDs only.
- **Zero duplicated code.** Move code; never copy it.
- **No mocks** for Postgres, Auth or Storage. The only fakes are `FakeClock` and fault hooks.
- **`db`-marked tests** use the existing harness (`stack`, `stack_settings`, `make_user`, `uploader`, `store`, `clock`, `api_client`), and each test creates its own users.
- **Coverage floors.** Add `app.jobs=90!` to `scripts/check`'s floor list. The other floors stay unchanged.
- **Thresholds** (spec 6 and foundation 7.7):
  - PDF: the `public.pdf_held_until` rule;
  - failed rows: 90 days;
  - `security_events`: 1 year;
  - `consent_audit`: 3 years after `greatest(granted_at, withdrawn_at, account_deleted_at)`;
  - stuck uploads: `stale_processing_seconds`;
  - unfinished deletions: tombstoned more than 1 hour ago;
  - inactivity: 3 years of `profiles.last_active_at`;
  - deletion ledger: `backup_window_days + 30` days.
- **Samples.** Never open or copy anything under `samples/`.

## Review Focus

1. **Storage fails halfway through `purge-pdfs`.** The row is marked deleted, but the blob delete fails. Expected: the row stays deleted, `storage_path` is null, the run exits 1, and the next `sweep-orphans` run removes the blob. Test: Task 5 `test_storage_failure_keeps_the_row_deleted_and_the_sweep_takes_the_blob`.
2. **A purge command run with the API's login.** Someone points the jobs at `fsa_api_local`. Expected: exit 2 with a message naming the error class only, and nothing deleted. Test: Task 3 `test_purge_with_the_api_login_exits_2_and_deletes_nothing`.
3. **`finish-deletions` for an account whose Auth user is already gone.** Expected: it counts as done, exits 0, and writes no second `account_deleted` event. Test: Task 7 `test_finish_deletions_counts_a_gone_auth_user_as_done`.
4. **`reparse` produces an invoice that no longer fits its order** (a different external order id). Expected: the order is reported `no_fit` and nothing changes. Test: Task 10 `test_reparse_never_moves_an_invoice_to_another_order`.
5. **`purge-pdfs` meets a tombstoned profile** (a deletion in progress). Expected: the invoice is skipped (`tombstoned`) and nothing is written; `finish-deletions` owns it. Test: Task 5 `test_purge_pdfs_skips_a_tombstoned_profile`.

---

## File Structure

| File | Responsibility |
|---|---|
| `supabase/migrations/*_jobs_role_and_event_details.sql` | `fsa_jobs` role; revoke DELETE and UPDATE on `security_events` from `fsa_api`; `security_events.details jsonb` with its CHECK |
| `supabase/migrations/*_retention_purges.sql` | `public.purge_security_events(p_now)` (SECURITY DEFINER, owned by `postgres`, granted to `fsa_jobs` only) |
| `supabase/migrations/*_consent_audit_purge.sql` | `public.purge_consent_audit(p_now)` (same shape, its own migration, Task 4) and the replaced `consent_audit` trigger |
| `supabase/migrations/*_deletion_ledger_bucket.sql` | the private `deletion-ledger` bucket |
| `supabase/migrations/*_account_subject_hashes.sql` | the table, its grants and RLS (no client access) |
| `supabase/migrations/*_feedback_resolved_at.sql` | `parse_feedback.resolved_at` |
| `supabase/seed.sql` | adds `fsa_jobs_local` |
| `supabase/tests/009_jobs_role_test.sql` … `014_*` | pgTAP for each migration: `009` jobs role, `010` retention purges, `011` consent-audit purge, `012` deletion ledger, `013` account subject hashes, `014` feedback `resolved_at` |
| `api/src/app/jobs/runner.py` | `JobContext`, `run_job`, `JobSummary`, `Outcome`, the exit codes |
| `api/src/app/jobs/cli.py` | the typer app `main`; one subcommand per job, each a thin call into its module |
| `api/src/app/jobs/<job>.py` | one module per job (names in each task) |
| `api/src/app/db/claims.py` | `STALE_CLAIM` SQL fragment, shared by the upload re-claim and `reset-stuck` |
| `api/src/app/db/retention.py` | `pdfs_to_purge`, `purge_pdf`, `purge_failed_invoices`, and the calls to the two purge functions |
| `api/src/app/db/invoice_fields.py` | `parse_field_params(invoice, reasons)`, shared by ingest and `reparse` |
| `api/src/app/db/subject_hashes.py` | `record_subject_hash`, `account_hashes`, `has_subject_hash` |
| `api/src/app/storage/held.py` | `read_held_pdf` (moved from `app.api.held_pdf`, without the `ApiError` mapping) |
| `api/src/app/storage/ledger.py` | `DeletionLedger`: `record`, `names`, `entry(name)`, `remove` over the `deletion-ledger` bucket (built: `list_entries` became `names()` plus `entry(name)`, which reads None for an entry removed after the listing; Task 7 below still says `list_entries`) |
| `api/src/app/storage/store.py` | `InvoiceStore.list_all`, sharing `_list_prefix` |
| `api/.env.jobs.example` | the jobs' env file |
| `docs/legal/privacy-notice-v1.md`, `docs/legal/processors.md`, `docs/security/breach-runbook.md`, `docs/ops/jobs-runbook.md` | the documents |
| `api/tests/jobs/` | the job tests; `conftest.py` provides `jobs_pool` (a pool on the `fsa_jobs_local` login) and `run_cli` (invokes the typer app in-process and returns the exit code and the parsed summary) |

---

### Task 1: The jobs role, the API's audit revoke and event details

**Files:**
- Create: `supabase/migrations/<ts>_jobs_role_and_event_details.sql`, `supabase/tests/009_jobs_role_test.sql`
- Modify: `supabase/seed.sql`, `api/src/app/db/security_events.py`, `api/tests/db/test_security_events.py`, `api/tests/repo/test_db_harness.py` (if it pins seed roles)

**Interfaces:**
- Produces: the role `fsa_jobs` (NOLOGIN, `in role fsa_api`, nobypassrls), the login `fsa_jobs_local` (local only), and the column `security_events.details jsonb null check (details is null or (jsonb_typeof(details) = 'object' and octet_length(details::text) <= 2048))`.
- Produces: `record_security_event(pool_or_conn, event, request_id, subject_hash=None, details: Mapping[str, object] | None = None) -> None`. When `details` is given, it is stored as jsonb.

- [ ] **Step 1: Write the pgTAP tests** in `009_jobs_role_test.sql`:
  - `fsa_jobs` exists, has NOLOGIN, and is a member of `fsa_api`;
  - `fsa_api` has neither DELETE nor UPDATE on `public.security_events` (`has_table_privilege` false) and still has INSERT and SELECT;
  - a `details` value that is an array, or longer than 2048 bytes, fails the check (`throws_ok … '23514'`);
  - an object is accepted.
- [ ] **Step 2: Write the pytest test** `test_record_security_event_stores_details`. It records `{"command": "x", "counts": {"a": 1}}`, then reads the row as superuser (`admin_rows`) and asserts the row's details equal that object.
- [ ] **Step 3: Run** `npm run db:reset && npm run db:test` and `cd api && uv run pytest tests/db/test_security_events.py -q`. Expected: FAIL.
- [ ] **Step 4: Implement** the migration, the seed login (written in the same style as `fsa_api_local`) and the `details` parameter.
- [ ] **Step 5: Run** the same commands. Expected: PASS. Then run the full gate.
- [ ] **Step 6: Commit** `feat(db): add the jobs role and make security events append-only for the API`.

### Task 2: The job runner, the CLI and `reset-stuck`

**Files:**
- Create:
  - `api/src/app/jobs/__init__.py`, `runner.py`, `cli.py`, `reset_stuck.py`
  - `api/src/app/db/claims.py`
  - `api/.env.jobs.example`
  - `api/tests/jobs/conftest.py`, `test_runner.py`, `test_reset_stuck.py`
- Modify:
  - `api/pyproject.toml`: add `fsa-jobs = "app.jobs.cli:main"` under `[project.scripts]`
  - `api/src/app/api/upload.py`: `_CLAIM_AGAIN` uses `STALE_CLAIM`
  - `api/tests/repo/test_layering.py`
  - `scripts/check`: the `app.jobs=90!` floor

**Interfaces:**
- Produces in `app.jobs.runner`:
  - `class Outcome(StrEnum)`: `OK = "ok"`, `PARTIAL = "partial"`, `ALREADY_RUNNING = "already_running"`, `CONFIG_ERROR = "config_error"`.
  - `@dataclass class JobContext`:
    - `settings: Settings`, `pool: Pool`, `clock: Callable[[], datetime]`, `dry_run: bool`, `batch_size: int`;
    - `store: InvoiceStore | None`, `auth_admin: AuthAdminClient | None` (opened only by the jobs that need them).
  - `@dataclass class JobSummary`:
    - `command: str`, `outcome: Outcome`, `counts: dict[str, int]`, `seconds: float`;
    - `exit_code` property: 0 for OK and ALREADY_RUNNING, 1 for PARTIAL, 2 for CONFIG_ERROR.
  - `run_job(context: JobContext, command: str, work: Callable[[JobContext, Counter[str]], None]) -> JobSummary`:
    - takes and releases the advisory lock on a dedicated connection;
    - times the work;
    - turns `psycopg.errors.InsufficientPrivilege` into CONFIG_ERROR;
    - turns any `"failed"` count above 0 into PARTIAL;
    - writes `job_run` when any count other than `skipped_*`, `failed` or `would_*` is positive and the run was not a dry run;
    - prints the summary line.
- Produces `app.db.claims.STALE_CLAIM: LiteralString = "status = 'processing' and uploaded_at <= %(stale_before)s"`.
- Produces `app.jobs.reset_stuck.reset_stuck(context: JobContext, counts: Counter[str]) -> None`. Its counts are `reset` or `would_reset`.
- The CLI's common options on every subcommand: `--env-file PATH` (default `.env.jobs`), `--dry-run`, `--batch-size`.

- [ ] **Step 1: Write the runner tests** in `test_runner.py`, using a trivial `work`:
  - `test_a_second_run_while_the_lock_is_held_exits_0_already_running`;
  - `test_a_failed_item_makes_the_run_partial_and_exit_1`;
  - `test_an_insufficient_privilege_error_exits_2_naming_only_the_class`;
  - `test_the_summary_is_one_json_line`;
  - `test_a_dry_run_writes_no_job_run_event`.
- [ ] **Step 2: Write the reset-stuck tests:**
  - `test_reset_stuck_resets_only_rows_past_the_stale_threshold` (frozen clock; one row 1 s before the threshold and one 1 s after);
  - `test_reset_stuck_is_idempotent`;
  - `test_reset_stuck_dry_run_changes_nothing`;
  - `test_a_late_attempt_after_reset_gets_claim_lost`. This one stalls an upload at `after_put` through the upload fault hook, runs `reset-stuck`, releases the upload, and asserts the upload answers as the claim-lost path does today with the row `failed`/`pdf_unprocessable`.
- [ ] **Step 3: Run** `cd api && uv run pytest tests/jobs -q`. Expected: FAIL (import errors).
- [ ] **Step 4: Implement:**
  - the runner and the CLI;
  - `STALE_CLAIM` and its use in `_CLAIM_AGAIN`, keeping upload behaviour unchanged (the upload tests stay green);
  - `reset_stuck`, a single `UPDATE … where STALE_CLAIM` with `error_code = 'pdf_unprocessable'`.
- [ ] **Step 5: Run** `uv run pytest tests/jobs tests/api/test_upload.py -q`. Expected: PASS. Then run the full gate.
- [ ] **Step 6: Commit** `feat(jobs): add the fsa-jobs runner and reset-stuck`.

### Task 3: `purge-failed` and `purge-security-events`

**Files:**
- Create: `supabase/migrations/<ts>_retention_purges.sql` (the security-events part; Task 4 adds the consent-audit function in its own migration), `supabase/tests/010_retention_purges_test.sql`, `api/src/app/db/retention.py`, `api/src/app/jobs/purges.py`, `api/tests/jobs/test_purges.py`

**Interfaces:**
- Produces `public.purge_security_events(p_now timestamptz) returns integer`:
  - SECURITY DEFINER, owned by `postgres`, `set search_path = ''`;
  - deletes rows with `at < p_now - interval '1 year'` and returns the count;
  - EXECUTE is revoked from PUBLIC and granted to `fsa_jobs` only.
- Produces in `app.db.retention`:
  - `purge_failed_invoices(conn, now: datetime, limit: int) -> int` deletes up to `limit` rows with `status = 'failed' and uploaded_at < now - interval '90 days'`;
  - `purge_security_events(conn, now) -> int`.
- Produces in `app.jobs.purges`:
  - `purge_failed(context, counts)` loops batches until fewer than `batch_size` rows are deleted;
  - `purge_security_events(context, counts)`.

- [ ] **Step 1: Write the pgTAP tests:**
  - the function deletes a 1-year-and-1-second-old row and keeps a 1-year-minus-1-second one;
  - `fsa_api` cannot execute it;
  - `fsa_jobs` can.
- [ ] **Step 2: Write the pytest tests:**
  - `test_purge_failed_boundary` (frozen clock: 90 days ± 1 s);
  - `test_purge_failed_never_touches_parsed_or_processing_rows`;
  - `test_purge_failed_is_idempotent`;
  - `test_purge_security_events_boundary`;
  - `test_purges_dry_run_change_nothing`;
  - `test_purge_with_the_api_login_exits_2_and_deletes_nothing` (Review Focus 2: build the job context with an `fsa_api_local` pool).
- [ ] **Step 3: Run** them. Expected: FAIL.
- [ ] **Step 4: Implement.** A dry run counts with a `select count(*)` on the same predicate and calls no function.
- [ ] **Step 5: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 6: Commit** `feat(jobs): purge failed invoices after 90 days and security events after a year`.

### Task 4: `purge-consent-audit`

**Files:**
- Create: `supabase/migrations/<ts>_consent_audit_purge.sql`, `supabase/tests/011_consent_audit_purge_test.sql`, tests in `api/tests/jobs/test_purges.py`
- Modify: `app.db.retention` (adds `purge_consent_audit(conn, now) -> int`), `app.jobs.purges` (adds `purge_consent_audit`)

**Interfaces:**
- Produces `public.purge_consent_audit(p_now timestamptz) returns integer`:
  - SECURITY DEFINER, owned by `postgres`, granted to `fsa_jobs` only;
  - deletes rows where `greatest(granted_at, withdrawn_at, account_deleted_at) < p_now - interval '3 years'`.
- The `create or replace` of `public.consent_audit_append_only()` allows a DELETE only when `current_user` is the function's owner (`postgres`). The age is checked again inside the trigger. The gate is never a GUC.

- [ ] **Step 1: Write the pgTAP tests**, the four cases from spec 6.4:
  - the function deletes an old row;
  - the function keeps a young row (3 years minus 1 second);
  - a direct `delete` by `fsa_api` (`set local role fsa_api`) is still refused with the existing message;
  - `fsa_api` cannot execute the function.

  Also pin that UPDATE is still limited to setting `withdrawn_at` or `account_deleted_at` once.
- [ ] **Step 2: Write the pytest tests:** `test_purge_consent_audit_boundary` (with `withdrawn_at` and `account_deleted_at` each being the latest event) and `test_purge_consent_audit_is_idempotent`.
- [ ] **Step 3: Run.** Expected: FAIL.
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 6: Commit** `feat(jobs): purge consent audit rows three years after their last event`.

### Task 5: `purge-pdfs`

**Files:**
- Create: `api/src/app/jobs/purge_pdfs.py`, `api/tests/jobs/test_purge_pdfs.py`
- Modify: `api/src/app/db/retention.py`

**Interfaces:**
- Produces in `app.db.retention`:
  - `pdfs_to_purge(conn, now, limit) -> list[tuple[uuid.UUID, uuid.UUID]]` returns `(invoice_id, user_id)` pairs where `storage_path is not null and pdf_deleted_at is null and public.pdf_held_until(id, user_id, now) is null`;
  - `purge_pdf(conn, user_id, invoice_id, now) -> str | None`, run inside the caller's `read_committed_transaction`:
    - it takes `lock_live_profile` (which raises `Tombstoned`) and re-checks `pdf_held_until(...) is null`;
    - it sets `pdf_deleted_at = now, storage_path = null` and returns the old path;
    - it returns None when the PDF is held again or is already gone.
- Produces `app.jobs.purge_pdfs.purge_pdfs(context, counts)`, with the counts `purged`, `held_again`, `skipped_tombstoned`, `failed` and `would_purge`.
  - For each item it commits first, then calls `store.delete(path)`.
  - A `StorageError` counts as `failed`, and the job moves on.

- [ ] **Step 1: Write the tests:**
  - `test_purge_pdfs_boundary` (frozen clock at `pdf_expires_at` ± 1 s);
  - `test_an_open_pin_keeps_the_pdf_until_the_60_day_cap`;
  - `test_a_pin_made_while_the_job_waits_on_the_lock_keeps_the_pdf`. The test holds `lock_live_profile` in another connection, records a pin, then releases the lock; expected outcome: `held_again`;
  - `test_purge_pdfs_keeps_the_snapshot`;
  - `test_purge_pdfs_is_idempotent`;
  - `test_purge_pdfs_dry_run_changes_nothing`;
  - `test_storage_failure_keeps_the_row_deleted_and_the_sweep_takes_the_blob` (Review Focus 1). It runs the job with an `InvoiceStore` whose base URL points at a closed port (the job calls Storage only to delete), then runs `sweep-orphans` with the real store after Task 6. Until Task 6 lands, the test asserts only the row state and the exit code 1, with a `TODO(Task 6)` marker that Task 6 must remove;
  - `test_purge_pdfs_skips_a_tombstoned_profile` (Review Focus 5);
  - `test_after_purge_the_pdf_route_answers_pdf_not_available`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** `feat(jobs): purge each PDF once it is no longer held`.

### Task 6: `sweep-orphans`

**Files:**
- Create: `api/src/app/jobs/sweep_orphans.py`, `api/tests/jobs/test_sweep_orphans.py`
- Modify: `api/src/app/storage/store.py`

**Interfaces:**
- Produces:
  - `InvoiceStore.list_all() -> list[ListedObject]`;
  - `@dataclass(frozen=True) class ListedObject`: `name: str`, `created_at: datetime | None`.

  It shares `_list_prefix`'s cursor loop. Generalise that loop to return `ListedObject`s; `delete_user_prefix` keeps using names. `_Listed` gains an optional `created_at`; check the field name against the local list-v2 response.
- Produces `attempt_time(name: str) -> datetime | None` in `app.storage.store`. It is the inverse of `storage_path`'s attempt segment, and returns None for any name that does not fullmatch `_STORAGE_PATH`.
- Produces `app.jobs.sweep_orphans.sweep_orphans(context, counts)`, with the counts `deleted`, `kept_named`, `kept_young`, `skipped_unknown_shape`, `failed` and `would_delete`.
  - An object is deleted only when both hold: no `invoices.storage_path` equals its name (checked in one `select … where storage_path = any(%s)` per batch), **and** its age is greater than `stale_processing_seconds`.
  - The age comes from `attempt_time(name)`, falling back to `created_at`.
  - A name that matches no known shape is never deleted.
  - Deletes go in batches through the existing batch delete.

- [ ] **Step 1: Write the tests:**
  - `test_sweep_spares_a_blob_of_an_upload_stalled_after_put`. Stall at the `after_put` fault point, advance the clock to 1 s **less** than `stale_processing_seconds`, sweep, and assert the blob is still there; then release the upload and it succeeds;
  - `test_sweep_deletes_an_old_unnamed_blob`;
  - `test_sweep_keeps_a_named_blob_whatever_its_age`;
  - `test_sweep_takes_a_blob_left_by_a_failed_best_effort_delete`;
  - `test_sweep_takes_a_blob_put_after_a_prefix_delete`;
  - `test_sweep_never_deletes_a_name_of_unknown_shape`;
  - `test_sweep_is_idempotent`;
  - `test_sweep_dry_run_changes_nothing`.

  Also finish Task 5's Review Focus 1 test: remove its `TODO(Task 6)` and assert the blob is gone after the sweep.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** `feat(jobs): sweep blobs no invoice names once they are older than a stalled upload`.

### Task 7: The deletion ledger and `finish-deletions`

**Files:**
- Create:
  - `supabase/migrations/<ts>_deletion_ledger_bucket.sql` and `supabase/tests/012_deletion_ledger_test.sql`
  - `api/src/app/storage/ledger.py`
  - `api/src/app/jobs/deletions.py`
  - `api/tests/storage/test_ledger.py` and `api/tests/jobs/test_finish_deletions.py`
- Modify:
  - `api/src/app/db/deletion.py`: `DeletionServices` gains `ledger: DeletionLedger`, and the tombstone step writes the entry
  - `api/src/app/api/routers/me.py` and the app lifespan: open the ledger
  - `api/src/app/config/settings.py`: `backup_window_days: int = Field(default=7, ge=0)`
  - `api/.env.example` and `api/tests/api/test_me_delete.py`

**Interfaces:**
- The migration adds the bucket `deletion-ledger`: private, `file_size_limit` 256 bytes, `allowed_mime_types` `['application/json']`, and no client policy.
- Produces `class DeletionLedger(base_url, service_role_key, http)`:
  - `record(user_id, deleted_at) -> None` does an upsert put of `{user_id}` with the body `{"deleted_at": iso}`;
  - `list_entries() -> list[LedgerEntry]` lists every page;
  - `remove(user_ids: Sequence[uuid.UUID]) -> int`.
  - `LedgerEntry(user_id: uuid.UUID, deleted_at: datetime)`. An unparseable object name or body raises `StorageError(..., "BadBody")`.
  - It reuses `InvoiceStore`'s request, list and batch-delete helpers. Extract them into a small shared base class in `app.storage` and do not copy them.
- Produces `open_deletion_ledger(settings) -> Generator[DeletionLedger]`.
- `delete_account`: inside the `tombstone` step, once the tombstone transaction has committed (including on a retry that finds it set), call `services.ledger.record(user_id, tombstoned_at)`. If the put fails, the step raises: the route answers 500 and a retry repeats the put.
- Produces `app.jobs.deletions.finish_deletions(context, counts)`, with the counts `finished`, `failed` and `would_finish`:
  - candidates are `profiles where tombstoned_at < now - interval '1 hour'`;
  - for each, read `auth_admin.user_email`, then call `delete_account(..., request_id="job:finish-deletions")`.

- [ ] **Step 1: Write the tests:**
  - pgTAP: the bucket is private and has no policy for `anon` or `authenticated`;
  - `test_ledger_record_is_idempotent`;
  - `test_ledger_lists_every_page` (more than one page, with a small page size passed in for the test);
  - `test_delete_me_writes_a_ledger_entry`;
  - `test_a_ledger_put_failure_answers_500_and_the_retry_writes_it`;
  - `test_finish_deletions_finishes_after_a_fault_at_each_step` (parametrized over `DELETION_STEPS`: fail the route at that step, advance the clock by 1 hour and 1 s, run the job, then check that nothing of the account is left and the ledger entry exists);
  - `test_finish_deletions_leaves_a_deletion_younger_than_an_hour`;
  - `test_finish_deletions_counts_a_gone_auth_user_as_done` (Review Focus 3);
  - `test_finish_deletions_removes_a_dek_recreated_after_the_shred`;
  - `test_finish_deletions_is_idempotent`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** the new tests and `tests/api/test_me_delete.py tests/api/test_data_rights.py`. Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** `feat(jobs): record deletions outside the database and finish interrupted ones`.

### Task 8: `replay-deletions` and `purge-deletion-ledger`

**Files:**
- Modify: `api/src/app/jobs/deletions.py`
- Test: `api/tests/jobs/test_replay_deletions.py`

**Interfaces:**
- Produces `replay_deletions(context, counts)`, with the counts `replayed`, `already_gone`, `failed` and `would_replay`. For each ledger entry whose profile or Auth user still exists, it tombstones and runs `delete_account`.
- Produces `purge_deletion_ledger(context, counts)`, which removes entries with `deleted_at < now - (backup_window_days + 30) days`.

- [ ] **Step 1: Write the tests:**
  - `test_replay_deletes_an_account_a_restore_brought_back`. Simulate the restore: delete an account through the route, then re-create its profile row as superuser with the same id, an Auth user with the same id (through the admin API `id` field), a `user_keys` row and a blob. Run the job and check that nothing is left;
  - `test_replay_counts_a_still_deleted_account_as_already_gone`;
  - `test_replay_dry_run_changes_nothing`;
  - `test_purge_deletion_ledger_boundary`;
  - `test_replay_and_purge_are_idempotent`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** `feat(jobs): replay deletions after a restore and age out the ledger`.

### Task 9: Email change — re-consent and the hash history

**Files:**
- Create:
  - `supabase/migrations/<ts>_account_subject_hashes.sql` and `supabase/tests/013_account_subject_hashes_test.sql`
  - `api/src/app/db/subject_hashes.py`
  - `api/tests/api/test_email_change.py`
- Modify:
  - `api/src/app/api/consent.py` (`record_consent`, `require_consent`)
  - `api/src/app/db/consent_audit.py` (`OWN_CONSENT_AUDIT` and its params)
  - `api/src/app/db/export.py` (`EXPORT_REGISTRY`)
  - `api/src/app/db/deletion.py`
  - the tests for export and deletion

**Interfaces:**
- Produces the table `public.account_subject_hashes`:
  - columns `user_id uuid not null references public.profiles(id) on delete cascade`, `subject_hash text not null`, `hmac_key_id text not null`, `first_seen_at timestamptz not null`;
  - primary key `(user_id, subject_hash)`;
  - RLS on, no client grant (as for `consent_audit`), grants to `fsa_api`.
- Produces in `app.db.subject_hashes`:
  - `record_subject_hash(conn, user_id, subject_hash, kid, now) -> None` (insert … on conflict do nothing);
  - `account_hashes(conn, user_id) -> frozenset[str]`;
  - `has_subject_hash(conn, user_id, hashes: frozenset[str]) -> bool`.
- `record_consent` records the active-key hash of the token email in its transaction.
- `require_consent` answers 403 `consent_required` when the profile holds the current notice but `has_subject_hash` is false for every configured key's hash of the token email. There is one exception: an account with an **empty** history is accepted, and its current hash is recorded under `lock_live_profile` in the same transaction (spec 5.5).
- `OWN_CONSENT_AUDIT` matches `subject_hash = any(%(hashes)s)`, where `hashes` = `account_hashes(user)` ∪ `subject_hashes(settings, auth_email)`. The `account_deleted_at is null` and lifetime bounds stay. The deletion's audit step and the export use it, with no copy.
- `EXPORT_REGISTRY` gains `account_subject_hashes` as a `Rows` table.

- [ ] **Step 1: Write the tests:**
  - `test_consent_records_the_subject_hash`;
  - `test_after_an_email_change_the_gate_asks_for_consent_again`. Change the Auth email through the admin API, sign a fresh token, call a guarded route, and expect 403 `consent_required`;
  - `test_reconsent_after_an_email_change_restores_access`;
  - `test_export_finds_consent_rows_under_the_old_address`;
  - `test_delete_marks_consent_rows_under_the_old_address`;
  - `test_an_account_with_no_history_is_accepted_once_and_recorded`;
  - pgTAP: no grant to `anon` or `authenticated`; RLS is enabled; the cascade on profile delete works;
  - the export catalog test stays green with the new table.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Regenerate `api/openapi.json` if anything changes.
- [ ] **Step 4: Run** the new tests plus `tests/api/test_consent.py tests/api/test_export_route.py tests/api/test_me_delete.py tests/api/test_data_rights.py`. Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** `feat(api): ask for consent again after an email change and remember every address hash`.

### Task 10: `reparse`

**Files:**
- Create:
  - `api/src/app/storage/held.py` (`read_held_pdf` moved out of `app.api.held_pdf`)
  - `api/src/app/db/invoice_fields.py`
  - `api/src/app/jobs/reparse.py`
  - `api/tests/jobs/test_reparse.py`
- Modify:
  - `api/src/app/api/held_pdf.py`: `open_held_pdf` becomes `read_held_pdf` wrapped in `sealed_data_must_open`
  - `api/src/app/db/ingest.py`: `_record_invoice` uses `parse_field_params`, and `_store_snapshot` becomes public as `store_snapshot`
  - `api/src/app/db/rebuild.py`: only if a helper must become public

**Interfaces:**
- Produces `app.storage.held.read_held_pdf(store, key: UserKey | None, user_id, invoice_id, path) -> bytes | None`. It behaves as `open_held_pdf` does today, but raises `UserKeyMissing` or `DecryptError` itself; the mapping to `ApiError` stays in `app.api`.
- Produces `app.db.invoice_fields.parse_field_params(invoice: ParsedInvoice, reasons: list[ReviewReason]) -> dict[str, object]`. It returns `status`, `platform`, `doc_kind`, `external_order_id`, `parser_version`, `layout_fingerprint`, `confidence` and `review_reasons`, exactly as `_record_invoice` builds them today.
- Produces `current_parser_versions() -> frozenset[str]`: the `parser_version` of every parser in `default_registry()`.
- Produces `app.jobs.reparse.reparse(context, counts, order_id: uuid.UUID | None = None)`, with the counts `reparsed`, `skipped_corrected`, `skipped_worse`, `no_fit`, `no_source`, `no_order`, `failed` and `would_reparse`.
  - Candidates are orders with any invoice where `parser_version <> all(current versions)`. With `--order`, only that one order is a candidate.
  - First, **outside any transaction**, it gathers each candidate invoice's new parse: the snapshot replay (`replay_snapshot`), else `read_held_pdf` followed by `parse_pdf_sandboxed`. A pooled connection is held only while reading.
  - Then, in one `read_committed_transaction` that takes `lock_live_profile` and the order lock:
    - it re-reads `OrderState`. If the state changed, the order counts as `failed` and is left for the next run;
    - it skips the order if `corrected_at` is set;
    - it skips the whole order if the best new parse ranks below the current source (`source_rank`);
    - it skips the order as `no_fit` if any new parse fails `fits_order`;
    - otherwise it writes each re-parsed invoice's `parse_field_params`, stores a new snapshot for each invoice parsed from its PDF (the old snapshot is deleted first, as the backlog's "Re-parse and snapshots" row requires), and calls `rebuild_order` with the best new source and its peers.
- Unordered parsed invoices (`order_id` null) are counted `no_order` and left alone.

- [ ] **Step 1: Write the tests.** Make an "old" invoice by setting its `parser_version` to `zomato-invoice-0.0.0` as superuser.
  - `test_reparse_brings_an_old_order_to_the_current_parser`;
  - `test_reparse_never_touches_a_corrected_order`;
  - `test_reparse_skips_an_order_the_new_parse_ranks_worse`;
  - `test_reparse_never_moves_an_invoice_to_another_order` (Review Focus 4: tamper the stored `external_order_id` so the new parse does not fit);
  - `test_reparse_from_a_held_pdf_stores_a_new_snapshot`;
  - `test_reparse_counts_an_invoice_without_snapshot_or_pdf_as_no_source`;
  - `test_reparse_is_idempotent`;
  - `test_reparse_dry_run_changes_nothing`.
  - The existing tests stay green: the PDF route, invoice delete and ingest.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** The moves come first, with the existing tests green; then the job.
- [ ] **Step 4: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** two commits: `refactor(api): move the held-PDF read and invoice parse fields below the API`, then `feat(jobs): re-parse old invoices without touching corrected orders`.

### Task 11: Owner tools — `resolve-feedback`, `clear-merchant-name`, `inactivity-report`

**Files:**
- Create:
  - `supabase/migrations/<ts>_feedback_resolved_at.sql` and its pgTAP in `supabase/tests/014_feedback_resolved_at_test.sql`
  - `api/src/app/jobs/owner.py`
  - `api/tests/jobs/test_owner_tools.py`
- Modify:
  - `api/src/app/db/feedback.py`
  - `api/src/app/db/merchants.py`
  - `api/src/app/db/corrections.py` (touch `last_active_at`)
  - the feedback route's db call (touch `last_active_at`)

**Interfaces:**
- Produces `parse_feedback.resolved_at timestamptz null`, with `check ((status = 'resolved') = (resolved_at is not null))`. The migration first backfills any existing resolved rows.
- Produces `app.db.feedback.resolve_feedback(conn, feedback_id, now) -> Literal["resolved", "not_found", "already_resolved"]`.
- Produces `app.db.merchants.clear_published_name(conn, merchant_id) -> str | None`. It returns the old name; None means not found, or no name was published. It locks the merchant row `FOR NO KEY UPDATE`, sets `name_raw = null` and deletes that merchant's `merchant_name_reports`.
- Produces three typer commands in `app.jobs.owner`, each audited:
  - `resolve-feedback <id>` writes a `feedback_resolved` event;
  - `clear-merchant-name <id>` writes `merchant_name_cleared` with `details = {"merchant_id", "old_name"}`;
  - `inactivity-report [--ids]` reads `profiles.last_active_at < now - 3 years and tombstoned_at is null` and changes nothing.
- A correction and a feedback both set `profiles.last_active_at = now` in their existing transaction.

- [ ] **Step 1: Write the tests:**
  - `test_resolve_feedback_releases_the_pin_for_purge_pdfs`;
  - `test_resolve_feedback_twice_reports_already_resolved`;
  - `test_resolve_feedback_unknown_id_is_not_found_and_exits_1`;
  - `test_clear_merchant_name_lets_two_new_reports_publish_again`;
  - `test_clear_merchant_name_waits_on_a_concurrent_publish` (lock test);
  - `test_inactivity_report_counts_only_accounts_idle_three_years` (frozen clock, ± 1 s);
  - `test_a_correction_and_a_feedback_mark_the_user_active`;
  - pgTAP: the `resolved_at` check.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** `feat(jobs): add the owner tools for feedback, merchant names and inactivity`.

### Task 12: `rewrap-keys`

**Files:**
- Create: `api/src/app/jobs/rewrap_keys.py`, `api/tests/jobs/test_rewrap_keys.py`
- Modify: `api/src/app/crypto/keys.py`

**Interfaces:**
- Produces `app.crypto.keys.rewrap_user_key(conn, settings, user_id) -> bool`, run inside the caller's transaction:
  - it locks the `user_keys` row `FOR UPDATE`;
  - it does nothing when `master_key_id == settings.active_master_kid`;
  - otherwise it unwraps with `unwrap_dek` under the row's own kid, wraps with `wrap_dek` under the active kid, and updates `wrapped_dek` and `master_key_id`;
  - `dek_id` never changes.
- Produces `app.jobs.rewrap_keys.rewrap_keys(context, counts)`, with the counts `rewrapped`, `failed` and `would_rewrap`.

- [ ] **Step 1: Write the tests:**
  - `test_rewrap_moves_every_key_to_the_active_kid_and_blobs_still_open`. Upload under kid `old`, run with settings whose active kid is `new` and which hold both, then check that the PDF route and the snapshot replay still open;
  - `test_rewrap_is_idempotent`;
  - `test_rewrap_dry_run_changes_nothing`;
  - `test_a_key_whose_kid_is_missing_from_settings_counts_failed_and_exits_1`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS. Then run the full gate.
- [ ] **Step 5: Commit** `feat(jobs): re-wrap every DEK under the active master key`.

### Task 13: Privacy docs, runbooks and M2 close-out

**Files:**
- Create:
  - `docs/legal/privacy-notice-v1.md`
  - `docs/legal/processors.md`
  - `docs/security/breach-runbook.md`
  - `docs/ops/jobs-runbook.md`
  - `api/tests/repo/test_privacy_notice.py`
- Modify:
  - `api/.env.example` (`CONSENT_NOTICE_VERSION=v1-draft`, `CONSENT_NOTICE_SHA256=<sha256 of the notice file's bytes>`)
  - `docs/security/threat-model.md`
  - `docs/M2-backlog.md`
  - `docs/PROGRESS.md`
  - `CLAUDE.md`

**Interfaces:**
- `test_privacy_notice.py`:
  - `test_env_example_holds_the_notice_hash` recomputes the SHA-256 of `docs/legal/privacy-notice-v1.md` and compares it with `api/.env.example`;
  - `test_notice_states_every_retention_row` checks that each threshold from the Global Constraints appears in the notice: "30 days", "60 days", "90 days", "1 year", "3 years";
  - `test_notice_grievance_email_is_a_marked_placeholder`.

- [ ] **Step 1: Write the tests.** Then write the documents to spec section 7:
  - **Notice:** every item of foundation 7.7, plus re-consent after an email change, the deletion ledger (a user id and a time, kept for the backup window plus 30 days), the 60-day pin cap, "re-parsing needs the PDF or a snapshot" and 18+ only.
  - **Processors:** the vendor table from foundation 7.7, with Supabase Storage also holding the deletion ledger.
  - **Breach runbook:** detection, containment, each key rotation (master key with `rewrap-keys`; HMAC key: keep old kids), restore then `replay-deletions` (and verify that a database restore does not rewind Storage), and the DPDP clock with templates.
  - **Jobs runbook:** cadence (`reset-stuck` and `sweep-orphans` hourly; `purge-pdfs`, `purge-failed`, `finish-deletions` and `purge-deletion-ledger` daily; `purge-security-events` and `purge-consent-audit` weekly), flags, exit codes, the env file, and what to do on exit 1 or 2.
- [ ] **Step 2: Update** the threat model (the jobs role, the append-only `security_events`, the ledger, email change closed, every job's control with its test), the backlog (close everything M2c-2 did; keep the M4 items), `PROGRESS.md` (an M2c-2 entry with gate numbers, and **M2 complete**) and `CLAUDE.md` (status, structure, commands: `fsa-jobs`, pgTAP range, the `app.jobs` floor).
- [ ] **Step 3: Run** the full gate. Expected: `All checks passed.`
- [ ] **Step 4: Commit** `docs: add the privacy notice, processors, breach and jobs runbooks, and close M2`.
- [ ] **Step 5:** The controller runs `/security-review` and the final whole-branch review. Push and open the PR only when the owner asks.
