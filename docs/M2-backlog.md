# M2 backlog: items still open after M2a

The M1 final review (branch `feat/m1-parser`) sorted every open finding into (a) fix now,
(b) carry to M2, (c) drop. M2a (branch `feat/m2a-data-foundation`) closed most of the (b) items
(snapshot format freeze, P1, tooling, sandbox, redaction and label hygiene, spec leftovers) and
they were removed from this file. What is left, plus the hand-offs M2a created for M2b and M2c,
is below. Line numbers are as of the M1 final fix wave and may have moved.

**BLOCKING** items must be done before the first snapshot is persisted to the database. None is
left: I2 was closed by M2b Task 8.

## Snapshot persistence

| ID | Where | Recommendation |
|---|---|---|
| I2 (persistence): **done (M2b Task 8)** | `api/src/app/db/ingest.py`, `api/src/app/parsers/pipeline.py` (`ParseOutcome.snapshot_status`), `supabase/tests/003_functions_test.sql` | M2a added the trigger `snapshot_requires_stored_status` (a snapshot row only for a `stored` invoice of the same user) and the trigger that keeps `snapshot_status` at `stored` while a snapshot exists. M2b Task 8: `ingest` stores `snapshot_status` on the invoice row first, then writes the `invoice_snapshots` row (sealed under the user's DEK, AAD `invoice_id\|user_id\|dek_id`) only when `ParseOutcome.snapshot` is set; nothing else creates one. Still open for the re-parse job (M2c or later): delete the snapshot before changing `snapshot_status`, and an invoice with no snapshot can only be re-parsed while its PDF is retained (30 days); surface that to the user. |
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
| T8R key id (M2b DEK / encryption key id column) | `user_keys`, `invoice_snapshots`, Storage blobs (M2b) | **Done (M2b Task 5).** Forward migration `20261212165110_user_keys_dek_id.sql` adds `user_keys.dek_id uuid not null default gen_random_uuid()`, unique. Blobs are sealed by `app.crypto.envelope` as `FSA1` + nonce + AES-256-GCM ciphertext and tag, with AAD `invoice_id\|user_id\|dek_id`; the DEK is wrapped with AAD `dek\|user_id\|master_key_id`. A master-key re-wrap changes only `wrapped_dek` and `master_key_id`, never an AAD. One DEK per user, so no per-blob key id is needed; the `FSA1` header versions the format. |
| T8R pin time (M2c feedback pin timestamp) | `parse_feedback` (M2c) | The 60-day feedback-pin cap (M2 design 7.9) needs a pin timestamp; add a nullable column in a forward migration with `POST /v1/feedback` pinning. |
| T9R retry-safe audit | `consent_audit` writers (M2c: `DELETE /v1/me`, consent withdrawal) | The append-only trigger refuses any change to a set `account_deleted_at` or `withdrawn_at`, so a retried write raises 23001. Every writer must add `and account_deleted_at is null` (likewise `and withdrawn_at is null`) to its `UPDATE`; a retry then updates 0 rows. Pin this in the M2c integration test (run the delete flow twice). |
| T9R audit purge | `consent_audit` 3-year retention (M2c) | The trigger refuses every DELETE, so the "3 years after the last event" purge (foundation 7.7) is impossible today. In a forward migration, `create or replace` the trigger function to allow DELETE only when `current_user` is the table owner (reached through a SECURITY DEFINER purge function owned by postgres and granted to the jobs role only) and `greatest(granted_at, withdrawn_at, account_deleted_at) < now() - interval '3 years'`. Never gate it on a GUC: fsa_api could set one. |
| R21 name clear (M2c) | `merchants.name_raw`, `api/src/app/db/merchants.py` (M2c owner tooling) | The owner keeps the 2-user threshold (R21 unchanged), so two colluding accounts can squat a merchant's published name, and R21 never overwrites it. Add an owner-only command or admin path that clears a published `merchants.name_raw`; after a clear, the R21 rule can publish a name again. Every clear is audited (who, when, which merchant, the old name), and the path is never exposed to clients (no client grant, no `/v1` endpoint). The clear takes `FOR NO KEY UPDATE` on the merchant row (the lock `upsert_merchant` takes before publishing), so it cannot interleave with a concurrent publish. |
| R21 Indic joiners | `api/src/app/db/merchants.py` (`_UNSAFE_CATEGORIES`), `public.merchant_name` domain | The merchant-name rule refuses every Cf character, including ZWJ (U+200D) and ZWNJ (U+200C), which some legitimate Indic names need. Such a name is never reported or published (fail closed); the user's own order still keeps the printed name in `orders.merchant_name_raw`. Revisit with a script-aware rule (joiners allowed only between letters of one Indic script) if real invoices show such names. |
| m9 | `samples/invoices/` (gitignored) | Grow the real sample set beyond 5 invoices from one city and one month: other cities, an unregistered restaurant, discounts, packaging, pay-on-delivery, multi-page tables, and Swiggy for SP2. Every new layout gets a hand-written golden and is added to `KNOWN_FINGERPRINTS` deliberately. |

## Spec leftovers (`docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md`)

| ID | Where | Recommendation |
|---|---|---|
| Spec / pipeline | `parse_document` in `api/src/app/parsers/pipeline.py` | Decided (M2 design 7.4 and 8, foundation A8): "no snapshot implies needs_review" is not a rule. M2a records the reason in `snapshot_status`, and a `skipped_wrapped_name` invoice stays `parsed`. What stays open is only how the app (M3) shows a skipped snapshot to the user. |

## Operations and tooling hand-offs from M2a

| ID | Where | Recommendation |
|---|---|---|
| Rate limit isolation | `public.take_rate_limit` (M2b callers) | It is atomic only under READ COMMITTED (the default). Call it in its own short transaction at that isolation level; REPEATABLE READ or SERIALIZABLE raises 40001 under concurrency. Use the default isolation in M2b's concurrency test. |
| Hosted login role | Hosted Supabase project (M4 ops step) | `fsa_api` is a NOLOGIN group role. Each hosted environment needs its own member login role (`create role ... login in role fsa_api` with a strong password), created outside the migrations. Never reuse the local `fsa_api_local` role. |
| Seed on hosted | `supabase/seed.sql`, `supabase db push` | Never run `--include-seed` (or the seed) against a hosted project: the seed creates a login role with a published password. The seed refuses to run unless TLS is off and the JWT secret is the CLI's local default, but do not rely on that guard. |
| Branch protection | GitHub repository settings (before the first merge) | `scripts/check-migrations-immutable` compares against the merge-base with `origin/main`, so a direct push to `main` cannot be checked. Turn on branch protection on `main` (pull requests required, CI required) so applied migrations stay immutable. |
| Gate needs Docker | `scripts/check`, `.github/workflows/ci.yml`, lefthook pre-push | The gate now runs the database section (reset, pgTAP, drift diff, immutability) and needs Docker Desktop running; a full run takes about 4 to 5 minutes. CI starts only the db, auth and storage services and is unverified until the first push. The drift diff is scoped to `public,storage,auth`, so role attributes are covered by pgTAP 001 only. |
| Hosted password policy | `supabase/config.jsonc` (`minimum_password_length` is 6), hosted Auth settings (M4) | Local config keeps the CLI default of 6. Before launch, set the hosted auth minimum password length well above 6, or disable password sign-in if only email OTP is used. |
| First hosted `db push` | Hosted Supabase project (M4 ops step) | Hosted privileges differ from local. Verify that the migration role (`postgres`) can run `grant authenticated to fsa_api ... with set true`, insert into `storage.buckets`, and revoke USAGE on schema `public` from PUBLIC. Reading the push output is not enough: re-run the grant and bucket checks of pgTAP 001 and 004 against the hosted database. |
