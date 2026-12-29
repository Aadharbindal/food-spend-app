# Backlog: items still open after M2 and M3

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
profile lock, `test_tombstone_found_by_a_failed_parse_answers_401`). M2c-2 (branch
`feat/m2c2-jobs`, spec `docs/superpowers/specs/2026-12-19-m2c2-jobs-and-privacy-docs-design.md`)
closed and removed: "Re-parse and snapshots" (`reparse` deletes the old snapshot first and
stores a new one from a held PDF, `test_reparse_from_a_held_pdf_stores_a_new_snapshot`; the
notice tells the user that re-parsing needs the PDF or a snapshot), T9R audit purge
(`purge-consent-audit`, pgTAP `011`), "R21 name clear" (`clear-merchant-name`), "Consent notice
hash" (`docs/legal/privacy-notice.md`, pinned by
`api/tests/repo/test_privacy_notice.py`), the upload protocol hand-offs "sweep-orphans vs
in-flight uploads" and "reset-stuck uses the claim token", and every M2c-2 hand-off from M2c-1
(`finish-deletions`, `purge-pdfs`, `reparse`, "sweep-orphans covers best-effort deletes", and
the email change decision: re-consent with per-hash windows, threat model 2.12). What is left,
plus the hand-offs for M3, M4 and later, is below. Line numbers are as of the M1 final fix
wave and may have moved. The security residual risks are in `docs/security/threat-model.md`;
the jobs' operating guide is `docs/ops/jobs-runbook.md`.

No **BLOCKING** item is left: snapshots are persisted since M2b.

## Snapshot persistence

| ID | Where | Recommendation |
|---|---|---|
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
| R21 Indic joiners | `api/src/app/db/merchants.py` (`_UNSAFE_CATEGORIES`), `public.merchant_name` domain | The merchant-name rule refuses every Cf character, including ZWJ (U+200D) and ZWNJ (U+200C), which some legitimate Indic names need. Such a name is never reported or published (fail closed); the user's own order still keeps the printed name in `orders.merchant_name_raw`. Revisit with a script-aware rule (joiners allowed only between letters of one Indic script) if real invoices show such names. |
| m9 | `samples/invoices/` (gitignored) | Partly done 2026-12-29: 73 more Zomato invoices of a second user (`docs/parsers/zomato-layout.md`). Still wanted: delivery fees and tips, multi-page tables, and Swiggy for SP2. Every new layout gets a hand-written golden and is added to `KNOWN_FINGERPRINTS` deliberately. |

## Upload protocol (from the M2b final review)

M2b's upload fences every attempt with its claim token (`invoices.uploaded_at`, set by the
claim) and puts the sealed PDF to Storage before the ingest transaction that names it commits.
The account deletion (M2c-1) and the jobs (M2c-2: `reset-stuck` and `sweep-orphans`, threat
model 2.13) keep that protocol intact.

| ID | Where | Recommendation |
|---|---|---|
| Stored result gone with the profile | `api/src/app/api/upload.py` (`_stored_result`) | Open (M2c-1 Task 8 Minor 1). A repeat upload whose stored row disappears before it reads it answers 409 `upload_in_progress`, and its retry uploads afresh. When the row went because the account was deleted, the retry gets 401. Consider answering 401 `unauthorized` at once when the profile is gone (tombstoned or missing). Low priority: the 409 is transient and safe. |
| `_recover` marks failed without the profile lock | `api/src/app/api/upload.py` (`_recover`, `mark_failed`) | Accepted and recorded, not a bug. The recovery's `mark_failed` is one claim-fenced `UPDATE` (it changes the row only while it is still this attempt's claim) and runs without `lock_live_profile` on purpose: the recovery must also run when the profile is tombstoned (that is how an ingest refused by a tombstone ends), and `lock_live_profile` refuses a tombstoned profile. Do not "fix" it by taking the profile lock: on a tombstoned profile the recovery would fail (or wait on the deletion) and leave the row `processing`. |

## M2c-2 follow-ups (jobs)

Open items the M2c-2 tasks deferred. None blocks M3; the deploy checks must be done before the
first hosted deploy (M4).

| ID | Where | Recommendation |
|---|---|---|
| Failed-row purge index | `app.db.retention` (`purge-failed`), `invoices` | The purge selects `status = 'failed' and uploaded_at < cutoff` in batches without a matching index. Add a partial index on `invoices (uploaded_at) where status = 'failed'` (forward migration) once the table is large enough for the scan to matter. |
| Batched security-events purge | `public.purge_security_events` (`*_retention_purges.sql`), `purge-security-events` | The function deletes every event older than 1 year in one statement. At scale, batch it (a `limit` per call, looped by the job) so one run does not hold a long transaction. |
| `storage_path` index for the sweep | `app.jobs.sweep_orphans`, `invoices.storage_path` | Each sweep batch asks which listed names an `invoices.storage_path` holds (`= any(...)`) with no index on the column. Add an index on `invoices (storage_path) where storage_path is not null` when the bucket grows. |
| Sweep listing in memory | `app.storage.store.InvoiceStore.list_all` | `list_all` holds the whole bucket listing in memory before the sweep batches it. Stream it page by page (a generator over list-v2 pages) before the bucket reaches a size where that matters. |
| Hosted list-v2 (deploy check) | Hosted Supabase Storage (M4 ops step), `InvoiceStore.delete_user_prefix`, `InvoiceStore.list_all` | The prefix delete and the sweep use Storage's `list-v2` endpoint (`hasNext`, `nextCursor`), and the sweep reads each object's `created_at` from it. Before the first hosted deploy, check the hosted Storage supports both. If list-v2 is missing, deletion step 4 fails loudly (500) and the retry or `finish-deletions` finishes it once fixed. |
| API host clock (deploy check) | API host, `app.db.ingest` (claim check) | Ingest refuses a claim whose `uploaded_at` (set by the API host's clock) is older than `stale_processing_seconds` by the database's `clock_timestamp()`. Keep the API host NTP-synced with the database: skew beyond about the stale window makes every upload fail closed (500). |
| Hosted sign-in email (deploy check) | Hosted Supabase Auth, `supabase/templates/sign-in-code.html` | The app signs in with a 6-digit code, and Supabase's default emails hold only a link. Set the Magic Link and Confirm signup templates of the hosted project to `sign-in-code.html`, with a code length of 6 and a life of 1 hour, and sign in once with a new and once with a known address. |
| New notice version (deploy order) | API host settings (`api/.env.example`: notice version and SHA-256), `app/src/lib/notice.ts`, `app/src/features/consent/syncConsent.ts` | Deploy the API with the new notice first, then release the app that shows it. The API answers 422 to a consent for any other notice, and the app then asks for an update: an app released before the API would ask for an update that does not exist. |
| Restore into a new hosted project | `docs/security/breach-runbook.md` section 5 | The vault's three users were checked on the real vault, and a real backup was restored into a local stack with `replay-deletions` (2026-12-28). A new Supabase project as the target has not been tried: the free plan has room for two. |
| Tests assume no xdist | `api/tests/` (jobs and db tests: advisory locks, bucket listings) | The jobs tests take the commands' advisory locks and list whole buckets, so two test processes would interfere. The suite runs single-process; do not add `pytest-xdist` without isolating them. |
| Supabase's CA certificate (M4b) | `api/Dockerfile`, every hosted `DATABASE_URL` | `sslmode=verify-full` needs `sslrootcert`: the project's CA certificate (public, from the dashboard) must be in the image or mounted. Without it the service starts and `/v1/health` answers 200, but every database call fails: the deploy check must make one real database call. |
| Health check's header (M4b) | Render's health check of the API | `/v1/health` answers 426 without `X-App-Version`, like every route. Render's probe cannot send the header, so it must not use this path, or every deploy fails. The job server's `GET /` needs no header. |
| Jobs scheduling (M4b) | `supabase/hosted/schedules.sql`, `fsa-jobs-server`, Healthchecks.io | Built and tested locally. On the hosted projects: put `jobs_url` and `jobs_signing_key` in Vault, run the file, make four checks (`spendish-hourly`, `-daily`, `-weekly`, `-backup`), and see one failed and one missing run send an email. |
| Inactivity deletion (SP7) | `fsa-jobs inactivity-report`, SMTP | The report counts accounts idle for 3 years; the 48-hour warning email and the deletion are not built. Moved from M4: the first account can reach 3 years only long after the launch. |
| Re-parse limits shown in the app | The app (not built in M3) | An invoice with neither a held PDF nor a snapshot cannot be re-parsed (`reparse` counts it `no_source`). The notice says so; the app should show which invoices are affected. |
| Checks left from the notice's draft | `docs/legal/processors.md`, `docs/security/breach-runbook.md` | Which terms cover a free Gmail account and Sign in with Google; Rule 7 of the DPDP Rules 2025 against the gazetted text; whether revoking the JWT signing key signs users out; the Board's reporting channel; the Google profile fields hosted Auth keeps; the Hindi version before the public launch. |

## M3 hand-offs (the Android app)

Before testers get a build, or with the first hosted deploy (M4):

| ID | Where | Recommendation |
|---|---|---|
| API before app (deploy order) | Hosted API, Play Store release | Deploy the API first, then the app that needs it, for every release. The notice row above is one case of it. |
| Google sign-in | `app/src/features/auth/google.ts`, `EXPO_PUBLIC_GOOGLE_WEB_CLIENT_ID`, hosted Supabase Auth | The owner creates the OAuth client in their Google Cloud project (web client, plus an Android client for the package and each signing key) and enables the provider. Without a client id the app shows no Google button. Never tried with a real account. |
| Hosted `max_rows` | Hosted PostgREST settings, `PAGE_SIZE` in `app/src/features/orders/queries.ts` | The app reads orders in pages of 1000 and takes a shorter page for the last one. A hosted `max_rows` under 1000 would silently cut the list: keep it at 1000 or more. |
| Privacy notice | `docs/legal/privacy-notice.md`, `cd app && bash scripts/sync-notice.sh` | `v2` (password, budget on the phone), not reviewed by a lawyer. A change moves the version, both hashes and the app's copy together. |
| App name | `app/app.config.ts` (`name`, `slug`, `scheme`, `package`), copy in the app | Decided on 2026-12-26: Spendish. The released app is `app.spendish` (M4c), development builds `app.spendish.dev`. Open before the first Play Store release: a trademark check; the package id cannot change after it. |
| Second release (M4c) | `docs/ops/release-runbook.md` | 0.1.0 is signed and on the owner's phone (2026-12-28). Open: the APK in the testers' folder, and an update installed over it. |
| Open-source notices: Android libraries (before the Play Store) | `app/scripts/gen-licences.mjs`, `app/src/lib/licences.json` | Settings lists the npm packages from the lockfile, the font, and a list of Android libraries made by hand (AndroidX, Folly, Fresco, Hermes, Kotlin, OkHttp, Skia). Compare that list with Gradle's dependency report before the first Play release. |

Later:

| ID | Where | Recommendation |
|---|---|---|
| Analytics (SP7) | `app/src/lib/analytics.ts`, `POST /v1/events` | `track` does nothing. Events need a change of the notice and a new consent; moved from M4, since a dozen testers can be asked directly. |
| Maestro flows | `app/` | No end-to-end flow runs on a device yet. Start with sign-in, upload, correct and delete, against the local stack. |
| Round-off counts as a fee | `order_children` (`fee_total`) | A round-off is a charge that is no tax and no discount, so `fee_total` includes it and the fees shown are off by that round-off. Decide before the fee X-ray (SP4). |
| "Unknown place" | Parser privacy rule (R21), `app/src/features/orders/` | A restaurant that shares a word with the customer's name is not stored, so the app shows "Unknown place". Ask testers how often; naming it by hand would be a correction field. |
| Guide wording | `app/src/features/settings/` (the guide) | “Invoice” (with a download icon) is the button's name in the Zomato app, reported by the owner on 26 December 2026. The way to past orders stays in general words; look at both again with a tester before the launch, as such names change. |
| Photos that show meat | `app/assets/dishes/` (`roll`, `thali`, `pasta`, `burger`, `noodles`), `MEAT_IN_PHOTO` and `MAYBE_MEAT_IN_PHOTO` in `app/src/lib/dishes.ts` | The first three photos show chicken, fish or mince, so only names that say so get them; "Veg Thali", "Paneer Roll" and "Penne Arrabbiata" get the plain plate. The burger and noodles photos do not show whether there is meat, so vegetarian names ("Veg Burger") get the plain plate too. Add meat-free photos (with licence records) and the rule can go. |
| Dish library page | `docs/design/m3/dish-library.html` | Copied by hand from the category rules and the photo manifest. Generate it, or drop it, the next time photos change. |
| Dish count and combos (M-7) | `app/src/lib/summary.ts`, `app/src/features/orders/OrderBill.tsx`, `app/src/features/upload/batchResult.ts` | Three counts, three rules: Home leaves out the parts of a combo, the order page counts every line, Upload done counts only lines of kind `item`. No parser produces parts yet; decide with the Swiggy parser (SP2). |
| Orders on the phone | `app/src/lib/queryClient.ts` | Decided for M3: orders already loaded are readable offline only while the app is open. After a restart without a connection there are none, though spec 7.10 says cached data stays readable. Keeping them on the phone is a privacy decision (encryption, lifetime, the notice): take it to the owner first. |
| supabase-js v3 | `app/src/lib/supabase.ts` (`lock: processLock`) | v2 marks the option deprecated but still honours it, and sign-out and the offline start were built and checked with it. v3 removes it: drop it with that upgrade, then repeat the sign-out and expired-token checks on a phone. |
| `expo-build-properties` | `app/app.config.ts` | Listed without options, so it changes nothing. Remove it with the next native change; the measuring build does not use it either. |
| Opening film on Android 7 to 11 | `app/src/features/launch/LaunchFilm.tsx` | Not seen on a phone older than Android 12: the plate might blink for a frame or two as the splash screen hands over. Look at it on such a phone or an emulator before the Play Store release. |
| Colour-literal rule | `app/eslint.config.js` | It finds hex, `rgb()` and `hsl()` strings, not named colours ("red") or a colour inside a longer string. Widen it if one slips through. |

## Asked for by testers (2026-12-29)

| Wish | What the invoices allow |
|---|---|
| Spending by city (somebody orders in two) | Possible without the customer's address: an order's restaurant is in the same city, and the restaurant's address ends in it. Read only the city, from a list of known cities, into `merchants.city` (exists, always null today); decide what is kept in the privacy notice first. |
| Which coupons were used, and how | No invoice prints a coupon's name (none of 78). Only each dish's discount in rupees is there. So: how much discounts saved, per order, month and restaurant. |

## Spec leftovers (`docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md`)

| ID | Where | Recommendation |
|---|---|---|
| Spec / pipeline | `parse_document` in `api/src/app/parsers/pipeline.py` | Decided (M2 design 7.4 and 8, foundation A8): "no snapshot implies needs_review" is not a rule. M2a records the reason in `snapshot_status`, and a `skipped_wrapped_name` invoice stays `parsed`. What stays open is only how the app shows a skipped snapshot to the user (not built in M3). |

## Operations and tooling hand-offs from M2a

| ID | Where | Recommendation |
|---|---|---|
| Hosted login role | Hosted Supabase project (M4 ops step) | `fsa_api` is a NOLOGIN group role. Each hosted environment needs its own member login role (`create role ... login in role fsa_api` with a strong password), created outside the migrations. Never reuse the local `fsa_api_local` role. The jobs need a second login in `fsa_jobs` (M2c-2: `create role ... login in role fsa_jobs`), never the API's: only `fsa_jobs` may run the audit purges, and the API's login must stay out of it. Never reuse `fsa_jobs_local`. |
| Seed on hosted | `supabase/seed.sql`, `supabase db push` | Never run `--include-seed` (or the seed) against a hosted project: the seed creates a login role with a published password. The seed refuses to run unless TLS is off and the JWT secret is the CLI's local default, but do not rely on that guard. |
| Branch protection | GitHub repository settings (before the first merge) | `scripts/check-migrations-immutable` compares against the merge-base with `origin/main`, so a direct push to `main` cannot be checked. Turn on branch protection on `main` (pull requests required, CI required) so applied migrations stay immutable. |
| Gate needs Docker | `scripts/check`, `.github/workflows/ci.yml`, lefthook pre-push | The gate now runs the database section (reset, pgTAP, drift diff, immutability) and needs Docker Desktop running; the run on 2026-12-26 took 46 minutes on the owner's laptop. CI and the gate start the same services through `scripts/start-supabase`: the database, auth (gotrue), storage, the HTTP gateway (Kong, which the db-marked API tests reach for the JWKS, the Auth admin API, Storage and PostgREST) and PostgREST, and excludes every other service (`api/tests/repo/test_start_supabase.py` pins this). The full stack fails its health check on a laptop with about 1 GB of free memory, so the script waits for the services itself, at most 3 minutes. The drift diff is scoped to `public,storage,auth`, so role attributes are covered by pgTAP 001 only. |
| Refused-token limit behind the real front end (M4b) | `api/src/app/api/auth_failures.py` | The trial on Render (2026-12-27) showed the client's address in `CF-Connecting-IP`, which a client cannot send itself (403); the code uses it. Open: the real API answers 429 after 20 refused tokens a minute, and another network is not affected. |
| Limits at the network's edge (SP7) | Load balancer | They need a paid load balancer. Until then the instance cap, the per-user limits and the refused-token limit apply. |
| Parser isolation on the hosted service (M4b) | `api/src/app/parsers/isolation.py`, Render | M4a refuses sockets, programs and reading other processes in the worker, and CI checks it in the image. The trial on Render shows whether its kernel accepts the filter: without it every parse fails. |
| Hosted password policy (deploy check) | hosted Auth settings, `supabase/config.jsonc` | Locally a password has 8 characters or more, is changed only soon after signing in, and with the current one. Set the same on the hosted project (`docs/ops/deploy-runbook.md`, 1.5) and check there that the free plan has these settings and the "before user created" hook. |
| Unproven accounts | `auth.users` | An account whose email was never proven stays for good. Remove those older than a week in a daily job. |
| First hosted `db push` | Hosted Supabase project (M4 ops step) | Hosted privileges differ from local. Verify that the migration role (`postgres`) can run `grant authenticated to fsa_api ... with set true`, insert into `storage.buckets`, and revoke USAGE on schema `public` from PUBLIC. Reading the push output is not enough: re-run the grant and bucket checks of pgTAP 001 and 004 against the hosted database. |
