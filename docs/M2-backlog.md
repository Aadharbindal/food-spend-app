# M2 backlog: items still open after M2b

The M1 final review (branch `feat/m1-parser`) sorted every open finding into (a) fix now,
(b) carry to M2, (c) drop. M2a (branch `feat/m2a-data-foundation`) closed most of the (b) items
(snapshot format freeze, P1, tooling, sandbox, redaction and label hygiene, spec leftovers) and
they were removed from this file. M2b (branch `feat/m2b-upload-pipeline`) closed I2 (snapshot
persistence), T8R key id (per-user DEK with `dek_id`) and "Rate limit isolation"
(`take_rate_limit` runs in its own READ COMMITTED autocommit call and refuses a connection in a
transaction), and removed them too. What is left, plus the hand-offs for M2c and later, is below.
Line numbers are as of the M1 final fix wave and may have moved. The security residual risks are
in `docs/security/threat-model.md`.

No **BLOCKING** item is left: snapshots are persisted since M2b.

## Snapshot persistence

| ID | Where | Recommendation |
|---|---|---|
| Re-parse and snapshots (M2c or later) | `api/src/app/db/ingest.py`, the `reparse` job | The re-parse job must delete the snapshot before changing `snapshot_status` (the trigger keeps it at `stored` while one exists). An invoice with no snapshot can be re-parsed only while its PDF is retained (30 days); surface that to the user. |
| P1 leftovers (PR #1 review) | `api/src/app/parsers/sandbox.py` (worker deadline), `api/src/app/tools/label_helper.py` (golden write) | The wrapped-name privacy rule itself is done (M2a Task 3: heuristic, narrows but does not close P1). Still parked, low priority: the POSIX worker deadline if the caller is killed, and the label-helper golden being written non-atomically. |

## Repository, CI and security tooling

| ID | Where | Recommendation |
|---|---|---|
| T1 | `CLAUDE.md` (owner's name and university) | Owner decides before the repository is ever made public: keep, or move the personal details to an untracked local note. |

## Parsing and models

| ID | Where | Recommendation |
|---|---|---|
| T5 | `api/src/app/parsers/validation.py:52`, `api/src/app/parsers/models.py:106` | `unit_price * quantity == line_total` is exact. Quick-commerce prints fractional quantities (0.5 kg) with rounded line totals; before SP5 decide the per-platform rounding rule (and unit handling) instead of loosening the check globally. |
| T4R | `api/src/app/parsers/labelled.py` (block starts) | Whole-label block starts mean a start label followed by text with no colon ("Delivery Address Flat 4") does not open a block. Header and footer allow-lists still drop such a line, but inside the TABLE region it would be kept. Revisit with SP2/SP5 layouts: if any invoice prints a start label without a colon, add that layout's exact form as a label. |

## Data

| ID | Where | Recommendation |
|---|---|---|
| T8R pin time (M2c feedback pin timestamp) | `parse_feedback` (M2c) | The 60-day feedback-pin cap (M2 design 7.9) needs a pin timestamp; add a nullable column in a forward migration with `POST /v1/feedback` pinning. |
| T9R retry-safe audit | `consent_audit` writers (M2c: `DELETE /v1/me`, consent withdrawal) | The append-only trigger refuses any change to a set `account_deleted_at` or `withdrawn_at`, so a retried write raises 23001. Every writer must add `and account_deleted_at is null` (likewise `and withdrawn_at is null`) to its `UPDATE`; a retry then updates 0 rows. Pin this in the M2c integration test (run the delete flow twice). |
| T9R audit purge | `consent_audit` 3-year retention (M2c) | The trigger refuses every DELETE, so the "3 years after the last event" purge (foundation 7.7) is impossible today. In a forward migration, `create or replace` the trigger function to allow DELETE only when `current_user` is the table owner (reached through a SECURITY DEFINER purge function owned by postgres and granted to the jobs role only) and `greatest(granted_at, withdrawn_at, account_deleted_at) < now() - interval '3 years'`. Never gate it on a GUC: fsa_api could set one. |
| R21 name clear (M2c) | `merchants.name_raw`, `api/src/app/db/merchants.py` (M2c owner tooling) | The owner keeps the 2-user threshold (R21 unchanged), so two colluding accounts can squat a merchant's published name, and R21 never overwrites it. Add an owner-only command or admin path that clears a published `merchants.name_raw`; after a clear, the R21 rule can publish a name again. Every clear is audited (who, when, which merchant, the old name), and the path is never exposed to clients (no client grant, no `/v1` endpoint). The clear takes `FOR NO KEY UPDATE` on the merchant row (the lock `upsert_merchant` takes before publishing), so it cannot interleave with a concurrent publish. |
| R21 Indic joiners | `api/src/app/db/merchants.py` (`_UNSAFE_CATEGORIES`), `public.merchant_name` domain | The merchant-name rule refuses every Cf character, including ZWJ (U+200D) and ZWNJ (U+200C), which some legitimate Indic names need. Such a name is never reported or published (fail closed); the user's own order still keeps the printed name in `orders.merchant_name_raw`. Revisit with a script-aware rule (joiners allowed only between letters of one Indic script) if real invoices show such names. |
| Invoice delete vs duplicate (M2c) | `DELETE /v1/invoices/{id}`, `api/src/app/api/upload.py` (`_stored_result`) | A duplicate upload answers with the stored row's result. If `DELETE /v1/invoices/{id}` removes that row between the claim and the read, the duplicate path must answer 404 `not_found` (or 409) and never 500. Pin it with a test that deletes the row at that point (fault hook). |
| Order corrections (M2c) | `PATCH /v1/orders/{id}` | A user's correction updates only their own order (`order_corrections`); it never writes `merchant_name_reports`, so a correction cannot feed R21 publishing. Pin it in the endpoint's test. |
| Consent notice hash (M2c) | `api/.env.example` (`CONSENT_NOTICE_SHA256`), `docs/legal/privacy-notice-v1.md` | The example holds the SHA-256 of empty text as a stand-in. M2c's privacy notice draft sets the real version label and hash. |
| m9 | `samples/invoices/` (gitignored) | Grow the real sample set beyond 5 invoices from one city and one month: other cities, an unregistered restaurant, discounts, packaging, pay-on-delivery, multi-page tables, and Swiggy for SP2. Every new layout gets a hand-written golden and is added to `KNOWN_FINGERPRINTS` deliberately. |

## Upload protocol hand-offs (M2c, from the M2b final review)

M2b's upload fences every attempt with its claim token (`invoices.uploaded_at`, set by the
claim) and puts the sealed PDF to Storage before the ingest transaction that names it commits.
The M2c jobs and the account deletion must keep that protocol intact.

| ID | Where | Recommendation |
|---|---|---|
| sweep-orphans vs in-flight uploads | `fsa-jobs sweep-orphans` (M2c), `api/src/app/api/upload.py` (`_store_and_ingest`, `_recover`), `api/src/app/storage/store.py` (`storage_path`) | Each upload attempt stores at its own path `{user_id}/{invoice_id}/{attempt}`, the attempt being its claim token (`uploaded_at`) in UTC, `YYYYMMDDTHHMMSSffffffZ`. An attempt deletes only its own path, and only if it put a blob that no row names; every other leftover (a recovery whose delete or mark failed, an attempt fenced out by a re-claim before its cleanup could run, an upload after an account's prefix delete) is an orphan that this sweep removes. Rule: delete an object only when no invoice row's `storage_path` names it **and** it is older than `stale_processing_seconds` (read the age from the attempt segment of its name, or from the object's creation time). Between its put and its ingest commit an in-flight upload's blob is named by no row, so the age threshold is what spares it; never use a shorter one. Pin it with a test that sweeps while an upload is stalled at the `after_put` fault point. |
| reset-stuck uses the claim token | `fsa-jobs reset-stuck` (M2c) | Reset only rows matching the claim-token predicate the re-claim uses: `status = 'processing' and uploaded_at <= now() - stale_processing_seconds`, in the same `UPDATE` (never a select then an update), with a threshold no shorter than `stale_processing_seconds`. A late attempt then finds its row no longer its own (`ClaimLost`, `mark_failed` updates 0 rows). The reset row becomes `failed` / `pdf_unprocessable`; delete its blob (or leave it to the sweep). |
| `DELETE /v1/me` vs in-flight uploads | `DELETE /v1/me` (M2c), `app.db.profiles.lock_live_profile` | Both the upload's claim and ingest take the profile lock through `lock_live_profile` (`FOR NO KEY UPDATE`) and refuse a tombstoned profile (the claim answers 401 `unauthorized`, like `current_caller`; an ingest that finds the tombstone also ends in 401 after its recovery marks the row failed and deletes its blob). So the deletion must set `profiles.tombstoned_at` under the same lock, commit it, and only then delete the Storage prefix and the rows. The remaining window: an upload that claimed before the tombstone and puts its blob after the prefix delete leaves a blob that no row names (unreadable once the DEK is shredded); `sweep-orphans` removes it. |
| Late blob delete vs an immediate retry (done, M2b final fix wave) | `api/src/app/api/upload.py`, `api/src/app/storage/store.py`, migration `20261214120000_invoice_storage_path_per_attempt.sql` | Fixed in M2b: each attempt has its own blob path derived from its claim token, and only ever deletes that path, so a late cleanup cannot remove a retry's blob. Pinned by `test_a_late_recovery_never_deletes_a_retrys_blob`. Leftovers go to `sweep-orphans` (row above). |
| M6 settings layering | `api/src/app/api/settings.py`, `app.db.pool`, `app.crypto.keys`, `app.crypto.envelope`, `app.storage.store` | Before `fsa-jobs` needs them, move `Settings`, `KEY_BYTES` and `key_bytes` from `app.api.settings` to a new `app.config`, and move `pool_of` (which imports `fastapi.Request`) from `app.db.pool` into `app.api`, so `app.db`, `app.crypto` and `app.storage` stop importing the HTTP package. |

## Spec leftovers (`docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md`)

| ID | Where | Recommendation |
|---|---|---|
| Spec / pipeline | `parse_document` in `api/src/app/parsers/pipeline.py` | Decided (M2 design 7.4 and 8, foundation A8): "no snapshot implies needs_review" is not a rule. M2a records the reason in `snapshot_status`, and a `skipped_wrapped_name` invoice stays `parsed`. What stays open is only how the app (M3) shows a skipped snapshot to the user. |

## Operations and tooling hand-offs from M2a

| ID | Where | Recommendation |
|---|---|---|
| Hosted login role | Hosted Supabase project (M4 ops step) | `fsa_api` is a NOLOGIN group role. Each hosted environment needs its own member login role (`create role ... login in role fsa_api` with a strong password), created outside the migrations. Never reuse the local `fsa_api_local` role. |
| Seed on hosted | `supabase/seed.sql`, `supabase db push` | Never run `--include-seed` (or the seed) against a hosted project: the seed creates a login role with a published password. The seed refuses to run unless TLS is off and the JWT secret is the CLI's local default, but do not rely on that guard. |
| Branch protection | GitHub repository settings (before the first merge) | `scripts/check-migrations-immutable` compares against the merge-base with `origin/main`, so a direct push to `main` cannot be checked. Turn on branch protection on `main` (pull requests required, CI required) so applied migrations stay immutable. |
| Gate needs Docker | `scripts/check`, `.github/workflows/ci.yml`, lefthook pre-push | The gate now runs the database section (reset, pgTAP, drift diff, immutability) and needs Docker Desktop running; a full run takes about 10 minutes. CI starts the database, auth (gotrue), storage, the HTTP gateway (Kong, which the db-marked API tests reach for the JWKS, the Auth admin API, Storage and PostgREST) and PostgREST, and excludes every other service (`api/tests/repo/test_ci_workflow.py` pins this). CI is unverified until the first push. The drift diff is scoped to `public,storage,auth`, so role attributes are covered by pgTAP 001 only. |
| API docs on hosted (M4 ops step) | Hosted API environment | `/docs`, `/redoc` and `/openapi.json` are served only when `EXPOSE_API_DOCS` is true. Leave it unset (false) on every hosted environment. |
| Auth-failure flood (M4) | `api/src/app/api/auth.py` (`auth_failed` events) | Each rejected token costs one `security_events` insert and there is no auth-failure rate limit. Before launch: rate limiting at the edge or proxy, and a cap or sampling on the event. |
| Parser network sandbox (M4) | `api/src/app/parsers/sandbox.py`, the API host | The worker gets no secrets, but no OS sandbox blocks its network or filesystem. Before launch: run it in a container or under seccomp/namespaces with no egress. |
| Hosted password policy | `supabase/config.jsonc` (`minimum_password_length` is 6), hosted Auth settings (M4) | Local config keeps the CLI default of 6. Before launch, set the hosted auth minimum password length well above 6, or disable password sign-in if only email OTP is used. |
| First hosted `db push` | Hosted Supabase project (M4 ops step) | Hosted privileges differ from local. Verify that the migration role (`postgres`) can run `grant authenticated to fsa_api ... with set true`, insert into `storage.buckets`, and revoke USAGE on schema `public` from PUBLIC. Reading the push output is not enough: re-run the grant and bucket checks of pgTAP 001 and 004 against the hosted database. |
