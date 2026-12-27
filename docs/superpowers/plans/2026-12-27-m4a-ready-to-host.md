# M4a Ready to Host Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the API, the jobs and the app safe to host, without needing any cloud account yet.

**Architecture:** One container image runs the API, `fsa-jobs` and a new `fsa-backup`. A `DEPLOYMENT=hosted` setting makes unsafe configuration a start-up error. The deletion ledger gets a second backend on Google Cloud Storage behind one small protocol, and backups write to the same kind of bucket.

**Tech Stack:** Python 3.13/uv, FastAPI, httpx, psycopg 3, cryptography, typer, Docker, Expo/TypeScript, Jest. No new runtime dependency.

**Spec:** `docs/superpowers/specs/2026-12-27-m4-staging-distribution-design.md` (sections 6.2 to 6.5, 6.8). Also `docs/M2-backlog.md` and `docs/security/threat-model.md` section 3.

## Global Constraints

- **Git.** Branch `feat/m4a-ready-to-host`, cut from `main` after the library updates are merged. Signed Conventional Commits, body lines at most 100 characters, no AI attribution line. Push only on the owner's word.
- **Checks.** Each task runs the tests of the files it touches, `ruff`, and `pyright` (or `tsc`, ESLint, Prettier). The full gate `bash scripts/check` runs once before the push.
- **Layering.** `app.jobs`, `app.storage`, `app.parsers` and `app.config` never import `app.api`, `fastapi` or `starlette`.
- **Fail closed.** A protection that cannot be applied stops the work; it never continues without it.
- **Never print or log** emails, client addresses, names, item text, storage paths, object names, keys, tokens, database URLs or dump contents.
- **Migrations** are forward-only new files with pgTAP.
- **Coverage floors** stay: `app.parsers` 95%, the other server packages 90%, the app 85%.
- **Values from the spec:** `MAX_CONCURRENT_PARSES=1`, `MAX_WAITING_PARSES=3`; 20 refused tokens a minute per address; backups kept 7 days, `BACKUP_WINDOW_DAYS=7`; 1 GiB of memory.
- **Zero duplicated code.** Never open or copy anything under `samples/`.

## Review Focus

1. **A client sends its own `X-Forwarded-For`** to dodge the bad-token limit. Expected: only the last entry, added by Google, counts. Test: Task 3 `test_a_forged_forwarded_for_does_not_change_the_address`.
2. **A real user shares an address with an attacker** (mobile networks do this). Expected: valid tokens always work; only refused ones are limited. Test: Task 3 `test_a_valid_token_works_from_a_limited_address`.
3. **A hosted service starts with a setting missing** (no ledger bucket, plain `http`, unverified database TLS). Expected: it does not start, and names the setting. Test: Task 1 `test_hosted_refuses`.
4. **One job in the daily group fails.** Expected: the others still run, and the exit code reports the failure. Test: Task 5 `test_a_failure_does_not_stop_the_group`.
5. **`pg_dump` dies halfway.** Expected: nothing is uploaded and the exit code is 1. Test: Task 6 `test_a_failed_dump_uploads_nothing`.

## File Structure

| File | Responsibility |
|---|---|
| `api/src/app/config/settings.py` | `deployment`, `deletion_ledger_gcs_bucket` and the hosted rules |
| `api/src/app/parsers/isolation.py` (new) | Linux: seccomp filter for the worker, non-dumpable parent |
| `api/src/app/api/auth_failures.py` (new) | Counts refused tokens per client address, in memory |
| `api/src/app/storage/google.py` (new) | Google Cloud Storage client and its identity token |
| `api/src/app/storage/ledger.py` | `DeletionLedger` over a `LedgerObjects` backend |
| `api/src/app/jobs/cli.py` | The `scheduled` command |
| `api/src/app/jobs/backup.py` (new) | `fsa-backup`: dump, seal, upload; open a sealed backup |
| `supabase/migrations/*_backup_role.sql`, `supabase/tests/015_backup_role_test.sql` (new) | The `fsa_backup` role |
| `api/Dockerfile`, `api/.dockerignore` (new), `.github/workflows/ci.yml` | The image and its CI job |
| `app/src/lib/config.ts` | The `https` rule |
| `app/scripts/gen-licences.mjs`, `app/src/lib/licences.json`, `app/src/features/settings/LicencesScreen.tsx`, `app/src/app/(main)/licences.tsx` (new) | Open-source licences |

---

### Task 1: Hosted settings that refuse to start unsafe

**Files:** Modify `api/src/app/config/settings.py`, `api/.env.example`, `api/.env.jobs.example`; test `api/tests/config/test_settings.py`.

**Interfaces — Produces:** `Settings.deployment: Literal["local", "hosted"] = "local"`; `Settings.deletion_ledger_gcs_bucket: str | None = None`.

- [ ] **Step 1: Write the failing tests.** A `hosted_values()` helper returns valid hosted settings: `deployment="hosted"`, `supabase_url="https://p.example.co"`, a `database_url` ending `?sslmode=verify-full`, `deletion_ledger_gcs_bucket="ledger"`.

```python
def test_hosted_values_load() -> None:
    assert Settings(_env_file=None, **hosted_values()).deployment == "hosted"

@pytest.mark.parametrize(("change", "named"), [
    ({"supabase_url": "http://p.example.co"}, "supabase_url"),
    ({"database_url": "postgresql://u:pw-secret@h/db"}, "database_url"),
    ({"database_url": "postgresql://u:pw-secret@h/db?sslmode=require"}, "database_url"),
    ({"deletion_ledger_gcs_bucket": None}, "deletion_ledger_gcs_bucket"),
    ({"expose_api_docs": True}, "expose_api_docs"),
])
def test_hosted_refuses(change: dict[str, object], named: str) -> None:
    with pytest.raises(ValidationError, match=named) as error:
        Settings(_env_file=None, **(hosted_values() | change))
    assert "pw-secret" not in str(error.value)
```

- [ ] **Step 2: Run** `cd api && uv run pytest -q tests/config/test_settings.py`. Expected: FAIL, unknown behaviour of `deployment`.
- [ ] **Step 3: Implement** the two fields and `_check_hosted(self) -> None`, called from `_check` when `deployment == "hosted"`. Read `sslmode` with `psycopg.conninfo.conninfo_to_dict`. An empty bucket string counts as missing.
- [ ] **Step 4: Run** the same command. Expected: PASS. Add both settings, commented, to the two example files (a test pins `.env.example` to the fields).
- [ ] **Step 5: Commit** `feat(api): refuse unsafe settings on a hosted deployment`.

### Task 2: No network, no programs, no parent secrets for the PDF worker

**Files:** Create `api/src/app/parsers/isolation.py`; modify `worker.py` (`main`), `sandbox.py` (`_run_worker`, module docstring); test `api/tests/parsers/test_isolation.py`.

**Interfaces — Produces:** `block_network_and_programs() -> None` (worker) and `hide_process_memory() -> None` (parent). On Windows both do nothing: the Job Object already forbids child processes, and nothing is hosted there.

- [ ] **Step 1: Write the failing Linux tests** (`skipif(sys.platform != "linux")`). Each starts `sys.executable -c` with a script that calls `block_network_and_programs()` and then tries one thing, printing `errno`:

```python
@pytest.mark.parametrize("attempt", [
    "socket.socket()",
    "socket.socketpair()",
    "os.execv('/bin/true', ['true'])",
    "subprocess.run(['/bin/true'])",
])
def test_the_filter_refuses(attempt: str) -> None:
    assert run_filtered(attempt) == errno.EPERM

def test_the_worker_cannot_read_its_parents_environment() -> None:
    # A parent with FSA_TEST_SECRET set calls hide_process_memory(), then its child opens
    # /proc/<parent>/environ.
    assert read_parent_environ_from_child() == errno.EACCES

def test_a_filter_that_cannot_be_installed_fails_the_parse(monkeypatch) -> None:
    # prctl answers -1: block_network_and_programs raises OSError
```

Also a test for every OS: `worker.main` calls `limit_memory`, then the filter, then reads stdin, in that order.

- [ ] **Step 2: Run** `cd api && uv run pytest -q tests/parsers/test_isolation.py`. Expected on Windows: the order test FAILS. For the Linux tests use the CI-like container: `docker run --rm -v "$PWD:/src:ro" python:3.13-slim-trixie` with a copy of the source and `uv sync` in the container. Expected: FAIL.
- [ ] **Step 3: Implement** with `ctypes`: `prctl(PR_SET_NO_NEW_PRIVS)`, then `prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER)`. The filter:
  - kills the process if the architecture is not x86-64, and refuses x32 calls (`nr >= 0x40000000`);
  - answers `EPERM` to `socket`, `socketpair`, `connect`, `execve`, `execveat`, `ptrace`, `process_vm_readv`, `process_vm_writev`, `pidfd_getfd`, `io_uring_setup`, `bpf`, `unshare`, `setns`, `mount`;
  - allows everything else.

  `hide_process_memory()` is `prctl(PR_SET_DUMPABLE, 0)`, called in `_run_worker` before the worker starts, so the API and `fsa-jobs reparse` are both covered. A non-x86-64 Linux raises `OSError`. Use the `# pragma: skip-on-...` branches `worker.py` uses.
- [ ] **Step 4: Run** the tests on both systems, and all of `tests/parsers`. Expected: PASS, and real parsing still works under the filter (`test_sandbox.py`).
- [ ] **Step 5: Commit** `feat(parsers): cut the PDF worker off from the network and its parent`.

### Task 3: A limit on refused tokens

**Files:** Create `api/src/app/api/auth_failures.py`; modify `auth.py` (`_refused`), `app.py`, `state.py`, `errors.py` (`error_responses`), `api/openapi.json`, `app/src/types/api.ts`; test `api/tests/api/test_auth_failures.py`.

**Interfaces — Produces:**
- `client_address(request: Request, deployment: str) -> str`: hosted, the **last** entry of `X-Forwarded-For`; local, `request.client.host`. An IPv6 address is cut to its /64.
- `class AuthFailures(clock: Clock, limit: int = 20, window: timedelta = timedelta(minutes=1), max_addresses: int = 10_000)` with `refuse(address: str) -> int | None`: counts one failure; `None` while within the limit, otherwise the seconds left in the window. Thread-safe. When full it drops the oldest address.

- [ ] **Step 1: Write the failing tests:**

```python
def test_the_21st_refused_token_is_429_and_writes_no_event(...):
    # 20 answers 401 and 20 auth_failed events; the 21st 429 with Retry-After, still 20 events
def test_the_window_ends(...):            # FakeClock + 60 s: 401 again
def test_a_valid_token_works_from_a_limited_address(...):
def test_a_forged_forwarded_for_does_not_change_the_address():
    # hosted, "1.1.1.1, 9.9.9.9" -> "9.9.9.9"; local ignores the header
def test_ipv6_neighbours_count_as_one():  # same /64 -> same address
def test_no_more_than_max_addresses_are_kept():
```

- [ ] **Step 2: Run** `cd api && uv run pytest -q tests/api/test_auth_failures.py`. Expected: FAIL, no module.
- [ ] **Step 3: Implement.** The token is still verified first, so the limit is reached only by a refused one. `_refused` asks `AuthFailures` before it writes the event. Never log the address. `error_responses` documents 429 wherever 401 is documented.
- [ ] **Step 4: Run** the new tests, `tests/api/test_auth.py`, then `uv run fsa-api-openapi` and `cd app && bash scripts/gen-types.sh`. Expected: PASS, both generated files updated.
- [ ] **Step 5: Commit** `feat(api): limit refused tokens per client address`.

### Task 4: The deletion ledger outside the database's project

**Files:** Create `api/src/app/storage/google.py`; modify `ledger.py`, `__init__.py`, and the tests that construct a `DeletionLedger`; test `api/tests/storage/test_google.py`, `test_ledger.py`.

**Interfaces — Produces:**
- `GoogleBucket(bucket: str, http: httpx.Client, token: Callable[[], str])` with `put_new(name: str, body: bytes, content_type: str) -> bool` (False if it exists), `names() -> list[str]`, `read(name: str) -> bytes | None`, `remove(names: Sequence[str]) -> int`. Failures raise the existing `StorageError`.
- `MetadataToken(http: httpx.Client, clock: Clock)`, callable: the service account's token from Google's metadata server, kept until 5 minutes before it expires.
- `class LedgerObjects(Protocol)` with those four operations; `SupabaseLedgerObjects(BucketClient)` holds today's Supabase code; `DeletionLedger(objects: LedgerObjects)` keeps `record`, `names`, `entry` and `remove` unchanged.
- `open_deletion_ledger(settings)` picks Google when `deletion_ledger_gcs_bucket` is set.

- [ ] **Step 1: Write the failing tests.** `test_ledger.py` keeps running against local Storage. The entry rules (first time stays, bad body, bad name) run against both backends through one parametrised fixture. For Google the HTTP is an `httpx.MockTransport` that behaves as the JSON API documents: 412 for `ifGenerationMatch=0` on an existing object, 404, `nextPageToken`. It is a stand-in: M4b repeats these tests on a real bucket.

```python
def test_put_new_is_conditional():        # sends ifGenerationMatch=0; 412 -> False
def test_names_follow_every_page():
def test_a_missing_object_reads_as_none():
def test_remove_counts_only_what_was_there():
def test_the_token_is_reused_then_refreshed():      # 3600 s token: 1 fetch, then a 2nd at 3301 s
def test_an_error_carries_no_name_token_or_body():
```

- [ ] **Step 2: Run** `cd api && uv run pytest -q tests/storage`. Expected: FAIL, no module.
- [ ] **Step 3: Implement.** Check the endpoint shapes in Google's JSON API reference first. Object names are URL-encoded. Do not change `app.db.deletion` or `app.jobs.deletions`.
- [ ] **Step 4: Run** `tests/storage tests/db/test_deletion.py tests/jobs tests/api/test_me_delete.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(storage): keep the deletion ledger in Google Cloud Storage when hosted`.

### Task 5: One command per schedule

**Files:** Modify `api/src/app/jobs/cli.py`, `docs/ops/jobs-runbook.md`; test `api/tests/jobs/test_scheduled.py`.

**Interfaces — Produces:** `fsa-jobs scheduled hourly|daily|weekly` with the common options, and `SCHEDULES: Final[Mapping[str, tuple[Job, ...]]]`:
- hourly: `RESET_STUCK`, `SWEEP_ORPHANS`
- daily: `FINISH_DELETIONS`, `PURGE_PDFS`, `PURGE_FAILED`, `PURGE_DELETION_LEDGER`
- weekly: `PURGE_SECURITY_EVENTS`, `PURGE_CONSENT_AUDIT`

- [ ] **Step 1: Write the failing tests:**

```python
def test_each_schedule_matches_the_runbook():     # parses the "Scheduled" table's cadence column
def test_a_group_prints_one_summary_per_command(run_cli):
def test_a_failure_does_not_stop_the_group(run_cli, monkeypatch):   # 1st exits 1, 2nd still runs
def test_the_exit_code_is_the_worst(run_cli, monkeypatch):          # 0, 2, 1 -> 2
def test_an_unknown_schedule_is_a_usage_error(run_cli):             # exit 2, nothing runs
```

- [ ] **Step 2: Run** `cd api && uv run pytest -q tests/jobs/test_scheduled.py`. Expected: FAIL.
- [ ] **Step 3: Implement.** Split `_run` into `_summary_of(job, options) -> JobSummary` and the exit, so both paths share it. Any other exception from one job counts as exit 1, is logged by class, and the group goes on. The runbook states that a group prints one JSON line per command.
- [ ] **Step 4: Run** `tests/jobs`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(jobs): run each schedule with one command`.

### Task 6: Our own encrypted backup

**Files:** Create `api/src/app/jobs/backup.py`, the migration, `supabase/tests/015_backup_role_test.sql`, `api/.env.backup.example`; modify `api/pyproject.toml` (script `fsa-backup`), `supabase/seed.sql` (`fsa_backup_local`), `docs/security/breach-runbook.md`; test `api/tests/jobs/test_backup.py`.

**Interfaces:**
- Consumes: `GoogleBucket`, `MetadataToken` (Task 4); `seal`, `open_sealed`; `JobSummary`, `Outcome`.
- Produces: `fsa-backup run`, and `fsa-backup open <sealed file> --out <file>`, which decrypts a downloaded backup.
- `BackupSettings`: `database_url`, `backup_keys` (a key map like the others), `active_backup_kid`, `backup_bucket`. It holds no other secret of the app.

- [ ] **Step 1: Write the failing pgTAP test:** `fsa_backup` is NOLOGIN with BYPASSRLS; it can select from every table of `public` and `auth`; it cannot insert, update or delete in any; `fsa_api` and `fsa_jobs` are not members of it.
- [ ] **Step 2: Run** `npm run db:reset && npm run db:test`. Expected: FAIL, no role.
- [ ] **Step 3: Write the migration** (`npx supabase migration new backup_role`): the group role with `pg_read_all_data`. Migrations run as `postgres`, which is not a superuser: if it may not grant BYPASSRLS or that membership, grant `select` per schema and add select policies for the role instead. The local login joins the role in the seed. Run again. Expected: PASS.
- [ ] **Step 4: Write the failing Python tests.** On the laptop `pg_dump` runs through `docker exec` in the database container, using the arguments the module builds:

```python
@pytest.mark.db
def test_a_backup_holds_every_users_orders_and_sign_ins(...):
    # two users with an order each: dump, seal, open; `pg_restore --data-only --file=-` on
    # public.orders holds both order ids, and on auth.users both user ids
def test_the_password_is_not_in_the_arguments():     # it goes in PGPASSWORD
def test_a_failed_dump_uploads_nothing():            # exit 1
def test_a_dump_over_the_size_cap_fails():           # MAX_DUMP_BYTES = 256 MiB, exit 1
def test_a_backup_opens_only_under_its_own_name():   # AAD "backup|<object name>"
def test_open_never_overwrites_a_file():
def test_nothing_secret_is_printed():
```

- [ ] **Step 5: Run** `cd api && uv run pytest -q tests/jobs/test_backup.py`. Expected: FAIL.
- [ ] **Step 6: Implement.** `pg_dump --format=custom --no-password --role=fsa_backup --schema=public --schema=auth --schema=supabase_migrations`, read from stdout. The object name is `YYYYMMDDTHHMMSSZ-<kid>.dump.sealed`. `put_new` returning False is a failure. One `JobSummary` line, exit codes as `fsa-jobs`.
- [ ] **Step 7: Run** both suites. Expected: PASS. Write the restore steps into section 5 of the breach runbook, marked "rehearsed in M4b".
- [ ] **Step 8: Commit** `feat(jobs): add an encrypted nightly backup`.

### Task 7: The container image

**Files:** Create `api/Dockerfile`, `api/.dockerignore`; modify `.github/workflows/ci.yml` (job `image`), `.github/dependabot.yml` (docker in `/api`); test `api/tests/repo/test_image.py`.

- [ ] **Step 1: Write the failing repo tests:** the base image is pinned by digest; `USER` is not root; `DEPLOYMENT=hosted` is set; `.dockerignore` starts by excluding everything and lets in only `pyproject.toml`, `uv.lock` and `src`; the image's PostgreSQL client has the server's major version (17, from `supabase/config.jsonc`).
- [ ] **Step 2: Run** `cd api && uv run pytest -q tests/repo/test_image.py`. Expected: FAIL.
- [ ] **Step 3: Write the Dockerfile:** two stages on `python:3.13-slim-trixie`; `uv sync --locked --no-dev --no-editable` in the first; the virtual environment, `postgresql-client-17` and a user with a fixed id in the second. Command: `uvicorn app.api.app:create_app --factory --no-access-log --host 0.0.0.0 --port ${PORT:-8080}`, through `exec` so it receives the stop signal.
- [ ] **Step 4: Add the CI job `image`:** build it, then check that:
  - the API with hosted example settings answers `/v1/health` with 200, and does not start without the ledger bucket;
  - `id -u` is not 0, and `fsa-jobs --help` and `fsa-backup --help` work;
  - `pg_dump --version` says 17;
  - with a 1 GiB memory limit, the largest synthetic invoice parses under the filter.
- [ ] **Step 5: Run** the same checks locally with Docker, when no gate is running. Expected: PASS.
- [ ] **Step 6: Commit** `build(api): add the container image and check it in CI`.

### Task 8: A release build of the app takes `https` only

**Files:** Modify `app/src/lib/config.ts`, `app/.env.example`, `.github/workflows/android-measure-apk.yml`; tests `app/src/lib/config.test.ts`, `api/tests/repo/test_measure_workflow.py`.

**Interfaces — Produces:** `parseConfig(env, appVersion, isDevelopment: boolean)`. `http` is accepted only when `isDevelopment` (`__DEV__`) or `EXPO_PUBLIC_ALLOW_HTTP === '1'`.

- [ ] **Step 1: Write the failing tests:**

```ts
it.each(['EXPO_PUBLIC_SUPABASE_URL', 'EXPO_PUBLIC_API_URL'])('refuses http for %s in a release build', (name) => {
  expect(() => parseConfig({ ...HTTPS_ENV, [name]: 'http://10.0.2.2:1' }, '0.1.0', false)).toThrow(name);
});
it('takes http in development and in a build that asks for it', () => { /* both cases parse */ });
```

In `test_measure_workflow.py`: of all workflows, only `android-measure-apk.yml` sets `EXPO_PUBLIC_ALLOW_HTTP`. CI's compile check gets it from `.env.example`.

- [ ] **Step 2: Run** `cd app && npx jest src/lib/config.test.ts`. Expected: FAIL.
- [ ] **Step 3: Implement,** then run both test files, `tsc` and ESLint. Expected: PASS.
- [ ] **Step 4: Commit** `feat(app): accept only https addresses in a release build`.

### Task 9: Open-source licences

**Files:** Create `app/scripts/gen-licences.mjs`, `app/src/lib/licences.json`, `app/src/features/settings/LicencesScreen.tsx`, `app/src/app/(main)/licences.tsx`; modify `SettingsScreen.tsx`; tests `app/src/lib/licences.test.ts`, `app/src/features/settings/licencesScreen.test.tsx`.

**Interfaces — Produces:** `licences.json` as `{ packages: { name, version, licence, text }[], texts: string[] }`, where `text` is an index into `texts`, so equal texts are stored once.

- [ ] **Step 1: Write the failing tests:** the packages equal the non-development packages of `package-lock.json`, so the file cannot go stale; every package has a licence and a non-empty text; Geist (OFL) and the Android libraries built into the app (AndroidX, Hermes, Skia, Fresco, OkHttp) are listed; the screen shows a list and opens one text; Settings has "Open-source licences".
- [ ] **Step 2: Run** `cd app && npx jest licences`. Expected: FAIL.
- [ ] **Step 3: Implement.** The script reads `package-lock.json` and the licence files in `node_modules`. A package without one gets the standard text of its declared licence; an unknown licence stops the script. The screen uses the same parts as `GuideScreen`, FlashList, `showsVerticalScrollIndicator={false}` and tokens only, and it has the route's `ErrorBoundary`.
- [ ] **Step 4: Run** the tests, `tsc`, ESLint and Prettier. Expected: PASS. The screen is looked at on the owner's phone in M4c, with the other phone checks.
- [ ] **Step 5: Commit** `feat(app): list the open-source licences in Settings`.

### Task 10: Documents, review and the full gate

**Files:** Modify `docs/security/threat-model.md`, `docs/M2-backlog.md`, `docs/PROGRESS.md`, `CLAUDE.md`, `docs/ops/jobs-runbook.md`.

- [ ] **Step 1:** Threat model: add the hosted section (image, Google buckets, backup key, refused-token limit). Close the worker-network, bad-token and ledger rows only as "built in M4a, checked on the hosted project in M4b". Keep the edge limit as a residual risk for SP7.
- [ ] **Step 2:** Backlog: close what is done; move analytics and the inactivity deletion to SP7 with their reasons. `CLAUDE.md`: new commands, files and status.
- [ ] **Step 3:** Security review of the whole branch (`/security-review`), and fix what it finds.
- [ ] **Step 4:** Run `bash scripts/check` once in the background. Expected: `All checks passed.`
- [ ] **Step 5: Commit** `docs: record M4a`, then ask the owner before pushing.

## Order

Tasks 1, 2, 3, 4, 6 and 7 build on each other in that order. Tasks 5, 8 and 9 stand alone and can fill the time while a slow check runs. Task 10 is last.
