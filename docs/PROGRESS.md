# Progress log

## 2026-12-06 - M1 started
- Sub-project 1, milestone M1 (Zomato invoice parser + CLI) begun on branch `feat/m1-parser`.
- Task 1: repo bootstrap, `api/` uv package (Python 3.13), quality gate `scripts/check`, git hooks, CI.

## 2026-12-06 - Task 7: Zomato layout, labels, golden-set helper
- Added `docs/parsers/zomato-layout.md`, `app.parsers.zomato.labels`, and `app.tools.label_helper` (+ `app.tools.expected.ExpectedInvoice`, reused later by the scorecard).
- Real-invoice validation pending (owner has no Zomato invoices); parser is provisional (R8).

## 2026-12-06 - Task 9: Zomato merchant tax-invoice parser
- Added `app.parsers.zomato.merchant_invoice.ZomatoMerchantInvoiceParser` (`zomato-merchant-1.0.0`), registered in `default_registry`.
- Parses all 12 synthetic fixtures exactly (golden match, sandboxed and in-process); damaged documents go to review, never guessed.
- Platform-fee invoices are detected and refused with `unsupported_invoice_type` (Task 10 moved to SP2).
- `known_fingerprints` = synthetic fixtures only (provisional, R8); `tests/real/test_real_samples.py` skips loudly until real samples exist.

## 2026-12-06 - Task 9R: parser adapted to the real Zomato layout
- Owner provided 5 real Zomato invoices (gitignored). Real layout: one PDF = merchant invoice (page 1) + Eternal platform-fee invoice (page 2) for one order.
- `docs/parsers/zomato-layout.md` rewritten from the samples (no real data; facts marked n/5).
- New `app.parsers.zomato.invoice.ZomatoInvoiceParser` (`zomato-invoice-2.0.0`, replaces `merchant_invoice`): `combined` doc kind, grand total = merchant Total Value + platform Total, rounding-aware cross-checks (`checks.py`), "N x"-anchored items (`tables.py`), `ChargeKind.PAYMENT_FEE`.
- Synthetic fixtures rebuilt to mirror the real layout (10 fixtures). All 5 real samples parse with status `parsed` and match hand-written goldens (kept next to the samples, gitignored).
- Platform-only documents are refused (`unsupported_invoice_type`); merchant-only documents parse as `merchant_tax_invoice`.

## 2026-12-06 - Task 9R fix round 1 (review findings, ruling R19)
- Redaction: header allow-list above each table (`HEADER_LINE_PATTERNS`) plus a per-part block-start check (`redaction_verified`); a part without its own customer block is flagged and no snapshot is stored. Block closing lines (place of supply) are reduced to their label.
- Tables: numbers must sit at the vertical middle of their row (stray notes are flagged, not glued); quantities must be whole numbers >= 1; CGST = SGST per row.
- Only charge labels seen in real samples are mapped; the order-ID redaction exemption is the exact settled-sentence form only.
- Rounding residuals become one derived `round_off` charge ("rounding (derived)"); `validate_arithmetic` is exact again.
- Merchant state derived from the GSTIN state code (`app.parsers.gst`, official table). Parser version `zomato-invoice-2.1.0`.
- Fixtures print the dominant real platform settled form (no ₹ inline); local-only real-file PII test in `tests/real`.

## 2026-12-06 - Task 9R fix round 2 (re-review findings, ruling R20)
- Redaction config is now an explicit `AllowList` (header lines, header fields, footer lines, two-column rule); the restaurant address is no longer kept.
- A header field printed with an unfit value (malformed GSTIN, 13-digit FSSAI, "NA") becomes a label stub and is flagged `missing_field`; GSTIN format shared with `app.parsers.gst` (upper case only).
- Every page must carry its table header and its own customer block (a reworded platform header is flagged, no snapshot).
- Footer allow-list below each table; the operator communication address is dropped. Settled sentences match their exact printed wording.
- Real-sample PII test also collects words from every non-allow-listed line and wrapped owner lines.

## 2026-12-06 - Task 9R fix round 3 (re-review findings, ruling R21)
- Spec: shared `merchants.name_raw` is published only after 2 or more users report the same name for a (platform, GSTIN/FSSAI) key (R21, binding for M2).
- Redaction: a free-text field (restaurant name) is stubbed when it shares a word of 3+ characters with the printed customer name or wraps onto a next line; both are flagged `missing_field`.
- Every page needs exactly one totals row, matched by shape (label + amounts only); a drifted totals label is flagged and no snapshot is stored.
- Settled sentences and the `₹` line are fixed footer lines, exempt from the word-gap rule; the settled amount must be amount-shaped (`money.PRINTED_AMOUNT`).
- A missing GSTIN or FSSAI line is `missing_field`. Parser version `zomato-invoice-2.2.0`.
- Fixtures print every real footer line (fake operator identifiers) and the real 7 pt settled gap; the real-sample PII test no longer lets restaurant-name words excuse a customer word.

## 2026-12-07 - Task 9R fix round 4 (re-review findings, ruling R22)
- A line under the restaurant name ends it only if it starts something known (header line, block start, field label or `labels.KNOWN_HEADER_LABELS`); any other line, colon or not, is read as a wrapped name: stub + `missing_field`.
- One shared tokeniser (`app.parsers.words`) for the shared-name check and the real-sample PII test; it sees Devanagari words whole (vowel signs and virama included).
- Totals rows need exactly 4 amounts with paise (`redaction.TableEnd`); a stray number on the totals line fails closed with no snapshot.
- Spec: the user-owned merchant name lives in `orders.merchant_name_raw` (under RLS) until R21 publishes a shared `merchants.name_raw`.
- Fixture word-gap test uses a bound per region (header 3.3 + 0.5 pt, footer 7.0 + 0.5 pt). Parser version `zomato-invoice-2.3.0` (later bumped to 2.3.1 in the final fix wave).

## 2026-12-07 - M1 complete (Zomato invoice parser + CLI)
Branch `feat/m1-parser`. Quality gate (`bash scripts/check`) passes: format, lint, pyright strict, 849 tests passed (3 POSIX-only skips) with 99.86% coverage (floor 95% branch on `app.parsers`), real-sample scorecard gate, gitleaks (no leaks). All 45 commits are signed with no AI attribution.

**Delivered**
- Tooling: uv/Python 3.13 package in `api/`, `scripts/check` single quality gate, lefthook git hooks (Conventional Commits, signed-push check), CI workflow, Dependabot.
- Parser package `app.parsers`: money/time/GST helpers, document model, redaction (redacted snapshot or none), validation, confidence, registry, pipeline.
- Sandbox: PDF parsing runs in a resource-limited child process with a 15 s timeout, memory cap, output cap and process-tree kill (Linux limits verified in Docker).
- Zomato COMBINED invoice parser `zomato-invoice-2.3.1`: merchant tax invoice (page 1) plus platform-fee invoice (page 2) for one order. The platform-fee page is parsed inside COMBINED; a standalone platform-only PDF is refused with `unsupported_invoice_type` (Task 10 superseded).
- Scorecard gate (`app.tools.scorecard --gate`), run by `scripts/check`, and the `fsa-parse` CLI.

**Scorecard on the real samples** (5 samples): order ID 5/5, grand total 5/5, item fields 70/70, charge precision and recall 100%.

**History.** The first build (Tasks 7-9) used synthetic invoices because the owner had none (R8). The parser was rewritten (Task 9R, R15) after the owner supplied 5 real invoices; synthetic fixtures were rebuilt to mirror the real layout with fake data.

**Known limitations**
- Image-only (scanned) PDFs are unsupported.
- The 5 samples are from one city over two months, so any new layout fails closed to `needs_review`.
- IGST, delivery fee, tip, add-ons and fractional quantities have not been seen yet.

**Task 0 invoice download time:** not measured.

**Next:** M2 (backend + database). Carried-over items, including the BLOCKING snapshot-persistence items, are in `docs/M2-backlog.md`.

## 2026-12-07 - PR #1 review fixes (CI and CodeRabbit)
- CI: the gitleaks job gets `pull-requests: read` (it lists the PR's commits); both jobs pass on Linux.
- Parser `zomato-invoice-2.3.2`: a second merchant or platform table header flags the invoice and keeps no snapshot (closes the R26 multi-page gap); redaction keeps only a known PDF producer; the name tokeniser NFC-normalises; money accepts only consistent Western or Indian digit grouping.
- Sandbox: a worker that cannot start is a `pdf_unprocessable` outcome, not an exception.
- Tools: one bounded PDF read (`read_pdf`) for the CLI, scorecard and label helper; the CLI skips parsing a duplicate; the label helper leaves `new_fingerprint` out of goldens; an unreadable golden fails only its own file.
- Gate: `scripts/check` checks the 95% branch-coverage floor on its own; the signed-push check excludes only commits the destination remote already has.

## 2026-12-08 - M2a Task 3 (snapshot status, wrapped-name rule)
- `ParseOutcome.snapshot_status` (`stored`, `skipped_unverified_redaction`, `skipped_unplaced_line`, `skipped_wrapped_name`) says why a snapshot was skipped; `fsa-parse` reports it in JSON and CSV. Parser `zomato-invoice-2.4.0`.
- An item name joined from a continuation line that does not look like part of a dish name keeps no snapshot (the line could hold a customer instruction); it adds no review reason.
- P1: 0 of 5 real samples skip their snapshot for wrapped names (5 stored, 0 other skips; all 5 `parsed`). The first, broader rule skipped 2 of 5.
- P1 narrowed by owner decision 2026-12-08: a wrapped name blocks the snapshot only if a continuation line does not look like part of a dish name.

## 2026-12-08 - M2a complete (data foundation)
Branch `feat/m2a-data-foundation`. Quality gate (`bash scripts/check`) passes: format, lint, pyright strict, 1020 tests passed (3 POSIX-only skips) with 99.62% total coverage (parser branch coverage 98.81%, floor 95%), scorecard gate, database section (reset, 289 pgTAP tests, drift diff, migration immutability), gitleaks (no leaks). A full gate run takes about 4 to 5 minutes and needs Docker Desktop.

**Delivered**
- Local Supabase (CLI 3.5.0 pinned, `supabase/config.jsonc`) with `npm run db:start|stop|reset|test`.
- Snapshot format v1 (`docs/parsers/snapshot-format.md`): `schema_version`, strict `from_json`, rounded coordinates, committed fixture.
- `ParseOutcome.snapshot_status` and the P1 wrapped-name rule; parser `zomato-invoice-2.4.0`.
- Parser hygiene: one shared "label: value" helper, whole-label block starts, ZWJ/ZWNJ as word characters.
- Sandbox worker starts isolated (`-I`) in an empty temp working directory.
- Tools cleanup: relative file names, shared console escaping, orphan goldens fail the gate, `--out` checked before parsing.
- Database: 16 tables with row-level security, `fsa_api` NOLOGIN group role with per-table policies (no BYPASSRLS), default privileges that fail closed, 6 forward-only migrations (functions, triggers and the private `invoices` bucket included). Triggers: append-only `consent_audit`, snapshots only for `stored` invoices, atomic `take_rate_limit`.
- pgTAP: 289 tests in `supabase/tests/001`-`004` (grants, RLS, functions and triggers, storage).
- Gate and CI: database section in `scripts/check`, `scripts/check-migrations-immutable`, CI starts the db, auth and storage services; `api/tests/repo` pins the signed-push check and the enum match with the parser.

**P1 measurement on the 5 real samples (counts only):** 5 stored, 0 skipped for wrapped names, 0 other skips, all 5 `parsed`. The first, broader rule skipped 2 of 5, which is why the owner narrowed it.

**Known limitations**
- The wrapped-name check is a heuristic that narrows P1 and does not close it.
- CI for the database section has not run yet (no push so far).
- No data is written yet: the upload pipeline and encryption are M2b, data rights and jobs are M2c.

**Next:** M2b (upload pipeline). Open items and M2a hand-offs are in `docs/M2-backlog.md`.

## 2026-12-13 - M2b complete (upload pipeline)
Branch `feat/m2b-upload-pipeline`. Quality gate (`bash scripts/check`) passes: format, lint, pyright strict, OpenAPI freshness, database section (reset, 326 pgTAP tests in 6 files, no schema drift, migrations immutable), 1424 tests passed and 3 skipped (POSIX-only) with 0 warnings, scorecard gate, gitleaks (no leaks). Branch coverage per package: `app.parsers` 98.81% (floor 95%), `app.api` 98.61%, `app.db` 100%, `app.crypto` 100%, `app.storage` 100% (floor 90%). A full gate run takes about 10 minutes, most of it the sandboxed parses in the upload tests.

**Delivered**
- FastAPI app factory with settings that refuse to start half-configured, structured JSON logs with request IDs and a redaction filter, the error model, `/v1` routers behind the `X-App-Version` gate, and `api/openapi.json` checked for freshness. `/docs`, `/redoc` and `/openapi.json` are served only with `EXPOSE_API_DOCS=true` (local).
- JWT verification against the Supabase JWKS (asymmetric algorithms only), tombstone check, `auth_failed` security events.
- `POST /v1/consent` (HMAC-pseudonymised audit, 10 per hour) and the consent guard.
- Rate limits through `take_rate_limit` on the request's autocommit connection (uploads 30 per hour, rejected ones count).
- Envelope encryption (`app.crypto`): one DEK per user, wrapped by a master key with AAD `dek|user_id|master_key_id`; blobs `FSA1` + nonce + AES-256-GCM with AAD `pdf|invoice_id|user_id|dek_id` (PDF) or `snapshot|invoice_id|user_id|dek_id` (snapshot), domain-separated since the M2b final review; master-kid re-wrap path.
- Encrypted invoice store (`app.storage`) on the private bucket; the bucket takes sealed bytes up to the 5 MiB cap plus the seal overhead.
- Merchant upsert with the R21 2-user name rule, a 100-character and Unicode-category bound (in code and in the `merchant_name` domain) and a publish lock.
- Ingest in one READ COMMITTED transaction (order merge, children, totals, sealed snapshot), fault-injected at every step.
- `POST /v1/invoices`: streamed 5 MiB cap, `%PDF-` check, idempotent `(user, sha256)` claim with an `uploaded_at` claim token fencing stale re-claims, admission gate, async parse limiter, per-user in-flight cap of 2, a blob path per upload attempt (`{user_id}/{invoice_id}/{attempt}`, so no attempt can delete another's blob), and a recovery that never leaves a partial order; a blob no row names is left for M2c's orphan sweep.
- Log-privacy test over a PII-laden synthetic upload; real samples uploaded end to end and read back through PostgREST with the owner's token.
- Threat model: `docs/security/threat-model.md`.

**Real samples (counts only):** 5 of 5 upload and read back equal to their goldens; scorecard item fields 70/70.

**Known limitations** (details and owners in the threat model and `docs/M2-backlog.md`)
- The master key and the service-role key live on the API host.
- The P1 wrapped-name rule is a heuristic; the parser worker has no OS network sandbox.
- No auth-failure rate limit (each bad token costs one insert); R21 name squatting is possible until M2c's owner-only clear command.
- CI for the database section and the upload tests has not run yet (no push so far).

**Next:** M2c (data rights and jobs). Open items and hand-offs are in `docs/M2-backlog.md`.

## 2026-12-19 - M2c-1 complete (data rights)
Branch `feat/m2c1-data-rights`. Quality gate (`bash scripts/check`) passes: format, lint, pyright strict, OpenAPI freshness, database section (reset, 366 pgTAP tests in 8 files, no schema drift, migrations immutable), 1700 tests passed and 3 skipped (POSIX-only), scorecard gate, gitleaks (no leaks). Branch coverage per package: `app.parsers` 98.81% (floor 95%), `app.api` 97.37%, `app.db` 97.86%, `app.crypto` 100%, `app.storage` 94.44%, `app.config` 100%, `app.identity` 100% (floor 90%); total statement + branch coverage 99%. A full gate run now takes about 20 minutes (the pytest section about 18), most of it the sandboxed parses in the upload, deletion and data-rights tests.

**Delivered**
- Layering (backlog M6): `app.config` (settings, key maps, app versions, service HTTP settings) and `app.identity` (`Caller`, subject hashes under every HMAC key, the Auth admin client); `pool_of` in `app.api.state`. No module under `app.db`, `app.crypto`, `app.storage` or `app.config` imports `app.api` or `fastapi` (`tests/repo/test_layering.py`).
- `GET /v1/me/export`: catalog-driven (`EXPORT_REGISTRY` must match every `public` table with a `user_id`, or the export fails closed), decrypted redacted snapshots, the merchants the orders name, this account's own `consent_audit` rows, the account email Auth holds now, and the list of held PDFs; no key material.
- `DELETE /v1/me`: recent sign-in (`amr` within 5 minutes, else 403 `reauth_required`), no consent needed, rate limit charged before the Auth read, five idempotent steps (tombstone with the one `account_deleted` event, consent-audit mark, crypto-shred, Storage prefix delete, Auth user delete), each finished by a retry after a fault at any step.
- `GET /v1/invoices/{id}/pdf` (held PDFs only, one SQL predicate `public.pdf_held_until`, `pdf_viewed` event), `POST /v1/feedback` with 60-day PDF pins (`parse_feedback.pinned_at`), `PATCH /v1/orders/{id}` corrections audited per field (`orders.corrected_at`; ingest keeps a corrected order's children), `DELETE /v1/orders/{id}`, and `DELETE /v1/invoices/{id}` with a rebuild of the order from the next source (snapshot replay or held-PDF parse, applied in one transaction after a re-check).
- New error codes `reauth_required`, `pdf_not_available`, `invoice_processing`; new rate buckets and security events; `Cache-Control: no-store` on every new route.
- M2b re-review Minors: a re-claim never shares a claim token at one instant (m1); a failed parse takes the profile lock (m2).
- Two forward migrations (feedback pin time and the held-PDF functions, `fsa_api`-only; `orders.corrected_at`) with pgTAP `007` and `008`.
- Tests over the whole catalog (`tests/api/test_data_rights.py`: export, deletion with a fault after each step, an IDOR sweep of every new route) and the log-privacy test extended to every new route.
- Threat model section 2.11 and the M2c-2 hand-offs in `docs/M2-backlog.md`.

**Real samples (counts only):** scorecard item fields 70/70; 5 of 5 order IDs and grand totals match.

**Known limitations** (details and owners in the threat model and `docs/M2-backlog.md`)
- Supabase Auth lets a client change its email; `consent_audit` rows hashed under an old address are missed by the export and the deletion (decision open for M2c-2 or launch).
- An interrupted deletion finishes only on the user's retry until M2c-2's `finish-deletions`; leftover blobs wait for `sweep-orphans`.
- The hosted Storage must support list-v2 (deploy-time check).
- CI has not run yet (no push so far).

**Next:** M2c-2 (jobs: `finish-deletions`, `purge-pdfs`, `reparse`, `sweep-orphans`, `reset-stuck`). Open items and hand-offs are in `docs/M2-backlog.md`.

## 2026-12-22 - M2c-2 complete (jobs and privacy docs); M2 complete
Branch `feat/m2c2-jobs`. Quality gate (`bash scripts/check`) passes: format, lint, pyright strict, OpenAPI freshness, database section (reset, 480 pgTAP tests in 14 files, no schema drift, migrations immutable), 1952 tests passed and 3 skipped (POSIX-only), scorecard gate, gitleaks (no leaks). Branch coverage per package: `app.parsers` 98.81% (floor 95%), `app.api` 97.22%, `app.db` 97.70%, `app.crypto` 100%, `app.storage` 94.12%, `app.config` 100%, `app.identity` 100%, `app.jobs` 92.59% (floor 90%); total statement + branch coverage 99%. The pytest section now takes about 31 to 35 minutes on this machine.

**Delivered**
- `fsa-jobs` (`app.jobs`, never importing `app.api`): one runner for every command (per-command advisory lock, one injected clock, a short READ COMMITTED transaction per item, `--dry-run`, `--batch-size`, one JSON summary line, exit 0/1/2, a `job_run` security event when data changed).
- Jobs: `reset-stuck`, `sweep-orphans` (spares in-flight uploads by age), `purge-pdfs` (`public.pdf_held_until`, the 60-day pin cap), `purge-failed` (90 days), `purge-security-events` (1 year), `purge-consent-audit` (3 years after the last event), `finish-deletions`, `replay-deletions` and `purge-deletion-ledger`, `reparse` (never touches a corrected order, never takes a worse parse, stores a new snapshot from a held PDF), `rewrap-keys`; owner tools `resolve-feedback`, `clear-merchant-name`, `inactivity-report`.
- Database: the `fsa_jobs` role (member of `fsa_api`; the only role that may run the audit purges), `security_events` append-only for the API with a `details` column (a JSON object of at most 2 KB), the `consent_audit` purge trigger, the private `deletion-ledger` bucket, `account_subject_hashes`, `parse_feedback.resolved_at`; six forward migrations with pgTAP `009`-`014`.
- Email change (threat model 2.11 residual) closed: re-consent on a new address, per-hash windows, consent recorded only under the email Auth holds now (a stale token gets 401).
- The deletion ledger: `DELETE /v1/me` and `finish-deletions` record each deletion in the private `deletion-ledger` Storage bucket; `replay-deletions` deletes again what a restore brings back. Storage keeps its metadata in the project's database, so a restore most likely rewinds the ledger too; M4 moves it out of the Supabase project.
- Documents: the draft privacy notice `docs/legal/privacy-notice.md` (`v1-draft`, its SHA-256 in `api/.env.example`, pinned by `api/tests/repo/test_privacy_notice.py`), `docs/legal/processors.md`, `docs/security/breach-runbook.md`, `docs/ops/jobs-runbook.md`; threat model sections 2.12 and 2.13; backlog closed out for M2.

**Known limitations** (details and owners in the threat model and `docs/M2-backlog.md`)
- The notice is a draft with placeholders (grievance address, legal name, backup window); it needs the owner's details and a review before staging.
- Deploy checks before the first hosted deploy: list-v2 with `created_at`, the Storage duplicate-put answer for the ledger, and that a database restore does not rewind Storage.
- Inactivity is reported, not enforced (warning email and deletion at M4). No scheduler is set up yet (M4).
- CI has not run yet (no push so far).

**M2 is complete.** **Next:** M3 (the Android app). Open items, deploy checks and owner placeholders are in `docs/M2-backlog.md`.

## 2026-12-26 - M3 code complete (Android app); phone checks open
Branch `feat/m3-android-app`, with Task 12 part A on `feat/m3-task-12`. Every screen is built and reviewed. What was measured, and what was not, is listed below.

**Last full gate** (`bash scripts/check` by the pre-push hook, 26 December, at d80969a): passed in 47 minutes; 2013 Python tests and 3 skipped, 1291 app tests in 76 suites (97.42% statements, 93.92% branches), no leaks. CI and both APK builds passed as well.

**The full gate before it** (`bash scripts/check`, 26 December, on the finished code at 43db83d): 2013 Python tests passed and 3 skipped (POSIX-only), 480 pgTAP tests, no schema drift, the scorecard at 100%. It stopped at the generated-types check, because the Supabase CLI could not reach the local database in time; b46e1d3 lets it try three times. That check and the rest of the gate were then run by hand: 1197 app tests in 71 suites (97.27% statements, 93.46% branches), no leaks. The pre-push hook runs the whole gate again before anything reaches GitHub.

**Delivered**
- `app/`: an Expo 58 Android app (React Native 0.88, TypeScript strict) that reads Supabase directly under row-level security and writes only through the API.
- Welcome, "Your data" with the bundled privacy notice, sign-in with a 6-digit email code (Google is built, and hidden until a client id is set).
- Home (month total, spend chart, dishes, calendar, orders) and Order (the bill, corrections, a problem report that keeps the PDF only on request, the original PDF, delete).
- Upload: a queue that goes through many files one at a time, survives restarts, waits out rate limits and lost connections and never sends a file under another account; PDFs shared from other apps; the Upload done summary.
- Settings: export, account delete with a fresh sign-in, sign-out, the notice, the guide for getting invoices. Orders already loaded stay readable offline while the app is open.
- The approved look: path-traced 3D frames, Skia visuals and 64 licensed dish photos (1.49 MB). Every animation follows Reduce motion and the low-memory switch.
- API: the upload limit went from 30 to 120 per user per hour, because first uploads bring 100 or more invoices.
- CI: the Android release build, and a debug APK for the owner's phone.
- After the final review and the security review: a screen of its own when something fails to render, with Settings still in reach; the notice, sign-out and account delete on the update screen (`DELETE /v1/me` asks for no app version); plain names for values this app does not know; the upload queue goes on as soon as the connection is back; no answer is kept in the phone's HTTP cache; nothing goes along to a new phone.
- Task 12 part A: numbers that count up on Upload done, plain names for taxes in the correction list, no photo with meat for a name that does not say meat, whole-row switch in the report form, the development gallery removed, one list of Supabase services for CI and the local gate, Dependabot for `app/`, threat model section 2.14.
- After the phone run of Upload and Settings: one upload screen in the stack however many shares come in; a line on Home for files that wait, failed or were left out; drawings that keep their size when the phone's display size changes; a spend curve that never leaves its months; soft lower ends for the visuals.
- The name: the owner chose Spendish (it was a working name, "Thaali", until then). The package id, the link scheme and all copy follow it, so it installs as a new app; the trademark check and the final Play Store id are open.
- The logo: a plate cut in half, with one half moved, makes an S (porcelain and emerald, rendered like the other 3D visuals). It is the app icon, the splash picture and, in one colour, Android's themed icon.
- The opening film: the plate of the splash screen turns, is cut and becomes the logo's S, then Home opens. Once per run of the app, a touch ends it, and Reduce motion or a phone low on RAM leaves it out. The app's own visuals wait until it makes way.

**Seen on the owner's phone (debug build):** onboarding and sign-in (Task 8), Home and Order (Task 9), the design system and the 3D visuals (Tasks 7 and 13). Cold starts, three of each, in a development build that loads its code from Metro (so slower than a release): offline with an expired token 5.8 to 6.6 s in all (2.1 to 2.6 s until the JavaScript runs, then 3.6 to 3.9 s to the first screen); online with a valid token 4.3 to 5.7 s (2.2 to 2.4 s, then 2.1 to 3.3 s). Graphics memory went from 54 to about 160 MB over 13 visits to the gallery and then stayed level; the whole app used 952 to 1,049 MB in visits 7 to 13, and 968 MB 20 s after the last.

**Seen on the owner's phone, 26 December (Task 12 part B, debug build, invented accounts and invoices):**
- Upload and shares: one and eight shares at human pace, a closed app opened by a share, files shared before sign-in, the same file twice (no second order), files that are not a PDF, a connection cut in the middle with the app force-stopped (it went on by itself).
- Export (complete, opens the share sheet), sign-out (nothing left on the phone), a second account (sees nothing of the first), account delete with a fresh and with an old sign-in (403, a new code, then deleted).
- The original PDF: it loads, reaches the phone's "Open with", and its copy is gone on return. No order rows in the HTTP cache; the built manifest has the backup and transfer rules.
- Settings, the guide and Upload at font scales 1.3 and 2.0; Settings, Upload done and Home at 411x891; no moving visual on Upload done under Reduce motion. No crash.
- The Spendish build (87b414d) at 360x792: the logo on the splash screen, the new name in Settings, the guide and the "Can't reach Spendish" messages, and a share handed over again by Android after it had closed the app (no second order, "A PDF was shared before, so it wasn't added again.").
- Account delete took 17 s once: the local Storage container answers its first calls after idling in seconds (4.6 s each). Warm, the whole call takes 1.0 s. To be timed on the hosted project (M4).

**Measured on the owner's phone, 26 December** (OnePlus CPH2585, a release build, the local stack over USB, so without the network of a hosted server):
| | 103 orders, no film (87b414d) | 203 orders, with the film (8344c2c) |
|---|---|---|
| Android's cold start time, six starts | 639 (first), then 414 to 533 ms | 673 (first), then 480 to 533 ms |
| The month's total can be read, three starts | 0.91 to 1.07 s | 2.00 to 2.08 s |
| Scrolling Home, janky frames | 0.31% of 963 | 0.10% of 972 |
| Memory, whole app (PSS) | 221 MB | 255 MB; 281 to 321 MB while opening orders |

- The film was then shortened by 0.14 s, and it now waits (at most 0.6 s) until the first screen is built, after one capture of a debug build had shown an empty dark window between the film and Home. In the release build of that code (d80969a, 203 orders): cold start 455 to 476 ms, six starts; the month's total can be read after 1.80 to 1.92 s, three starts (target: under 2 s); no empty window in two starts into Home and two into Welcome. The dark window was seen only once, so its cause is not proven.
- No leak: over 40 orders opened and left, the allocated native memory stayed at 117 to 124 MB.
- The packed 3D frames load in the release build (Welcome, Upload done, the film). The film goes on from the splash screen without a jump. A shared PDF was added in it, end to end.

**Checked by the owner on the phone, 26 December** (the release build at d80969a, made-up invoices; each confirmed in the API's log):
- Four PDFs in one share from the phone's file app: three new orders, one known file. The same share again made no second order.
- The system file picker: the chosen PDFs became orders.
- The original PDF: opened in a viewer app from its order, and Back led to the app.
- Airplane mode, with no network at all: a chosen PDF waited, and went by itself once the server could be reached again.

**Not measured or not seen yet**
- The start against a hosted server (M4); a phone with 3 GB of RAM: _not measured_
- Low-RAM mode and TalkBack; Order and sign-in at larger fonts: _not checked_
- The connection coming back by itself after airplane mode, with real internet (over USB the test server can be reached in airplane mode too): _covered by a test, not seen on a phone_

**Known limitations** (owners in `docs/M2-backlog.md` and the threat model)
- Zomato only. The notice is a draft; the name's trademark is not checked; there is no hosted environment yet.
- "Veg Thali", "Paneer Roll", meat-free pasta, "Veg Burger" and "Veg Noodles" show the plain plate until those photos are replaced.

**Next:** the open checks above, then the pull request for M3. Hand-offs for M4 are in `docs/M2-backlog.md`.

## 2026-12-26 - Tighter screens, after the owner used the app
- One side margin of 12 on every screen and sheet (it was 20 or 24); corner icons sit on it. On Home the month stands right under the status bar, and the chart runs from margin to margin.
- No scroll bars. The money bar is one slim bar instead of glossy pieces.
- Gradients are drawn by the system, no longer by Skia: once, in a debug build, a dish card had come up without the shade under its name. The cause inside Skia is not known; the shade was there in the starts looked at since.
- Seen on the owner's phone (debug build): Home, Order, Settings, the notice, Upload and the guide with the margin of 12; Welcome, sign-in, consent and the sheets not yet.

## 2026-12-26 - The fuller app: menu, Orders, Dish, Insights, Account
Spec: `docs/superpowers/specs/2026-12-26-app-tabs-design.md`. Branch `feat/app-tabs`.
- A menu on every tab (Home, Orders, "+", Insights, Account) with 3D icons that stand upright.
- Home greets the user and follows the month picked, or all months together; it ends with the five newest orders instead of all of them.
- Orders: search by dish or restaurant, month, order, only over ₹500. Dish: total, saving, price of a plate, where from. Insights: what ordering less often saves, the fees by kind, the weekdays.
- The name is asked once after sign-in, can be skipped, stays encrypted on the phone and goes with sign-out. The privacy notice says so (new hash).
- All item lines and the fees are read now, in pages, not only six months of items.
- Checks: 1,406 app tests with the coverage floor (97% statements, 93% branches), types, lint, formatting.
- Checked on the owner's phone (debug build, 79 made-up orders), also with text at 1.3 times. Fixed there: the page showed below the menu; Continue was under the keyboard on the name step; an earlier month outlined its last day as today; "See all" kept an old search; the order filters did not fit the width; a five-paise round-off had its own fee line; a price that never moved drew a flat chart.
- Owner's wishes of 2026-12-27: everything about a tenth smaller, and no white shine on the "+" (the name's ball keeps it).
- Also theirs of 2026-12-27: every bottom sheet closes when dragged down; a pressed row lights up whole, with round corners; Insights says far more (the month day by day, where it went, dishes to cut down on, fees by size of order, weekdays, records); Home's chart is stacks of glossy 3D plates (chosen from three samples). Checked on the phone, also with text at 1.3 times.
- The screens between the film and Home are new (owner, 2026-12-27, after a sample): Welcome with the name, steps 1 to 3 on top, "We take / We leave out", dishes going round the logo, a 3D envelope, "Open email app", "You're in" for about two seconds, a greeting by name. Gone through on the phone twice (a new and a known account, a wrong code, Back from "Your data"). Fixed there: the links under the code were behind the button while typing; the name field was cut off by two dp. While the dishes go round: 379 frames, none janky (debug build).
- Then, also the owner's wish: the logo is the S of "Spendish" on Welcome, and links are small glass pills everywhere instead of underlined words. Seen on the phone on "Your data", the code and the name step; not yet on the other screens that have links.
- Merged on 2026-12-27 (pull request 25), after the full gate (2,013 API and 1,421 app tests) and CI.
- The release build of 671a11c on the owner's phone (60 made-up orders): cold start 526 to 603 ms signed out and 503 to 611 ms signed in, without the first of each run (929 and 821 ms); one start of 2,170 ms right after the text size was changed. Janky frames while scrolling: Home 4.05% of 518, Orders 0.30% of 658, Insights 0.84% of 711. Memory 385 MB (PSS). Sign-up to Home with a new account and a wrong code; "Open email app" opened Gmail, and coming back found the code step as it was. Sign-up, Home and Settings with text at 1.3 times. Reduce motion: Welcome stands still, and signing in works.
- _Not checked in that build: adding or sharing an invoice, which this branch did not change._

## 2026-12-27 - One comparison for Home and Insights
Branch `fix/home-month-comparison`.
- Home held the running month against all of the month before ("less than November so far"), Insights against the same days of it, so the two showed different amounts. Home now says what Insights says ("less than at this point in November"), from the same code (`runChange`). A month that is over is still held against the whole month before.

## 2026-12-27 - M4a: ready to host
Spec: `docs/superpowers/specs/2026-12-27-m4-staging-distribution-design.md`. Plan: `docs/superpowers/plans/2026-12-27-m4a-ready-to-host.md`. Branch `feat/m4a-ready-to-host`.
- A hosted API or job refuses weak settings: plain `http`, an unverified database connection, no Google ledger bucket, more than one parse at a time, API docs on.
- On Linux the PDF worker gives up sockets, new programs and reading other processes before it opens the file. Without that protection a parse fails.
- After 20 refused tokens a minute from one address the API answers 429 and writes nothing more; a valid token still works from there.
- The deletion ledger can live in Google Cloud Storage, outside the database a restore rewinds.
- `fsa-jobs scheduled hourly|daily|weekly` runs a whole cadence. `fsa-backup` makes and opens sealed backups, with a login and a key of its own.
- A container image, checked in CI. The app takes only `https` in a release build and lists its open-source licences in Settings.
- **Not done, needs accounts (M4b):** nothing is deployed. Google Cloud Storage was only a fake in the tests, no real backup was made or restored, and the limit's client address was not seen behind Cloud Run. The licences screen was not looked at on a phone.

## 2026-12-27 - M4b: free hosting (code)
Spec: `docs/superpowers/specs/2026-12-27-m4-zero-cost-hosting-design.md` (the owner spends nothing and puts no card anywhere). Plan: `docs/superpowers/plans/2026-12-27-m4b-free-hosting.md`. Branch `feat/m4b-free-hosting`.
- The parse timeout is a setting: 15 s, and 45 s on the free host with a tenth of a CPU.
- The deletion ledger and the backups go to the vault, a second Supabase project, where the API, the jobs and the backup each sign in as a user who may do only its part. The Google Cloud code of M4a is gone.
- `fsa-jobs-server` starts the jobs and the backup when Supabase's timer calls, with a signed call, and reports to Healthchecks.io. `purge-backups` removes backups after 7 days.
- The app wakes the sleeping server when it opens and says so when that takes long. An address that was not invited is told that the app is invite only.
- `deploy-staging.yml` deploys one image by digest and goes back to the one before when the new one does not come up.
- A throwaway service on Render's free plan (Singapore) showed: the PDF worker's protection works there, an invoice takes 4 to 5 s, Supabase is reachable, and the client's address is in `CF-Connecting-IP`, not at the end of `X-Forwarded-For`, where the code had looked.
- **Not done:** the real services are not deployed, and the deploy has never run for real.

## 2026-12-27 - M4c: to testers (code)
Spec: `docs/superpowers/specs/2026-12-27-m4-zero-cost-hosting-design.md`, section 5.6. Plan: `docs/superpowers/plans/2026-12-27-m4c-to-testers.md`. Branch `feat/m4c-to-testers`.
- The released app is `app.spendish`, with a version code made from its version. "Time to update" opens our own link when the build has one, Google Play otherwise.
- `android-release.yml` builds without any signing secret; a second job, which the owner approves, signs. `scripts/sign-apk` refuses another package, version or key. Tried on the laptop with Android's own tools and a throwaway key.
- The public page (the notice, how to delete an account) is ready; `scripts/build-site` refuses it while the notice is a draft.
- Four flows in Maestro go through the app on an emulator in CI: sign in, upload, correct, delete the account.
- **Not done, needs the owner:** the signing key, the first release, publishing the page. `docs/ops/release-runbook.md` has the steps.

## 2026-12-28 - M4: setting up the hosted projects (in progress)

- The two Supabase projects, the sign-in emails, GitHub's `staging` environment and the four Healthchecks.io checks are made.
- The deploy is green: 19 migrations, the image, and both services on Render's free plan (`spendish-api`, `spendish-jobs`). The nine timers are set.
- Seen on the hosted projects: a timer's signed call starts the jobs and an unsigned one gets 401; the daily jobs and the first backup report success to Healthchecks.io, and the sealed backup is in the vault; 20 made-up tokens get 401 and the next 429; each vault user signs in and is refused what is not its part; every public table has row security, `anon` has nothing and `authenticated` only reads.
- A sleeping API answered the first two requests with 502, as the app expects (`serverWake`).
- The first release, Spendish 0.1.0, is signed with the owner's key and on their phone. On the live service it signed in, took consent, read four made-up bills, corrected a value, fetched the original PDF and deleted an order with its PDF.
- A made-up second account saw nothing of the first one's, was refused its order, invoice and PDF (404), and its deletion left nothing but the entry in the vault (4.3 s). An address that was not invited gets 422.
- The restore is rehearsed: a real backup went into an empty local stack; the account deleted after it came back and `replay-deletions` deleted it again; all ten tables compared were the same as on the live database, row by row. The runbook's `pg_restore` step was too short to follow and is now exact.
- A failed job sends an email. So does a missed one, tried with a check of one minute.
- The public page is online: https://aadharbindal.github.io/food-spend-app/
- Still open: a backup started by its own timer (02:42), a phone on another network while one network is refused, an update installed over 0.1.0, and a restore into a new hosted project.
- Found while doing it: the deploy pushed the migrations to a local database (`--remote` was missing).
- The privacy notice is final as `v1`, approved by the owner; no lawyer has reviewed it. Render's free plan keeps the access logs for 7 days, not the year the draft said, and Supabase its log of sign-in events for 1 day.

## 2026-12-28 - Version 0.2: accounts and Home (code)

Spec: `docs/superpowers/specs/2026-12-28-accounts-and-home-design.md`. Plan: `docs/superpowers/plans/2026-12-28-accounts-and-home.md`. Branch `feat/accounts-and-home`.
- Signing up and logging in are apart. A password comes on top of the email code, with a reset and a change in Settings. Signing out keeps the name; the steps of a new account are not shown again.
- Anybody may sign up, up to 100 accounts (a hook in the database).
- Home begins with the month on a plate whose rim fills up to a monthly budget, kept on the phone. Then a tip, the dishes, six months, the orders and their days.
- An empty Home has a laid table and sample orders to look around in. They are invented, never written or sent, and marked on every screen.
- The privacy notice is `v2`, approved by the owner on 2026-12-28 (no lawyer has reviewed it): the password's hash, and the budget on the phone. Everybody is asked to accept it.
- **Not done:** not looked at on a phone. On the hosted project: the hook, the password settings and open sign-ups (`docs/ops/deploy-runbook.md`, 1.5), and Google sign-in.

## 2026-12-29 - Cities, discounts and orders over an amount (0.2)
- Two testers' wishes. Spending by city: the parser (`zomato-invoice-2.6.0`) keeps the city the restaurant's address ends with and drops the rest, `orders.merchant_city` holds it, Insights and Orders use it. Discounts: how much, on how many orders and where; no invoice names a coupon, so the app does not either.
- "Over ₹500" on Orders is now any amount from ₹50 to ₹10,000, by slider or typed.
- Checked on the 75 real invoices: every order has a city, read apart from the parser's code, and nothing else about them changed.
- A drag over the plates on Home was never heard, as on the budget slider before: the handlers have to be around the press. Fixed for both in `useHorizontalPan`.
- The owner approved the notice's new line (the city a restaurant is in) on 2026-12-29.
- Seen on the owner's phone with the 40 sample orders: cities, discounts, the amount sheet, an order, and the drags over the slider and the plates.
- After the deploy, `fsa-jobs reparse` gives older orders their city only while their PDF is held (30 days).

## 2026-12-29 - The light and the slip over the plate (0.2)
- Above the plate Home now has the light of the day and a paper curtain with one fact about today (spec section 7). The facts are in `lib/slips.ts`, from the orders and the budget already on the phone; nothing new is sent or stored.
- Seen on the owner's phone (debug build, morning, 40 sample orders): the opening, a tap for the next slip, a past month, all months, scrolling. At rest 2 of 311 frames were late, with a sheet and a scroll 19 of 207.
- **Not seen on a phone:** noon, evening and night light, larger text, "Reduce motion", and how smooth it is in a release build.

## 2026-12-29 - A fuller Account (0.2)
- Approved preview `docs/design/v02/account.src.html`; the owner's conditions: nothing in two places, everything works end to end (spec, "A fuller Account"). So the counts, the email and the guide left Settings, the budget's record went to Home, and invoices are two filters on Orders.
- Account: a steel card that turns over, the picture of a month to share, orders for Excel, app lock, hide amounts, weekly reminder, an email to us.
- Nothing new is sent or stored on the server. Three native modules are new (`expo-local-authentication`, `expo-notifications`, `expo-screen-capture`), so the phone needs a new build.
- The security check found the lock open when the phone's storage did not answer. It now stays locked, amounts stay hidden, and nothing is written over what was not read.
- The owner approved the notice's lines about the lock, hidden amounts, the reminder and the two files on 2026-12-29.
- **Seen on the owner's phone** (29 December, debug build, an invented account with 40 orders): the card and its back, the picture with and without amounts, the share menu with both files, hidden amounts on Home and Orders, the lock asking for the fingerprint after a minute away, and the reminder's alarm set for the chosen time. Two small flaws were mended: "Signed in with a code by email" stood there also after a password, and the logo on the card was not in line with the name.
- **Not seen on a phone yet:** the reminder arriving and its tap, the lock with a PIN, the spreadsheet opened in another app, a dish named in Hindi on the picture, and how smooth the card is in a release build.

## 2026-12-29 - The parser reads the newer Zomato invoices (`zomato-invoice-2.5.0`)
- A tester said the numbers of their invoices were not read right. Their 73 real PDFs (kept outside git) showed why: `2.4.0` read 10 in full and sent 60 to review, most of them without a total, because page 2 now prints its total with three decimals and its order ID in brackets.
- `2.5.0` reads all 70 that hold a food order. Checked without the parser's code: paid total, items, quantities, discounts, taxes, fees, dates and order IDs equal the printed ones on 70 of 70; all 70 were uploaded through the local service and read back the same; the app's month, dish and overall sums equal the printed ones to the paisa.
- The other 3 PDFs hold only the platform-fee page. They are refused as before, and the app now says so in plain words.
- What was new on the invoices is in `docs/parsers/zomato-layout.md`.
- Still to do after the deploy: `fsa-jobs reparse`, so that invoices already uploaded are read again (only those whose PDF or snapshot is still held).

## 2026-12-29 - Version 0.2.0 is live
- PR 38 merged and deployed (migrations, API, jobs); privacy notice `v2` in both services' settings; sign-ups open, with the limit of 100 accounts, the code from the email and passwords of 8 characters or more.
- The signed APK 0.2.0 went over 0.1.0 on the owner's phone: still signed in, asked for the new notice, orders load. It is in the testers' folder; the file behind the public link has the checksum of the signed one.
- Saving a setting on Render brought an old image back for a few minutes; the deploy runbook says how to avoid it.
- Not seen yet: a real sign-up on the live service, and a city for older orders (`fsa-jobs reparse`).

## 2026-12-29 - Toing invoices (code)
Spec: `docs/superpowers/specs/2026-12-29-toing-invoices-design.md`. Branch `feat/toing-invoices`.
- Toing sends up to three PDFs for one order (food, delivery, quick mode fee). They can be added in any order and more than once, and become one order whose total adds up by itself. Correcting, deleting and reading again work bill by bill.
- Only the logo says Toing, so it is known by the hash of its pixels. A food bill with another logo goes to review: plain Swiggy is not supported until its PDFs are seen.
- The app names the app of each order, has a filter by app once there are two, opens each bill of an order, and says when a bill is missing.
- Checked on the owner's 18 real PDFs (kept outside git): uploaded in a mixed order through the local service, 9 of 9 orders equal the printed bills.
- **Not done:** not seen on a phone; not deployed (needs the migration, the API, the jobs and a new APK). Version 0.2.0 of the app shows such an order as "Another app".

## 2026-12-29 - Every bill of a Zomato order (code)
Same branch. Layout: `docs/parsers/zomato-layout.md`.
- A tester's order came as two PDFs that were both refused: an invoice with only the platform and delivery fee, and the order's "Summary and Receipt". Both are read now (`zomato-invoice-2.7.0`, new `zomato-summary-1.0.0`), and so is a delivery page next to the food.
- One order, whatever comes first: the summary has the total that was paid, so it wins; an invoice with the food replaces fees alone; nothing is added twice.
- A file refused before as an unknown kind is read again when it is uploaded again.
- Checked on the real PDFs (kept outside git): the summary gives the paid total to the paisa, the 75 food invoices and 18 Toing bills read as before, and the 3 invoices with only the platform fee are accepted.
- **Not done:** only one real summary was seen, without a coupon; one with a coupon or a new charge is counted and marked for review. Not deployed, not seen on a phone.

## 2026-12-30 - Toing and every Zomato bill on the live service
- PR 40 merged and deployed: the migration `20261229180000_toing_orders.sql`, the API and the jobs. Both services answer with the new release, and the end-to-end flows passed on `main` before the deploy.
- The app's version is 0.3.0, for the APK that names Toing, filters by app and says when a bill is missing. Version 0.2.0 keeps working with the new service.
- Not seen yet: a real Toing or summary upload on the live service, and 0.3.0 on a phone. A PDF refused before has to be uploaded again.

## 2026-12-30 - An order's total is what was paid (code)
- Reported from the app: with an invoice already there, a summary that needed review did not replace it, so what only the summary has (the restaurant's packaging) was missing from the total. The summary is now always the source, flagged or not (`source_rank`).
- What the readable lines of a summary do not explain of its printed total is a line of its own, "Other amounts" (`zomato-summary-1.1.0`). A label that is nothing but packaging is taken for it, without review.
- Checked: 75 real food invoices, 18 Toing bills and the one real summary read as before.
- **After the deploy:** `fsa-jobs reparse` (dry run first) repairs the orders uploaded before; a test covers it. An order the user corrected stays as it is.
- Not seen yet: a real summary with packaging, so its printed name is a guess.

## 2026-12-30 - The paid total is live; packaging and known discounts are read (code)
- PR 41 merged and deployed. `fsa-jobs reparse` read all 13 live orders again: every one has its city now, and no total changed. None of them had packaging.
- APK 0.3.0 is built, signed and installed on the owner's phone over 0.2.0. Its screens were not checked there yet.
- The two summaries on the live service were flagged only for their discounts. "Free Delivery with Gold", "Restaurant Promo" and "Coupon - (code)" are known now and need no review (`zomato-summary-1.2.0`); an unknown discount still does.
- The reported summary with packaging prints it on three lines, which could not be read: with 0.3.0 its total was right, but the amount was called "Other amounts" and the order was flagged. The three lines are read as packaging now.
- Checked on the four different summaries from the owner's phone: all are read without review.
- **After the next deploy:** `fsa-jobs reparse` for the summaries uploaded before. One whose lines could not be read has no stored snapshot; the job reads its kept PDF instead.

## 2026-12-30 - PR 42 is live, and 0.3.0 is with the testers
- Deployed, and `fsa-jobs reparse` run: packaging and the known discounts of the summaries are read without review. APK 0.3.0 is in the testers' folder.
- The API did not answer for about 40 minutes that morning although its program ran; "Restart service" on Render mended it. The cause is not known. Waking up after sleep was then seen to work.

## 2027-01-02 - Swiggy orders, and the total that was paid (code)
Spec: `docs/superpowers/specs/2027-01-02-swiggy-order-email-design.md`. Layout: `docs/parsers/swiggy-layout.md`. Branch `feat/swiggy-orders`.
- Swiggy's and Toing's bills leave out coupons, so their sum is more than what was paid. The "order delivered" email, saved as a PDF, has it: it is read now (`swiggy-email-1.0.0`) and is the source of the whole order, whatever comes first. Deleting it brings the bills' lines back.
- Plain Swiggy's food, delivery and platform-fee bills are read without review (`swiggy-invoice-1.1.0`).
- The app names Swiggy, and asks for the email while an order has only bills.
- Checked: one real Swiggy order (email and three bills, in every order of adding) and one real Toing email give the amount paid; the 96 real PDFs read before are unchanged.
- **Not done:** not deployed, not seen on a phone; needs the API, the jobs and a new APK for the texts. Only one email of each app was seen. Toing orders added before keep the bills' sum until their email is added.

## 2027-01-02 - Your week, a saving goal and a budget warning (code)
Spec: `docs/superpowers/specs/2027-01-02-your-week-design.md`. Branch `feat/your-week`, on top of `feat/swiggy-orders`. App only.
- "Your week" shows a plate for each day and how the week went against the goal, the week before and the budget. The weekly reminder became its notification; it names amounts only when the user turns that on.
- The slider on Insights can become a goal. A week nothing was added to counts only once the user says they did not order.
- Adding invoices warns once when the month passes 80% of its budget, and once when it is used up.
- All of it stays on the phone and goes away with the account.
- **Not done then:** the privacy notice does not name the goal and the quiet weeks yet: it changes once, together with orders by email (`docs/superpowers/specs/2027-01-02-orders-by-email-design.md`, a draft), and must before this is released.

## 2027-01-02 - Orders by email: the emails can be read (code)
Design (draft): `docs/superpowers/specs/2027-01-02-orders-by-email-design.md`. Same branch.
- `app.parsers.mail` turns an email as it was sent into the lines its printed PDF has, so the same parser reads both, and takes out the attached bills.
- Checked on one original email each of Swiggy and Toing: the amount paid is right, nothing needs review, and all five attached bills are read.
- **Not done:** nothing receives emails yet. Open: the free receiving account, the address of each user, the check of the sender's signature, the set-up page, and the privacy notice.

## 2027-01-02 - Orders by email: built, switched off
- Server: `POST /v1/inbound-email` takes an order email from the receiving service (secret header, the account's secret word, consent, a daily limit, the delivery app's DKIM signature), then the email and its bills go the way of an upload. `GET/POST/DELETE /v1/inbound-address` for the app. Job `purge-confirm-links` (hourly). `invoices.file_kind` tells an email from a PDF.
- App: "Orders by email" on Account (shown only where the server has it), the set-up page, the address kept encrypted on the phone.
- The signatures of one real Swiggy and one real Toing email were checked against the DNS, and a changed copy of each was refused.
- Not seen yet: a real email through CloudMailin, whether it keeps the `+word`, and Gmail's confirmation email. The owner approved the notice v3.
- Security review of PR 43 and PR 44 (2027-01-02): one finding, fixed. A lone carriage return in the unsigned Content-Transfer-Encoding header carried a page of its own past the signature check. Such an email is refused now, and the two real emails are still accepted.

## 2027-01-02 - The new pages on the phone
Debug build on the owner's phone against the local server, with made-up orders and emails signed with a test key.
- Seen: Your week, a goal made and missed, the budget warning at 80% and when it is used up, the reminder's sheet, and orders by email from "Make my address" over Gmail's question to "It works", with the order listed by itself.
- Fixed: the budget warning was cut off by the button (the picture gives up height now, and the warning is known before the list of orders is read again); the numbers of the set-up steps stretched and the address touched the edge of its box.
- Fixed: a test of the weekly notification failed on GitHub, which runs on UTC: Sunday evening there is Monday in India. The app was right.
- Not seen: the weekly notification arriving (it needs the phone's own permission), and everything that needs the real receiving service.

## 2027-01-02 - Ready for version 0.4.0
Branch `feat/ready-for-0.4`. PR 43 and PR 44 are merged.
- The guide has two ways: Zomato (the order summary first, the invoice if there is none) and Swiggy and Toing (the order email, saved as a PDF).
- An order's other files are called by what they are ("Food bill · Added 2 Jan 2027"), no longer all "copies": the bills of an emailed order are parts of it.
- CloudMailin answered: the contents of received emails are not stored or shared with OpenAI at present. Notice v3 stays as approved.
- The app's version is 0.4.0.
- **Not done:** not deployed; no APK yet. Not seen: where Zomato's app keeps the order summary (the guide names no button for it), and an order email printed from the Gmail app on a phone.
