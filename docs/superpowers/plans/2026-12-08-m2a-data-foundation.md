# M2a Data Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Local Supabase with the full M2 schema, grants, RLS and pgTAP tests, plus the parser-side changes that make snapshot persistence safe (format v1, snapshot status, P1) and the M2-backlog hygiene items.

**Architecture:** `supabase/` holds config, forward-only SQL migrations, pgTAP tests and a local-only seed. The Supabase CLI is a pinned npm devDependency. The parser package gains a frozen snapshot format and a `SnapshotStatus` on every outcome; the database refuses a snapshot row unless its invoice says `stored`. `scripts/check` and CI gain a database section.

**Tech Stack:** Supabase CLI 3.5.0 (npm `supabase`), Postgres + pgTAP (bundled), Python 3.13/uv, pytest, Docker Desktop (disk image on `D:\DockerDesktopWSL`).

**Spec:** `docs/superpowers/specs/2026-12-07-m2-backend-db-design.md` (M2 design) on top of `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md` (foundation; schema in 7.4). Executors read both.

## Global Constraints

- Branch `feat/m2a-data-foundation`; signed Conventional Commits; no AI attribution lines anywhere.
- Money columns `bigint` paise; times `timestamptz`; every table has `created_at timestamptz not null default now()`.
- User-owned tables carry `user_id uuid not null references auth.users on delete cascade`; their RLS read policy is `user_id = (select auth.uid())`.
- No client INSERT/UPDATE/DELETE anywhere; `anon` has no privilege on anything in `public`.
- No client access at all to `consent_audit`, `user_keys`, `security_events`, `rate_limits`, `invoice_snapshots`.
- Migrations are forward-only and immutable once on `main`.
- Never read, copy or quote anything from `samples/` into tracked files; the real-sample measurement in Task 3 reports counts only.
- Library APIs: check the installed version's docs (`npx supabase --help`, generated `config.toml` comments) before relying on a flag.
- Coverage floor `app.parsers` ≥ 95% branch stays enforced.

## Review Focus

1. A snapshot whose invoice later changes status: the DB must still refuse a snapshot row for an invoice whose `snapshot_status` is not `stored` (Task 9 trigger also fires on UPDATE of `invoice_snapshots.invoice_id`).
2. Supabase default privileges: tables created later by a migration must not silently get `anon`/`authenticated` grants (Task 8 asserts on a table created after the default-privilege revoke).
3. `authenticated` reading another user's row through a view or function: no view exists yet, and every function is `security invoker` or not executable by clients (Task 9 test lists all functions in `public` and asserts no `EXECUTE` for `PUBLIC`, `anon`, `authenticated`).
4. Snapshot JSON from an older build: loading a v1 fixture after any `ExtractedDocument` change must still re-parse to the same invoice (Task 2).
5. Docker not running when someone pushes: `scripts/check` must stop with one clear line, not a stack trace (Task 10).

---

### Task 1: Local Supabase scaffold

**Files:**
- Modify: `package.json` (devDependency `"supabase": "3.5.0"` exact; scripts `db:start`, `db:stop`, `db:reset`, `db:test`)
- Create: `supabase/config.toml` (via `npx supabase init`, then edited), `supabase/.gitignore` (as generated)
- Modify: `CLAUDE.md` (Commands and Structure sections)

**Interfaces:**
- Produces: `npm run db:start` (= `supabase start`), `npm run db:reset` (= `supabase db reset`), `npm run db:test` (= `supabase test db`); project id `food-spend-app`.

- [ ] **Step 1:** `npm install --save-dev --save-exact supabase@3.5.0`, then `npx supabase init` at the repo root (no VS Code/IntelliJ settings).
- [ ] **Step 2:** Edit `config.toml`: `project_id = "food-spend-app"`; disable `realtime`, `edge_runtime`, `analytics`; keep `db`, `api` (PostgREST), `auth`, `storage`, `studio`, `inbucket`/mailpit (whatever this CLI version names the local mail catcher). Auth: email signups on, `enable_confirmations = false` locally; `site_url` unchanged. Storage file size limit `5MiB`.
- [ ] **Step 3:** Add the four npm scripts.
- [ ] **Step 4:** Run `npm run db:start`. Expected: the CLI prints API URL, DB URL and keys; `docker ps` shows only the enabled services' containers.
- [ ] **Step 5:** Run `npm run db:stop`. Expected: containers stopped, data volume kept.
- [ ] **Step 6:** Update `CLAUDE.md` Commands with the four scripts and "Docker Desktop must be running"; Structure gains `supabase/`.
- [ ] **Step 7:** Commit `build(db): scaffold local Supabase with a pinned CLI`.

### Task 2: Snapshot format v1 (backlog m4, BLOCKING)

**Files:**
- Modify: `api/src/app/parsers/document.py` (`to_json`, `from_json`)
- Create: `docs/parsers/snapshot-format.md`
- Create: `api/tests/fixtures/snapshots/v1_zomato_single_item.json` (generated once by a test helper from the synthetic fixture `zomato_single_item`, then committed)
- Test: `api/tests/parsers/test_document.py`, `api/tests/parsers/zomato/test_invoice.py`

**Interfaces:**
- Produces: `SNAPSHOT_SCHEMA_VERSION: int = 1` in `document.py`; `ExtractedDocument.to_json() -> str` writes `{"schema_version": 1, "producer", "pages": [{"number","width","height","lines":[{"text","top","bottom","words":[{"text","x0","top","x1","bottom"}]}]}]}` with every float rounded to 2 decimals; `ExtractedDocument.from_json(raw: str) -> ExtractedDocument` raises `SnapshotFormatError(ValueError)` for a missing or unknown `schema_version` or any unknown/missing key at any level.

- [ ] **Step 1: Write the failing tests** in `test_document.py`:
  - `test_snapshot_json_carries_schema_version_1`: `json.loads(doc.to_json())["schema_version"] == 1`.
  - `test_snapshot_coordinates_are_rounded_to_two_decimals`: a word at `x0=10.123456` round-trips as `10.12`.
  - `test_snapshot_words_are_objects_not_arrays`: `words[0] == {"text": ..., "x0": ..., "top": ..., "x1": ..., "bottom": ...}`.
  - `test_unknown_schema_version_is_refused` (`2`, missing) and `test_unknown_key_is_refused` (extra key on page, line and word): `pytest.raises(SnapshotFormatError)`.
- [ ] **Step 2: Run** `cd api && uv run pytest tests/parsers/test_document.py -q`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** in `document.py`; round with `round(value, 2)`; validate keys with exact set comparison per level.
- [ ] **Step 4: Write** `test_v1_snapshot_fixture_reparses_to_the_same_invoice` in `zomato/test_invoice.py`: load the committed fixture with `from_json`, parse it with `ZomatoInvoiceParser().parse(...)`, and assert the invoice equals `PARSER.parse(redact_document(extracted("zomato_single_item"), labels.REDACTION_LABELS)).invoice` (field by field via `model_dump()`), and that every real-sample-free fixture in `FIXTURES` round-trips `to_json` → `from_json` → `parse` to the same invoice.
- [ ] **Step 5: Generate the fixture** with a one-off command (`uv run python -c ...` writing `redact_document(...).to_json()` pretty-printed) and commit the file; never regenerate it in tests.
- [ ] **Step 6: Run** `uv run pytest -q`. Expected: all pass (the 5 real samples still match their goldens).
- [ ] **Step 7:** Write `docs/parsers/snapshot-format.md`: the v1 shape, rounding, refusal rules, and "a change to `ExtractedDocument` keeps the v1 fixture test green or adds v2 with a loader for v1".
- [ ] **Step 8:** Commit `feat(parsers): freeze snapshot format v1`.

### Task 3: Snapshot status and the P1 wrapped-name rule

**Files:**
- Modify: `api/src/app/parsers/pipeline.py`, `api/src/app/parsers/base.py`, `api/src/app/parsers/zomato/tables.py` (`ItemRow`, `_read_item`), `api/src/app/parsers/zomato/invoice.py`, `api/src/app/tools/cli.py` (report column), `api/src/app/parsers/zomato/invoice.py` (`PARSER_VERSION = "zomato-invoice-2.4.0"`)
- Test: `api/tests/parsers/test_pipeline.py`, `api/tests/parsers/zomato/test_invoice.py`, `api/tests/tools/test_cli.py`

**Interfaces:**
- Produces: `class SnapshotStatus(StrEnum)` in `pipeline.py` with values `stored`, `skipped_unverified_redaction`, `skipped_unplaced_line`, `skipped_wrapped_name` (these strings are the DB enum in Task 8). `ParseOutcome.snapshot_status: SnapshotStatus | None` (`None` iff `status == "failed"`; `stored` iff `snapshot is not None`; validator enforces both). `ParserResult.wrapped_item_names: bool = False`. `ItemRow.wrapped: bool` (name built from more than one printed line). `ParseOutcome.from_invoice(invoice, snapshot, snapshot_status)`.
- Precedence when several skip reasons hold: `skipped_unplaced_line`, then `skipped_wrapped_name`, then `skipped_unverified_redaction`.

- [ ] **Step 1: Write failing tests** in `test_pipeline.py` (with the existing `FakeParser`): `test_snapshot_status_is_stored_when_snapshot_kept`, `test_unplaced_line_gives_skipped_unplaced_line`, `test_wrapped_item_names_give_skipped_wrapped_name_and_no_review_reason` (outcome `parsed`, `snapshot is None`), `test_unverified_redaction_gives_skipped_unverified_redaction`, `test_failed_outcome_has_no_snapshot_status`, `test_outcome_with_snapshot_but_skipped_status_is_rejected` (`ValidationError`).
- [ ] **Step 2:** In `zomato/test_invoice.py`: `test_wrapped_names_fixture_sets_wrapped_item_names` (fixture `zomato_wrapped_names` → `PARSER.parse(...).wrapped_item_names is True`; `parse_document(...).snapshot_status == "skipped_wrapped_name"`), and `test_single_line_names_are_not_wrapped` for every other fixture.
- [ ] **Step 3: Run** `uv run pytest tests/parsers -q`. Expected: new tests FAIL.
- [ ] **Step 4: Implement:** `_read_item` sets `wrapped=bool(aligned)`; `ZomatoInvoiceParser.parse` returns `wrapped_item_names=any(row.wrapped for row in merchant_table.items)`; `parse_document` picks the status by the precedence above and keeps the snapshot only for `stored`. Update every `ParseOutcome.from_invoice(...)` call (tests included) to pass the status. The sandbox worker needs no change (it prints `ParseOutcome`).
- [ ] **Step 5:** `fsa-parse`: JSON report and CSV gain `snapshot_status` (CSV column after `status`). Update `test_cli.py` expectations.
- [ ] **Step 6: Run** `uv run pytest -q` and the scorecard `uv run python -m app.tools.scorecard --gate`. Expected: all pass.
- [ ] **Step 7: Measure P1 on real samples** (local only): `uv run fsa-parse ../samples/invoices --out ../samples/m2a-p1.report.json`, count invoices per `snapshot_status`. Record only the counts in `docs/PROGRESS.md` ("P1: k of 5 real samples skip their snapshot for wrapped names"). If more than 1 of 5 skip, stop and report to the owner before Task 8 (design 7.5).
- [ ] **Step 8:** Commit `feat(parsers): record why a snapshot is skipped and skip it for wrapped names`.

### Task 4: Parser privacy hygiene (backlog T9R x2, m1)

**Files:**
- Create: `api/src/app/parsers/labelled.py`
- Modify: `api/src/app/parsers/redaction.py` (`_opens_block`, `_matching_prefix` callers, `_starts_with_label`), `api/src/app/parsers/zomato/invoice.py` (`_field`), `api/src/app/parsers/words.py`
- Test: `api/tests/parsers/test_labelled.py`, `api/tests/parsers/test_redaction.py`, `api/tests/parsers/test_words.py`

**Interfaces:**
- Produces: `labelled_value(text: str, label: str) -> str | None` in `labelled.py`: `None` unless `text` (stripped) is `<label>` + optional `.` + optional spaces + (`:` value | end of text), matched case-insensitively; returns the stripped value (`""` for a bare label or `Label:`). It is the only "Label: value" parser: `redaction._starts_with_label(text, label)` becomes `labelled_value(text, label) is not None`, `invoice._field` uses it (returning `None` for `""`).

- [ ] **Step 1: Failing tests:** `test_labelled.py` parametrized: `("Restaurant Name: Foo", "Restaurant Name") -> "Foo"`, `("RESTAURANT NAME.: Foo", ...) -> "Foo"`, `("Restaurant Name", ...) -> ""`, `("Restaurant Names: Foo", ...) -> None`, `("Owner Kitchen: x", "Owner") -> None`. `test_redaction.py`: `test_block_start_needs_the_whole_label` (a line "Delivery Addressing Pvt" does not open a "Delivery Address" block; "Delivery Address: x" and "DELIVERY ADDRESS" do). `test_words.py`: `test_zwj_and_zwnj_stay_inside_a_word` (`"क्\u200dष"`-style word with ZWJ stays one token; same for U+200C).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement** `labelled.py`; switch `_opens_block` to whole-label semantics via `labelled_value`; add U+200C and U+200D to the word characters in `significant_words` (explicit set next to `_WORD_CATEGORIES`).
- [ ] **Step 4: Run** `uv run pytest -q` and the scorecard gate. Expected: all pass, 5/5 real samples.
- [ ] **Step 5:** Commit `refactor(parsers): share label parsing and match block starts by whole label`.

### Task 5: Sandbox start hardening (backlog T6)

**Files:**
- Modify: `api/src/app/parsers/sandbox.py` (`_worker_command`, `_run_worker`, `_CHILD_ENV_ALLOWLIST`), `api/src/app/parsers/worker.py` (`MAX_EXTRACTED_CHARS` docstring)
- Test: `api/tests/parsers/test_sandbox.py`

**Interfaces:**
- Produces: worker argv starts `[sys.executable, "-I", "-m", "app.parsers.worker", ...]` (`-I` implies `-E -s -P`); `PYTHONPATH` removed from the allow-list; the worker runs with `cwd` set to a fresh `tempfile.TemporaryDirectory()` per parse.

- [ ] **Step 1: Failing tests:** `test_worker_runs_isolated` (argv contains `-I`, not `-P`/`-s`), `test_pythonpath_is_not_passed_to_the_worker` (`build_child_env({"PYTHONPATH": "x", "PATH": "p"}) == {"PATH": "p"}`), `test_worker_cwd_is_an_empty_temp_dir` (fake worker records `os.getcwd()` and `os.listdir()`: a temp dir, empty, not the repo). Rewrite the rogue-grandchild test so the rogue script writes the grandchild PID to a temp file; assert the file exists and the PID is gone after the parse (POSIX-only, as now).
- [ ] **Step 2: Run** them. Expected: FAIL.
- [ ] **Step 3: Implement.** Confirm the worker still imports the app with `-I` (the project is installed in the uv venv); if it cannot, stop and report rather than re-adding `PYTHONPATH`.
- [ ] **Step 4:** Write the `MAX_EXTRACTED_CHARS` docstring: bounds characters of extracted text across all pages; 2,000,000 is about 400 dense pages, far above a 10-page invoice; exceeding it yields `pdf_unprocessable`.
- [ ] **Step 5: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 6:** Commit `fix(sandbox): start the worker isolated in an empty working directory`.

### Task 6: Tools cleanup (backlog T11/12 M1, M2, M3, M5, M6, M7)

**Files:**
- Create: `api/src/app/tools/console.py`
- Modify: `api/src/app/tools/cli.py`, `api/src/app/tools/scorecard.py`, `api/src/app/tools/pdf_files.py`
- Test: `api/tests/tools/test_cli.py`, `api/tests/tools/test_scorecard.py`, `api/tests/tools/test_console.py`

**Interfaces:**
- Produces: `console_name(name: str) -> str` in `console.py` (moved from `cli._console_name`, used by both tools); `relative_name(pdf: Path, folder: Path) -> str` in `pdf_files.py` (POSIX-style path relative to the input folder, without the `.pdf` suffix) used for `FileReport.file`, `duplicate_of` and `FileScore.name`.

- [ ] **Step 1: Failing tests:** `test_orphan_golden_fails_the_gate` (a `*.expected.json` with no PDF beside it yields a failing score `"no PDF next to the expected.json"`; a folder of only goldens is not SKIPPED); `test_unwritable_out_parent_fails_before_parsing` (exit code 2, message names the folder, parser never called); `test_same_stem_in_two_subfolders_is_reported_by_relative_path` (`zomato/a` and `other/a`); `test_scorecard_prints_odd_names_escaped`; exact-line assertions replacing `"1 parsed" in output`; `test_rupees_exact` (`rupees(5) == "0.05"`, `rupees(-12345) == "-123.45"`, `rupees(None) == ""`); remove the tautological type test and any float in tool tests.
- [ ] **Step 2: Run** `uv run pytest tests/tools -q`. Expected: new tests FAIL.
- [ ] **Step 3: Implement**; replace the `assert invoice is not None` at `cli.py:219` with an explicit `if invoice is None: raise RuntimeError(...)`.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5:** Commit `fix(tools): report orphan goldens and relative paths, check --out early`.

### Task 7: Repository tooling (backlog T1)

**Files:**
- Modify: `scripts/check` (gitleaks section)
- Create: `api/tests/repo/test_verify_pushed_signatures.py`

**Interfaces:**
- Consumes: `scripts/verify-pushed-signatures <remote>` with ref lines on stdin.

- [ ] **Step 1:** Replace `gitleaks detect --no-banner` with `gitleaks git --no-banner` (check `gitleaks git --help` for the installed version first).
- [ ] **Step 2: Write tests** that build a throwaway repo in `tmp_path` with an SSH signing key generated by `ssh-keygen -t ed25519 -N ""` and an `allowedSignersFile`, then run the script with `bash` and stdin: `test_signed_new_branch_passes`, `test_unsigned_commit_fails` (exit 1, output names the short SHA), `test_branch_deletion_is_skipped`, `test_missing_remote_argument_fails`, `test_commit_on_another_remote_is_still_verified` (an unsigned commit reachable from `refs/remotes/fork/x` but pushed to `origin` fails). Skip the module with a clear reason if `ssh-keygen` or `bash` is not on PATH.
- [ ] **Step 3: Run** `uv run pytest tests/repo -q`. Expected: PASS (the script already behaves this way; the tests pin it).
- [ ] **Step 4:** Commit `test(repo): pin the signed-push check; use gitleaks git`.

### Task 8: Schema, grants and RLS

**Files:**
- Create: `supabase/migrations/<ts>_roles_and_default_privileges.sql`, `<ts>_enums.sql`, `<ts>_core_tables.sql`, `<ts>_rls_policies.sql` (timestamps from `npx supabase migration new <name>`)
- Create: `supabase/seed.sql` (local only)
- Create: `supabase/tests/001_grants_test.sql`, `supabase/tests/002_rls_test.sql`
- Modify: M2 design doc 7.3 (the `fsa_api` paragraph, see Step 1 note)

**Interfaces:**
- Produces (used by M2b): role `fsa_api` (NOLOGIN; members inherit); tables and columns exactly as foundation 7.4 with M2 design 7.4 additions: `merchant_name_reports`, `invoices.order_id`, `invoices.snapshot_status` (enum `snapshot_status` with Task 3's four strings), `orders.merchant_id` nullable, no unique (`user_id`, `platform`, `external_order_id`, `doc_kind`) on `invoices`, `doc_kind` enum without `platform_fee_invoice`, review reason values include `conflicting_invoice`. Enum values for `error_code`, `review_reason`, `charge_kind`, `line_kind`, `doc_kind`, `platform`, `precision` are copied from `app.parsers.models` / `ErrorCode` and pinned by a pytest test (`api/tests/repo/test_db_enums_match_parser.py`) that reads the migration file and compares to the Python enums.
- `seed.sql` creates login role `fsa_api_local` with a local-only password, `IN ROLE fsa_api` (test value; recorded in `api/.env.example` for M2b).

- [ ] **Step 1:** Note in the design doc (7.3): `fsa_api` gets explicit RLS policies `TO fsa_api USING (true) WITH CHECK (true)` on every table instead of `BYPASSRLS`, because the attribute is not inherited by member login roles and policies are narrower. Commit with this task.
- [ ] **Step 2: Write pgTAP tests** (`001_grants_test.sql`): for every table in `public`, `anon` has no privilege (`table_privs_are`), `authenticated` has exactly `SELECT` on the user tables and `merchants` and nothing on the five no-client tables; `PUBLIC` has nothing; a table created inside the test after the migrations gets no grant for `anon`/`authenticated` (default privileges revoked); `fsa_api` has `SELECT, INSERT, UPDATE, DELETE` on app tables and cannot `CREATE` in `public`; RLS enabled on every `public` table (`SELECT relrowsecurity` for all). `002_rls_test.sql`: two users created in `auth.users`, rows inserted as `fsa_api` for both; as `authenticated` with user A's claims (`set local role authenticated; set local request.jwt.claims = '{"sub": "...", "role": "authenticated"}'`) A sees only A's rows in every user table, and every INSERT/UPDATE/DELETE raises `42501`.
- [ ] **Step 3: Run** `npm run db:reset && npm run db:test`. Expected: FAIL (no tables yet).
- [ ] **Step 4: Write the migrations:** revoke defaults first (`ALTER DEFAULT PRIVILEGES ... REVOKE ALL ON TABLES/SEQUENCES/FUNCTIONS FROM anon, authenticated, PUBLIC` for the roles that create objects), enums, tables with FKs, uniques, `check` constraints (`confidence between 0 and 1`, money not null where the spec says), indexes on every FK and on (`user_id`, `ordered_at`); then grants and policies.
- [ ] **Step 5: Run** `npm run db:reset && npm run db:test` and `cd api && uv run pytest tests/repo -q`. Expected: PASS.
- [ ] **Step 6:** Commit `feat(db): add the M2 schema with grants and row-level security`.

### Task 9: Functions, triggers and Storage

**Files:**
- Create: `supabase/migrations/<ts>_functions_and_triggers.sql`, `<ts>_storage.sql`
- Create: `supabase/tests/003_functions_test.sql`, `supabase/tests/004_storage_test.sql`

**Interfaces:**
- Produces: `public.take_rate_limit(p_user uuid, p_bucket text, p_limit int, p_window interval) returns boolean` (atomic upsert on `rate_limits`; true when the call is within the limit; `EXECUTE` only for `fsa_api`). Trigger `consent_audit_append_only`: DELETE refused; UPDATE allowed only to set `withdrawn_at` or `account_deleted_at` from NULL, every other column unchanged. Trigger `snapshot_requires_stored_status` on `invoice_snapshots` INSERT/UPDATE: raises unless the referenced invoice has `snapshot_status = 'stored'` and the same `user_id`. Bucket `invoices`: private, `file_size_limit` 5 MiB, `allowed_mime_types` `{application/pdf}`, no policies for `anon`/`authenticated`.

- [ ] **Step 1: Write pgTAP tests:** `take_rate_limit` returns true `p_limit` times then false within the window and true again after the window (use a past `window_start`); not executable by `anon`/`authenticated`/`PUBLIC`; every function in `public` has no `EXECUTE` for `PUBLIC`, `anon`, `authenticated` (query `pg_proc` + `has_function_privilege`); `consent_audit` DELETE and an UPDATE of `subject_hash` raise, setting `withdrawn_at` once succeeds and a second change raises; inserting a snapshot for an invoice with `snapshot_status = 'skipped_unplaced_line'` raises, for `stored` succeeds, for another user's invoice raises (backlog I2 DB test); `storage.buckets` row for `invoices` is private with the size and MIME limits; `anon` and `authenticated` cannot select or insert `storage.objects` in that bucket.
- [ ] **Step 2: Run** `npm run db:reset && npm run db:test`. Expected: new tests FAIL.
- [ ] **Step 3: Write the migrations** (functions `security invoker`, `set search_path = ''`, fully qualified names).
- [ ] **Step 4: Run** `npm run db:reset && npm run db:test`. Expected: PASS.
- [ ] **Step 5:** Commit `feat(db): add rate limiting, audit and snapshot guards and the private bucket`.

### Task 10: Database section in the gate and CI

**Files:**
- Modify: `scripts/check`, `.github/workflows/ci.yml`
- Create: `scripts/check-migrations-immutable`

**Interfaces:**
- Consumes: `npm run db:reset`, `npm run db:test`.

- [ ] **Step 1:** `scripts/check` gains section "db" before gitleaks: if `docker info` fails, print `ERROR: Docker is not running. Start Docker Desktop and retry.` and exit 1; otherwise start Supabase if not running (`npx supabase status` or `start`), `npm run db:reset`, `npm run db:test`, then `npx supabase db diff` must print no changes (fail with the diff otherwise), then `scripts/check-migrations-immutable`. Renumber the section headers.
- [ ] **Step 2:** `scripts/check-migrations-immutable`: fail if `git diff --name-status <base> -- supabase/migrations` lists any status other than `A` for files present on the base, where base is `origin/main` (fetched in CI); print the offending files.
- [ ] **Step 3:** CI: the `api` job runs `npm ci` and `npx supabase start` (only needed services, per `config.toml`) before `bash scripts/check`; checkout with `fetch-depth: 0` so `origin/main` exists.
- [ ] **Step 4: Verify:** with Docker stopped, `bash scripts/check` prints the single error line and exits 1; with Docker running it passes end to end; editing an old migration in a scratch commit makes it fail (then drop the scratch commit).
- [ ] **Step 5:** Commit `ci(db): run migrations, pgTAP and drift checks in the gate`.

### Task 11: Docs and spec leftovers

**Files:**
- Modify: `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md` (section 9 D2 pointer to A5; 7.4 `doc_kind` without `platform_fee_invoice`; add changelog A8 for snapshot v1, `snapshot_status` and P1), `docs/M2-backlog.md` (remove done items; mark I2 DB test done, M2b writes pending), `docs/PROGRESS.md` (M2a entry with test counts, coverage, P1 measurement), `CLAUDE.md` (status line: M2a done, next M2b)

- [ ] **Step 1:** Make the edits.
- [ ] **Step 2: Run** `bash scripts/check`. Expected: `All checks passed.`
- [ ] **Step 3:** Commit `docs: record M2a`.
- [ ] **Step 4:** Run `/security-review` on the branch and fix findings (each fix its own commit with a test); then push and open the PR (owner asks for the push).
