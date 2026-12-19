# M2 backlog: items still open after M2c-1

The M1 final review (branch `feat/m1-parser`) sorted every open finding into (a) fix now,
(b) carry to M2, (c) drop. M2a (branch `feat/m2a-data-foundation`) closed most of the (b) items
(snapshot format freeze, P1, tooling, sandbox, redaction and label hygiene, spec leftovers) and
they were removed from this file. M2b (branch `feat/m2b-upload-pipeline`) closed I2 (snapshot
persistence), T8R key id (per-user DEK with `dek_id`) and "Rate limit isolation"
(`take_rate_limit` runs in its own READ COMMITTED autocommit call and refuses a connection in a
transaction), and removed them too. M2c-1 (branch `feat/m2c1-data-rights`, spec
`docs/superpowers/specs/2026-12-14-m2c1-data-rights-design.md`, section 8) closed and removed:
M6 settings layering (`app.config`, `app.identity`, `pool_of` in `app.api.state`, pinned by
`api/tests/repo/test_layering.py`), T8R pin time (`parse_feedback.pinned_at`,
`POST /v1/feedback`), T9R retry-safe audit (deletion step 2 updates only rows with
`account_deleted_at is null`; the delete flow runs twice in
`test_delete_me_leaves_nothing_for_any_registry_table`), "Invoice delete vs duplicate"
(`test_duplicate_upload_racing_invoice_delete_answers_409`), "Order corrections"
(`test_correction_never_writes_merchant_name_reports`), "`DELETE /v1/me` vs in-flight uploads"
(the tombstone commits first; `test_deletion_against_an_in_flight_upload`), and the two M2b
re-review Minors (m1: a re-claim needs `uploaded_at < now`,
`test_a_retry_at_the_same_instant_never_shares_a_claim`; m2: the failed-parse branch takes the
profile lock, `test_tombstone_found_by_a_failed_parse_answers_401`). What is left, plus the
hand-offs for M2c-2 and later, is below. Line numbers are as of the M1 final fix wave and may
have moved. The security residual risks are in `docs/security/threat-model.md`.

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
| T9R audit purge | `consent_audit` 3-year retention (M2c) | The trigger refuses every DELETE, so the "3 years after the last event" purge (foundation 7.7) is impossible today. In a forward migration, `create or replace` the trigger function to allow DELETE only when `current_user` is the table owner (reached through a SECURITY DEFINER purge function owned by postgres and granted to the jobs role only) and `greatest(granted_at, withdrawn_at, account_deleted_at) < now() - interval '3 years'`. Never gate it on a GUC: fsa_api could set one. |
| R21 name clear (M2c) | `merchants.name_raw`, `api/src/app/db/merchants.py` (M2c owner tooling) | The owner keeps the 2-user threshold (R21 unchanged), so two colluding accounts can squat a merchant's published name, and R21 never overwrites it. Add an owner-only command or admin path that clears a published `merchants.name_raw`; after a clear, the R21 rule can publish a name again. Every clear is audited (who, when, which merchant, the old name), and the path is never exposed to clients (no client grant, no `/v1` endpoint). The clear takes `FOR NO KEY UPDATE` on the merchant row (the lock `upsert_merchant` takes before publishing), so it cannot interleave with a concurrent publish. |
| R21 Indic joiners | `api/src/app/db/merchants.py` (`_UNSAFE_CATEGORIES`), `public.merchant_name` domain | The merchant-name rule refuses every Cf character, including ZWJ (U+200D) and ZWNJ (U+200C), which some legitimate Indic names need. Such a name is never reported or published (fail closed); the user's own order still keeps the printed name in `orders.merchant_name_raw`. Revisit with a script-aware rule (joiners allowed only between letters of one Indic script) if real invoices show such names. |
| Consent notice hash (M2c) | `api/.env.example` (`CONSENT_NOTICE_SHA256`), `docs/legal/privacy-notice-v1.md` | The example holds the SHA-256 of empty text as a stand-in. M2c's privacy notice draft sets the real version label and hash. |
| m9 | `samples/invoices/` (gitignored) | Grow the real sample set beyond 5 invoices from one city and one month: other cities, an unregistered restaurant, discounts, packaging, pay-on-delivery, multi-page tables, and Swiggy for SP2. Every new layout gets a hand-written golden and is added to `KNOWN_FINGERPRINTS` deliberately. |

## Upload protocol hand-offs (M2c, from the M2b final review)

M2b's upload fences every attempt with its claim token (`invoices.uploaded_at`, set by the
claim) and puts the sealed PDF to Storage before the ingest transaction that names it commits.
The M2c-2 jobs must keep that protocol intact (the account deletion, M2c-1, does).

| ID | Where | Recommendation |
|---|---|---|
| sweep-orphans vs in-flight uploads | `fsa-jobs sweep-orphans` (M2c), `api/src/app/api/upload.py` (`_store_and_ingest`, `_recover`), `api/src/app/storage/store.py` (`storage_path`) | Each upload attempt stores at its own path `{user_id}/{invoice_id}/{attempt}`, the attempt being its claim token (`uploaded_at`) in UTC, `YYYYMMDDTHHMMSSffffffZ`. An attempt deletes only its own path, and only if it put a blob that no row names; every other leftover (a recovery whose delete or mark failed, an attempt fenced out by a re-claim before its cleanup could run, an upload after an account's prefix delete) is an orphan that this sweep removes. Rule: delete an object only when no invoice row's `storage_path` names it **and** it is older than `stale_processing_seconds` (read the age from the attempt segment of its name, or from the object's creation time). Between its put and its ingest commit an in-flight upload's blob is named by no row, so the age threshold is what spares it; never use a shorter one. Pin it with a test that sweeps while an upload is stalled at the `after_put` fault point. |
| reset-stuck uses the claim token | `fsa-jobs reset-stuck` (M2c) | Reset only rows matching the claim-token predicate the re-claim uses: `status = 'processing' and uploaded_at <= now() - stale_processing_seconds`, in the same `UPDATE` (never a select then an update), with a threshold no shorter than `stale_processing_seconds`. A late attempt then finds its row no longer its own (`ClaimLost`, `mark_failed` updates 0 rows). The reset row becomes `failed` / `pdf_unprocessable`; delete its blob (or leave it to the sweep). |
| Late blob delete vs an immediate retry (done, M2b final fix wave) | `api/src/app/api/upload.py`, `api/src/app/storage/store.py`, migration `20261214120000_invoice_storage_path_per_attempt.sql` | Fixed in M2b: each attempt has its own blob path derived from its claim token, and only ever deletes that path, so a late cleanup cannot remove a retry's blob. Pinned by `test_a_late_recovery_never_deletes_a_retrys_blob`. Leftovers go to `sweep-orphans` (row above). |
| Stored result gone with the profile | `api/src/app/api/upload.py` (`_stored_result`) | Open (M2c-1 Task 8 Minor 1). A repeat upload whose stored row disappears before it reads it answers 409 `upload_in_progress`, and its retry uploads afresh. When the row went because the account was deleted, the retry gets 401. Consider answering 401 `unauthorized` at once when the profile is gone (tombstoned or missing). Low priority: the 409 is transient and safe. |
| `_recover` marks failed without the profile lock | `api/src/app/api/upload.py` (`_recover`, `mark_failed`) | Accepted and recorded, not a bug. The recovery's `mark_failed` is one claim-fenced `UPDATE` (it changes the row only while it is still this attempt's claim) and runs without `lock_live_profile` on purpose: the recovery must also run when the profile is tombstoned (that is how an ingest refused by a tombstone ends), and `lock_live_profile` refuses a tombstoned profile. Do not "fix" it by taking the profile lock: on a tombstoned profile the recovery would fail (or wait on the deletion) and leave the row `processing`. |

## M2c-2 hand-offs (from M2c-1)

M2c-1 built the data-rights routes; the jobs (`fsa-jobs`) that finish what they leave are
M2c-2's. Each job uses `app.config`, `app.identity` and `app.db` only, never `app.api`
(`api/tests/repo/test_layering.py`).

| ID | Where | Recommendation |
|---|---|---|
| finish-deletions | `fsa-jobs finish-deletions`, `app.db.deletion.delete_account` | Backstop for an interrupted `DELETE /v1/me` (spec 7.3): for every profile tombstoned more than 1 hour ago, repeat steps 2 to 5 (`audit`, `shred`, `storage`, `auth_user`) through the same `delete_account` steps, which are idempotent. Read the email from Auth (`AuthAdminClient.user_email`) for step 2; with none, step 2 marks nothing. It also removes a DEK an in-flight upload re-created after step 3. |
| purge-pdfs | `fsa-jobs purge-pdfs`, `public.pdf_held_until` (migration `20261214130000_feedback_pin_time.sql`) | Delete a PDF only when `public.pdf_held_until` says it is no longer held (retention over and no open pin within the 60-day cap): the one held predicate the PDF route, the export and the feedback pin check use. Never re-implement the rule. Take `lock_live_profile` before setting `pdf_deleted_at` (M2c-1 Task 2 Minor 1): a held read after a lock wait sees an old snapshot, so re-check `pdf_held_until` after the lock, then set `pdf_deleted_at`, commit, and delete the blob. |
| reparse | `fsa-jobs reparse`, `app.db.rebuild` | Reuse `app.db.rebuild` (`rebuild_candidates`, `replay_snapshot`, `rebuild_order`) and `app.db.order_children`; copy no logic. Skip every order with `orders.corrected_at` set (corrections are never overwritten). A rebuild from a held PDF stores no new snapshot today (M2c-1 Task 6 M3): `reparse` must store one. The "Re-parse and snapshots" row above still applies. |
| sweep-orphans covers best-effort deletes | `fsa-jobs sweep-orphans`, `app.storage.delete_blobs_best_effort` (called after the commit of `DELETE /v1/orders/{id}` and `DELETE /v1/invoices/{id}`) | Besides the upload leftovers ("sweep-orphans vs in-flight uploads" above) and blobs put after an account's prefix delete, the sweep removes blobs that `DELETE /v1/orders/{id}` and `DELETE /v1/invoices/{id}` could not delete after their commit (logged by operation and status only). The same rule applies: no row names it and it is older than `stale_processing_seconds`. |
| Hosted Storage list-v2 (deploy check) | Hosted Supabase Storage (M4 ops step), `InvoiceStore.delete_user_prefix` | The prefix delete uses Storage's `list-v2` endpoint (`hasNext`, `nextCursor`). Before the first hosted deploy, check the hosted Storage supports it. If it does not, deletion step 4 fails loudly (500) and the retry or `finish-deletions` finishes it once fixed. |
| Email change decision | Supabase Auth settings, `consent_audit`, `app.db.consent_audit` | Supabase Auth lets a signed-in client change its email (`PUT /auth/v1/user`, double confirmation on); the app offers no such screen. The consent hash and the export and deletion matching follow the email Auth holds now, so rows hashed under an old address are missed by both. Decide for M2c-2 or launch: block email change in Auth, or re-record consent on a change. Threat model 2.11. |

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
| Gate needs Docker | `scripts/check`, `.github/workflows/ci.yml`, lefthook pre-push | The gate now runs the database section (reset, pgTAP, drift diff, immutability) and needs Docker Desktop running; a full run takes about 20 minutes (M2c-1). CI starts the database, auth (gotrue), storage, the HTTP gateway (Kong, which the db-marked API tests reach for the JWKS, the Auth admin API, Storage and PostgREST) and PostgREST, and excludes every other service (`api/tests/repo/test_ci_workflow.py` pins this). CI is unverified until the first push. The drift diff is scoped to `public,storage,auth`, so role attributes are covered by pgTAP 001 only. |
| API docs on hosted (M4 ops step) | Hosted API environment | `/docs`, `/redoc` and `/openapi.json` are served only when `EXPOSE_API_DOCS` is true. Leave it unset (false) on every hosted environment. |
| Auth-failure flood (M4) | `api/src/app/api/auth.py` (`auth_failed` events) | Each rejected token costs one `security_events` insert and there is no auth-failure rate limit. Before launch: rate limiting at the edge or proxy, and a cap or sampling on the event. |
| Parser network sandbox (M4) | `api/src/app/parsers/sandbox.py`, the API host | The worker gets no secrets, but no OS sandbox blocks its network or filesystem. Before launch: run it in a container or under seccomp/namespaces with no egress. |
| Hosted password policy | `supabase/config.jsonc` (`minimum_password_length` is 6), hosted Auth settings (M4) | Local config keeps the CLI default of 6. Before launch, set the hosted auth minimum password length well above 6, or disable password sign-in if only email OTP is used. |
| First hosted `db push` | Hosted Supabase project (M4 ops step) | Hosted privileges differ from local. Verify that the migration role (`postgres`) can run `grant authenticated to fsa_api ... with set true`, insert into `storage.buckets`, and revoke USAGE on schema `public` from PUBLIC. Reading the push output is not enough: re-run the grant and bucket checks of pgTAP 001 and 004 against the hosted database. |
