# M4b Free Hosting (code) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the API, the jobs, the backup and the app run on Render's and Supabase's free plans.

**Architecture:** One image runs two Render services: the API, and a small job server that starts `fsa-jobs` and `fsa-backup` when Supabase's timer calls it. The deletion ledger and the backups move from Google Cloud to a second Supabase project, `vault`, where each program signs in as a user limited by storage policies.

**Tech Stack:** Python 3.13/uv, FastAPI, httpx, typer, the standard library's `http.server`, Supabase Storage, `pg_cron`, `pg_net`, Vault, GitHub Actions, Expo/TypeScript. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-27-m4-zero-cost-hosting-design.md`, sections 5.1 to 5.5 and step 2 of section 8.

## Global Constraints

- **Git.** Branch `feat/m4b-free-hosting`, in its own worktree. Signed Conventional Commits, body lines at most 100 characters, no AI attribution line. Push only on the owner's word.
- **Checks.** Each task runs the tests of the files it touches, `ruff` and `pyright` (or `tsc`, ESLint, Prettier). `bash scripts/check` and `/security-review` run once before the push.
- **Layering.** `app.jobs`, `app.storage`, `app.config` never import `app.api`, `fastapi` or `starlette`.
- **Fail closed.** A missing hosted setting stops the start and is named; its value never is.
- **Never print or log** emails, client addresses, names, object names, keys, tokens, database URLs, or a job's request headers.
- **Cost.** Nothing that needs a payment card.
- **Values from the spec:** `MAX_CONCURRENT_PARSES=1`, `MAX_WAITING_PARSES=1`, hosted parse timeout 45 s, 15 s elsewhere, stale limit 120 s; "hourly" runs every 3 hours; backups kept 7 days.
- **Coverage floors** stay. Zero duplicated code. Never open or copy anything under `samples/`.

## Review Focus

1. **The timer calls twice and the first run is still going, or has failed.** Expected: no second run in the same window. Test: Task 4 `test_a_group_runs_once_in_its_window`.
2. **The API's vault login leaks.** Expected: it can add ledger entries, but cannot read, change or delete one, or see a backup. Test: Task 3 `test_what_each_vault_user_may_do`.
3. **The vault token expires during a long run.** Expected: the client signs in again; the entry is written. Test: Task 2 `test_an_expired_token_is_replaced`.
4. **The server is asleep when the app opens or a file is sent.** Expected: the app says the server is starting and goes on by itself; no error first. Test: Task 6 `says the server is starting while it wakes`.
5. **Someone who was not invited enters an email.** Expected: an "invite only" message, not "something went wrong". Test: Task 7 `says the app is invite only`.

## File Structure

| File | Responsibility |
|---|---|
| `api/src/app/config/settings.py` | `parse_timeout_seconds`, `vault`; the Google setting goes |
| `api/src/app/config/http.py` | How a secret key is sent |
| `api/src/app/storage/vault.py` (new) | `VaultSettings`, sign-in to the vault project, its token |
| `api/src/app/storage/bucket.py`, `ledger.py` | Take a `Credential` instead of the service key |
| `api/src/app/storage/backups.py` (new) | The backups bucket: add, list, delete |
| `api/src/app/storage/google.py`, `api/tests/google_fake.py` | Removed |
| `api/src/app/jobs/backup.py`, `purge_backups.py` (new) | Store in the vault; delete after 7 days |
| `api/src/app/jobs/server.py` (new) | `fsa-jobs-server`: starts a group on a call |
| `supabase/hosted/vault.sql`, `schedules.sql` (new) | Run once by hand in the SQL editor of each hosted project; not migrations |
| `api/src/app/api/auth_failures.py` | The client's address as Render sends it |
| `app/src/lib/serverWake.ts` (new) | Wakes the API and knows whether it is starting |
| `.github/workflows/deploy-staging.yml` (new) | Migrations, image, deploy, health check, step back |

---

### Task 1: The parse timeout becomes a setting

**Files:** Modify `config/settings.py`, `parsers/limits.py`, `api/upload.py`, `jobs/reparse.py`, `api/.env.example`, `api/.env.jobs.example`; tests `tests/config/test_settings.py`, `tests/api/test_upload.py`, `tests/jobs/test_reparse.py`.

**Interfaces — Produces:** `Settings.parse_timeout_seconds: int` (default `PARSE_TIMEOUT_SECONDS` = 15, 1 to 60); `Settings.sandbox_limits() -> SandboxLimits` is NOT added: callers build `SandboxLimits(timeout_s=settings.parse_timeout_seconds)`, because `app.config` must not import the sandbox.

- [ ] **Step 1: Failing tests.** `test_the_parse_timeout_can_be_set` (`PARSE_TIMEOUT_SECONDS=45` loads as 45; default 15); `test_the_hosted_wait_fits_the_stale_limit` (1 parse, 1 waiting, 45 s: `longest_parse_wait_seconds() == 90`, loads; with 2 waiting it is refused, naming `stale_processing_seconds`); `test_an_upload_is_parsed_under_the_settings_timeout` and `test_reparse_uses_the_settings_timeout` (a replaced `parse_pdf_sandboxed` receives `limits.timeout_s == 45`); the busy answer's `Retry-After` is the setting.
- [ ] **Step 2:** `cd api && uv run pytest -q tests/config tests/jobs/test_reparse.py tests/api/test_upload.py` → the new tests fail.
- [ ] **Step 3: Implement.** `busy()` becomes `busy(settings: Settings)`.
- [ ] **Step 4:** Same command → passes.
- [ ] **Step 5: Commit** `feat(api): make the parse timeout a setting`.

### Task 2: Sign in to the vault project; the Google code goes

**Files:** Create `storage/vault.py`, `tests/storage/test_vault.py`, `tests/vault_fake.py`; modify `config/http.py`, `config/settings.py`, `storage/bucket.py`, `storage/ledger.py`, `storage/store.py`, `identity/auth_admin.py`, the env examples; delete `storage/google.py`, `tests/google_fake.py`, `tests/storage/test_google.py`.

**Interfaces — Produces:**
- `config/http.py`: `secret_key_headers(key: SecretStr) -> dict[str, str]` replaces `service_role_headers`. A new `sb_secret_` key goes in `apikey` only; an old JWT key also as `Authorization: Bearer`.
- `storage/bucket.py`: `type Credential = Callable[[], dict[str, str]]`, the headers of one request; `BucketClient(base_url, credential, http, ...)`.
- `storage/vault.py`: `class VaultSettings(BaseModel)`: `url: AnyHttpUrl`, `publishable_key: SecretStr`, `email: str`, `password: SecretStr`. `class VaultSession`: `__init__(settings, http, clock)`, `headers() -> dict[str, str]`. It signs in with `POST {url}/auth/v1/token?grant_type=password`, keeps the token in memory and signs in again when under 60 s are left.
- `Settings.vault: VaultSettings | None` (env `VAULT`, one JSON object). Hosted needs it, over `https`, at another host than `supabase_url`. `deletion_ledger_gcs_bucket` goes.

- [ ] **Step 1: Failing tests.** `test_a_new_secret_key_is_sent_as_apikey_only`; `test_an_old_service_key_is_also_the_bearer`; `test_one_sign_in_serves_many_requests`; `test_an_expired_token_is_replaced`; `test_a_refused_sign_in_names_nothing_secret` (a `StorageError`, operation `sign-in`, no email, password or URL in it); `test_hosted_needs_a_vault`, `test_the_vault_must_be_another_project`; the ledger's backend tests run on the local stack's bucket and on the vault fake.
- [ ] **Step 2:** `uv run pytest -q tests/storage tests/config tests/identity` → the new tests fail.
- [ ] **Step 3: Implement**, then delete the Google files. `grep -ri gcs api/src` finds nothing.
- [ ] **Step 4:** Same command → passes; also `tests/jobs/test_deletions.py` and the account-deletion tests.
- [ ] **Step 5: Commit** `feat(storage): keep the deletion ledger in a second Supabase project`.

### Task 3: The vault project's rules, and backups there

**Files:** Create `supabase/hosted/vault.sql`, `storage/backups.py`, `jobs/purge_backups.py`, `tests/db/test_vault_rules.py`, `tests/jobs/test_purge_backups.py`; modify `jobs/backup.py`, `jobs/cli.py`, `tests/jobs/test_backup.py`, `tests/jobs/commands.py`, `api/.env.backup.example`, `docs/ops/jobs-runbook.md`.

**Interfaces — Consumes:** `VaultSession`, `VaultSettings`, `Credential`. **Produces:** `BackupBucket(base_url, credential, http)` with `put_new(name, body) -> bool`, `list_all() -> list[ListedObject]`, `remove(names) -> int`; job `purge-backups`, last in the daily group; `BackupSettings.vault: VaultSettings` replaces `backup_bucket`.

`vault.sql` can be run again safely. It makes the private buckets `deletion-ledger` (256 bytes, JSON) and `backups` (50 MB, the free plan's largest file) and policies on `storage.objects` for `authenticated`, keyed on `auth.jwt() -> 'app_metadata' ->> 'vault_role'`, which a user cannot change:

| `vault_role` | `deletion-ledger` | `backups` |
|---|---|---|
| `api` | insert | — |
| `jobs` | insert, select, delete | select and delete where `created_at < now() - interval '7 days'` |
| `backup` | — | insert |

- [ ] **Step 1: Failing tests.** `test_what_each_vault_user_may_do`: inside a transaction that is rolled back, run the file as the admin, then as `authenticated` with each role's claims try insert, select, update and delete on both buckets, with a 1-day-old and an 8-day-old backup; compare the whole table, plus a user with no role, who may do nothing. `test_the_file_can_run_twice`. `test_purge_backups_removes_what_the_vault_lists`; `test_a_dump_over_the_vaults_file_limit_uploads_nothing` (`MAX_DUMP_BYTES` becomes 45 MiB).
- [ ] **Step 2:** `uv run pytest -q tests/db/test_vault_rules.py tests/jobs` → the new tests fail.
- [ ] **Step 3: Implement.** The purge asks for the list and removes all of it: the policy decides the age, so a wrong clock in the job deletes nothing early. `--dry-run` only counts.
- [ ] **Step 4:** Same command → passes.
- [ ] **Step 5: Commit** `feat(jobs): store backups in the vault project and purge them`.

### Task 4: The job server

**Files:** Create `jobs/server.py`, `tests/jobs/test_server.py`; modify `api/pyproject.toml` (`fsa-jobs-server = "app.jobs.server:main"`), `api/Dockerfile`, `scripts/check-image`, `tests/repo/test_image.py`.

**Interfaces — Produces:** `class ServerSettings(BaseSettings)`: `jobs_token: SecretStr` (at least 32 characters), `healthchecks_ping_key: SecretStr`, `jobs_env_file: Path = "/etc/secrets/jobs.env"`, `backup_env_file: Path = "/etc/secrets/backup.env"`, `port: int = 8080`. `class GroupRunner(start: Callable[[Group], int], report: Callable[[Group, int], None], clock)`: `request(group: Group) -> bool` (False: already requested within `WINDOW` = 30 minutes), one worker thread. `Group = Literal["hourly", "daily", "weekly", "backup"]`.

Behaviour: `POST /run/<group>` with `Authorization: Bearer <token>` answers 202 `started` or 200 `already`; a wrong or missing token 401 (compared with `hmac.compare_digest`); any other path 404; `GET /` answers 200 for Render's health check. Request bodies are never read. The commands are `fsa-jobs scheduled <group> --env-file <jobs>` and `fsa-backup run --env-file <backup>`, started without the server's own secrets in their environment. The report is `POST https://hc-ping.com/<key>/spendish-<group>/<exit code>` with no body, tried 3 times; a failure is logged by class only.

- [ ] **Step 1: Failing tests** over a real server on a free port with a fake `start`: `test_a_call_starts_the_group`, `test_a_call_without_the_token_starts_nothing`, `test_a_group_runs_once_in_its_window` (running, finished, and failed; again after 30 minutes on the fake clock), `test_groups_run_one_at_a_time`, `test_the_exit_code_is_reported`, `test_a_command_that_cannot_start_is_reported_as_failed`, `test_the_command_gets_no_server_secret`, `test_nothing_secret_is_logged`.
- [ ] **Step 2:** `uv run pytest -q tests/jobs/test_server.py` → fails.
- [ ] **Step 3: Implement** with `ThreadingHTTPServer`, a 10 s socket timeout and `log_message` silenced.
- [ ] **Step 4: The image.** The `app` user joins group 1000, which Render needs to read `/etc/secrets`. `check-image` also starts `fsa-jobs-server` and expects 200 on `/`, 401 without the token; the API check uses `VAULT` and `MAX_WAITING_PARSES=1`, 512 MB.
- [ ] **Step 5:** Tests and `bash scripts/check-image` pass.
- [ ] **Step 6: Commit** `feat(jobs): add the server that Supabase's timer calls`.

### Task 5: The timer, and the client's address on Render

**Files:** Create `supabase/hosted/schedules.sql`, `tests/db/test_schedules.py`; modify `api/auth_failures.py`, `tests/api/test_auth_failures.py`.

**Before starting:** the trial's `/headers` result. Write it into the spec's "Not known yet" list and take the matching branch in step 3.

- [ ] **Step 1: Failing tests.** `test_the_schedules_call_the_job_server` (in a rolled-back transaction: the file creates eight timers, two per group, and `private.call_jobs('daily')` queues one request with the URL and token from Vault and a 90 s timeout; without the Vault secrets it queues none and raises); `test_only_the_owner_may_call_it` (`anon`, `authenticated`, `fsa_api`, `fsa_jobs`: permission denied). Address tests: a forged header does not change the address; the entry Render adds does.
- [ ] **Step 2:** `uv run pytest -q tests/db/test_schedules.py tests/api/test_auth_failures.py` → fails.
- [ ] **Step 3: Implement.** Times in UTC, second call 5 minutes later: hourly `7 */3 * * *`, daily `37 20 * * *`, backup `7 21 * * *`, weekly `37 21 * * 0`. The address: the entry the trial shows cannot be forged; if there is none, `client_address` answers one shared value when hosted, and the limit becomes 60 a minute for everyone together.
- [ ] **Step 4:** Same command → passes.
- [ ] **Step 5: Commit** `feat(jobs): schedule the jobs from Supabase` and `fix(api): read the client's address as Render sends it`.

### Task 6: The app wakes the server

**Files:** Create `app/src/lib/serverWake.ts`, `serverWake.test.ts`; modify `lib/timeout.ts`, `features/upload/useUploads.ts`, `UploadScreen.tsx`, `whyStopped.ts` and their tests.

**Interfaces — Produces:** `wakeServer(): void` (at most one call at a time; not again within 10 minutes of an answer); `useServerStarting(): boolean`, true once a wake-up has gone unanswered for 3 s and until it ends. `DEFAULT_TIMEOUT_MS` becomes 90 000.

- [ ] **Step 1: Failing tests.** `asks /v1/health once when the app opens`; `does not ask again within ten minutes`; `says the server is starting while it wakes` (after 3 s the Upload screen shows "Starting our server. This can take a minute."; it goes once health answers); `is quiet when the server answers quickly`; `an unreachable server falls back to the usual message`.
- [ ] **Step 2:** `cd app && npx jest src/lib/serverWake.test.ts src/features/upload` → fails.
- [ ] **Step 3: Implement.** Called from `useUploads` when the app's own screens open and on return to the foreground, and when Upload opens. The line uses the existing notice component and announces itself to a screen reader.
- [ ] **Step 4:** Same command, then `npx tsc --noEmit`, ESLint, Prettier → pass.
- [ ] **Step 5: Commit** `feat(app): wake the server and say so`.

### Task 7: Invite only

**Files:** Modify `app/src/features/auth/signIn.ts`, `problemCopy.ts`, `auth.test.ts`, `signInScreen.test.tsx`.

- [ ] **Step 1: Failing test** `says the app is invite only`: the codes `otp_disabled` and `signup_disabled` become the problem `invite_only`, and the screen shows "Spendish is invite only for now. Use the email address you were invited with." The first code is what Supabase is expected to answer here; it is confirmed against the trial project, with sign-ups off, before the commit.
- [ ] **Step 2:** `npx jest src/features/auth` → fails. **Step 3:** Implement. **Step 4:** passes.
- [ ] **Step 5: Commit** `feat(app): say that sign-up is by invitation`.

### Task 8: Deploying

**Files:** Create `.github/workflows/deploy-staging.yml`, `api/tests/repo/test_deploy_workflow.py`.

`workflow_dispatch` only, `environment: staging` (the owner's approval), `concurrency: staging`, permissions `contents: read` and `packages: write`, every action pinned by commit. Steps: refuse any branch but `main`; `supabase db push` (never with `--include-seed`); build and push `ghcr.io/aadharbindal/spendish-api`; read its digest; call each service's deploy hook with `imgURL=<image>@<digest>`, URL-encoded; ask `/v1/health` for up to 10 minutes until the response's `X-Release` header is the commit; if it never is, call the hooks with the previous digest, kept as the image tag `live`, and fail. After success, move `live` to the new digest.

- [ ] **Step 1: Failing tests** read the workflow: the trigger, the branch guard, the environment, pinned actions, no `--include-seed`, secrets only through `env`, and never on a command line. An API test: `/v1/health` carries `X-Release` from the image's `RELEASE` build argument, and no header without one.
- [ ] **Step 2:** `uv run pytest -q tests/repo/test_deploy_workflow.py tests/api/test_app.py` → fails. **Step 3:** Implement. **Step 4:** passes. It first runs for real in the hosted step, and is not called working before that.
- [ ] **Step 5: Commit** `ci: add the staging deploy`.

### Task 9: Documents and the final check

- [ ] **Step 1:** Threat model: the vault's three users, the job server and its token (readable for a moment by every database login), Render as a processor outside India, invite-only answers that reveal whether an address was invited, the Google parts removed. Breach runbook: finding and restoring a backup from the vault, running `vault.sql` and `schedules.sql` again, changing each secret. Jobs runbook: the schedule table (a test compares it), the job server, Healthchecks. Processors and the draft notice as in spec 5.7 (bump the notice's hash, `sync-notice.sh`). `CLAUDE.md`, `PROGRESS.md`, `M2-backlog.md`.
- [ ] **Step 2:** One fresh whole-branch review, then `/security-review`; fix what they confirm, each with a test that failed first.
- [ ] **Step 3:** `bash scripts/check` passes. Ask the owner before the push.

## Order

Tasks 1 to 4 follow each other. 6 and 7 touch only `app/` and can be done while a long check runs. 5 needs the trial's result. 8 and 9 come last.
