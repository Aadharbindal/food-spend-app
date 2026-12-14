# Design: M2 Backend + Database (Sub-project 1, milestone 2)

- **Date:** 2026-12-07
- **Status:** Draft for owner approval
- **Owner:** Aadhar (approves designs; handed the "how" to the designer: "sab kaam best tareeke se")
- **Builds on:** `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md`
  (the *foundation spec*). Sections 7.3 (upload flow), 7.4 (schema, grants, RLS), 7.6
  (security), 7.7 (privacy and data rights), 7.10 (errors), 7.11 (quality) and 7.12
  (environments) already define M2. This document does not repeat them. It records how M2 is
  split, the decisions those sections leave open, and which M2 backlog items land here.
- **Carried items:** `docs/M2-backlog.md`.

Marks: *(owner)* = decided by the owner; *(call)* = decided by the designer, open to override.

## 1. Intent and why

M1 turns a Zomato PDF into a checked `ParsedInvoice` on the command line. M2 makes that a
service the Android app (M3) can use: a user signs in, gives consent, uploads PDFs, and their
orders are stored safely, readable only by them, with every DPDP right (export, correction,
deletion) working from day one. Nothing in M2 is user-facing UI; its users are the M3 app and
the concierge workflow.

**Success:** with local Supabase running, an integration test can sign up a user, consent,
upload the 5 real invoices and the synthetic fixtures, read back exactly the orders the
scorecard expects through RLS, correct a field, export everything, and delete the account
leaving nothing behind; and no test can make one user see another user's data.

## 2. Goals

1. Database schema, grants and RLS exactly as foundation spec 7.4, with pgTAP tests.
2. Snapshot persistence made safe: the two BLOCKING backlog items (m4 format freeze, I2
   persistence rule) and the P1 privacy item land before the first snapshot row is written.
3. FastAPI service: JWT auth, consent, upload (atomic, idempotent, encrypted), orders read
   model support, feedback, correction, export, delete, PDF view.
4. Background jobs as CLI commands: 30-day PDF purge, orphan sweep, stuck-row reset,
   failed-row purge, re-parse from snapshots, master-key re-wrap.
5. Security and privacy documents the code depends on: threat model, breach runbook, privacy
   notice v1 draft, processors list.
6. Close the cheap M2-backlog hygiene items so M3 starts on a clean base.

## 3. Non-goals

- The Android app, Google sign-in UI, and app-side type generation (M3). The OpenAPI document
  is produced in M2 so M3 can generate from it.
- Staging, hosted API, SMTP, schedulers, Play Store (M4). Jobs are runnable commands in M2.
- Swiggy, normalisation, dashboards, nudges (later sub-projects).
- Fractional quantities (backlog T5, SP5).

## 4. Anti-goals (failure even if it works)

- One user can read, infer or delete another user's data through any path (API, PostgREST,
  Storage, export, timing of duplicate detection).
- A snapshot, log line, export key or error message holds customer free text the user never
  meant to keep (instructions, address, phone).
- A partial upload leaves an order without its invoice, a PDF without a row, or totals that
  differ from their child rows.
- Deletion that leaves anything decryptable behind.
- Tests that pass only against mocks: every DB/auth/storage behaviour is tested against the
  real local Supabase.

## 5. Constraints

- Local Supabase in Docker *(owner)*. Drive C has about 12 GB free; Docker's disk image goes on
  drive D (owner step, guided; section 9).
- Free tiers only; Python 3.13 via uv; money in integer paise; IST dates; signed Conventional
  Commits without AI attribution; `scripts/check` is the only gate.
- Library APIs are checked against current docs for the installed version before use (Supabase
  CLI, supabase-auth JWT signing keys, psycopg, FastAPI, cryptography).

## 6. Approaches considered

**Shape of the milestone**

| Approach | Trade-off |
|---|---|
| **A. Three sub-milestones, one PR each (picked, *call*)** | M2a data foundation, M2b upload pipeline, M2c data rights and jobs. Each PR is reviewable (CodeRabbit + `/security-review`), each ends green. Costs three review cycles |
| B. One M2 PR | One review, but a 10k-line diff touching auth, uploads and user data cannot be reviewed well; one late finding blocks everything |
| C. Thin vertical slice first (upload end to end), then widen | Shows something early, but schema and RLS would be redone as tables are added; migrations are immutable once merged, so churn is costly |

**How the API talks to the database** *(call)*

| Approach | Trade-off |
|---|---|
| supabase-py / PostgREST with the service-role key | Easy, but no multi-statement transactions, so step 8 of the upload (one transaction) is impossible without stored procedures for everything |
| **psycopg 3 (async pool) with a dedicated `fsa_api` role (picked)** | Real transactions and parameterized SQL; least privilege by grants. Reads made on behalf of a user additionally run as `authenticated` with the user's claims, so RLS is a second guard against an ownership bug (section 7.3) |
| Everything in Postgres functions called over RPC | Atomic and pgTAP-testable, but business logic split across SQL and Python, harder to read and to unit test |

Storage and Auth admin calls (delete user) go through the Supabase HTTP APIs with the
service-role key, via `httpx`, because Postgres cannot reach them.

## 7. Design

### 7.1 Sub-milestones and their done criteria

**M2a: data foundation** (no API endpoints yet)
- Local Supabase: `supabase/` with `config.jsonc` (CLI 3.5.0; only the services M2 needs: db, auth,
  storage, rest, studio and the `local_smtp` email testing server (Mailpit); realtime, edge runtime, analytics and vector off), Supabase
  CLI pinned as an npm devDependency (no global install), `npm run db:start` / `db:reset`.
- Migrations for every table, enum, index, grant and policy in foundation 7.4, plus the tables
  this document adds (7.4 below). `supabase db reset` from zero, then `supabase db diff` empty.
- pgTAP suite: anon denied everywhere; authenticated reads only own rows and writes nothing;
  `fsa_api` cannot run DDL; Storage bucket private; `consent_audit` append-only; every public
  function not executable by `PUBLIC`.
- Snapshot format v1 frozen (7.2), P1 rule (7.5), backlog hygiene (section 8).
- `scripts/check` gains a database section (pgTAP + migration checks). It stops with a clear
  message if Docker is not running *(foundation 7.11)*; CI runs a DB job with `supabase start`.
- Done: all of the above green locally and in CI; PR reviewed; `/security-review` clean.

**M2b: upload pipeline**
- App factory, settings (pydantic-settings, fail on missing secrets), structured JSON logs with
  request IDs and the redaction filter, error model (7.6), `/v1` routers, OpenAPI dump checked
  for freshness by `scripts/check`.
- JWT verification (foundation 7.6) against the local Supabase JWKS; consent endpoint; rate
  limits; envelope encryption (per-user DEK, AES-256-GCM, AAD `invoice_id|user_id|key_id`).
  *(Note, M2b final review: `key_id` is `user_keys.dek_id`, and the AAD carries a domain
  prefix: `pdf|invoice_id|user_id|dek_id` for the PDF, `snapshot|invoice_id|user_id|dek_id` for
  the snapshot. No hosted data existed, so no re-encryption was needed.)*
- `POST /v1/invoices` exactly as foundation 7.3 steps 1–9, with the ingest and order-merge rules
  in 7.3 below; snapshot rows only per 7.2 and 7.5.
- Integration tests against local Supabase with real JWTs, IDOR tests, atomicity tests (fault
  injected at each step), duplicate and concurrency tests, upload of all real samples.
- Threat model `docs/security/threat-model.md`.
- Done: green; real samples upload and read back equal to their goldens; PR reviewed;
  `/security-review` clean.

**M2c: data rights and jobs**
- `GET /v1/me/export` (catalog-driven), `DELETE /v1/me` (recent sign-in, tombstone, crypto-
  shred, retry-safe), `PATCH /v1/orders/{id}` with `order_corrections`, `POST /v1/feedback`
  with optional PDF pinning, `GET /v1/invoices/{id}/pdf` (short-lived, decrypted stream, owner
  only, not after expiry).
- Jobs as `fsa-jobs <command>` (typer), each idempotent with a frozen-clock test: `purge-pdfs`,
  `sweep-orphans`, `reset-stuck`, `purge-failed`, `reparse`, `rewrap-keys`. The 3-year
  inactivity job only reports candidates in M2: it needs the 48-hour warning email, which needs
  SMTP (M4).
- Docs: breach runbook, privacy notice v1 draft (grievance email as a marked placeholder until
  the owner provides one before staging), processors list.
- Done: the catalog-driven deletion and export tests from foundation 7.11 pass; PR reviewed;
  `/security-review` clean; `docs/PROGRESS.md` records M2 complete.

### 7.2 Snapshot format v1 (backlog m4, BLOCKING) *(call)*

- The stored plaintext (before encryption) is JSON:
  `{"schema_version": 1, "producer": str|null, "pages": [{"number", "width", "height",
  "lines": [{"text", "top", "bottom", "words": [{"text", "x0", "top", "x1", "bottom"}]}]}]}`.
  Coordinates are rounded to 2 decimals on write (PDF points; enough to replay line grouping
  and column gaps).
- `ExtractedDocument.to_json` writes `schema_version`; `from_json` accepts only known versions
  and rejects unknown keys (no silent best-effort load).
- `docs/parsers/snapshot-format.md` documents v1. A committed v1 fixture (built from a synthetic
  invoice, never a real one) is loaded and re-parsed by a test, which must give the same
  invoice as parsing the PDF. Any later change to `ExtractedDocument` either keeps this test
  green or adds v2 with a migration path.
- `invoice_snapshots.schema_version` stores the same number.

### 7.3 Database access, ingest and order merging *(call)*

**Roles.** Migrations create a `NOLOGIN` group role `fsa_api` with `USAGE` on `public` and
only the DML grants the API needs; no DDL, not a superuser. Each environment creates its own
login role as a member that inherits it (local: `fsa_api_local` in `supabase/seed.sql`, a
local-only test password; hosted: a secret password set outside the migrations), so no
password lives in a migration. Because it writes for many users, every table has an explicit
RLS policy `TO fsa_api USING (true) WITH CHECK (true)` instead of `BYPASSRLS`: that attribute
is not inherited by member login roles, and policies are narrower (they cover only the tables
that have them). Every query it runs carries an explicit `user_id` predicate.
In addition, reads made *for* a user (export, PDF view ownership check, order reads used by
correction) run inside a transaction that does `SET LOCAL ROLE authenticated` and sets
`request.jwt.claims` to the verified token's claims, so RLS rejects another user's row even if
a query forgets its predicate. For that, `fsa_api` is a member of `authenticated` with
`INHERIT FALSE, SET TRUE`: it may switch to the role but never holds its privileges.
`USAGE` on `public` is granted by name (`authenticated`, `service_role`, `fsa_api`) and
revoked from `PUBLIC` and `anon`, and `PUBLIC` has no `USAGE` on the app's types, so `anon`
holds no privilege on anything in `public`; Auth, Storage and PostgREST were checked to work
with this on the local stack.

**Ingest transaction** (foundation 7.3 step 8), one transaction:
1. Upsert the merchant by (`platform`, GSTIN, or FSSAI when unregistered); `name_raw` stays
   `null`; record (`merchant_id`, `user_id`, printed name) in `merchant_name_reports`; publish
   `merchants.name_raw` only when at least 2 distinct users reported the same normalised name
   (ruling R21).
2. Find or create the order by (`user_id`, `platform`, `external_order_id`).
3. An order may have several invoices (a re-download has different bytes). Children come from
   exactly one *source invoice*, ranked by doc kind (`combined` over `merchant_only`), then
   status (`parsed` over `needs_review`); between equals the first stays. When a better-ranked
   invoice arrives, the old children are replaced by the new invoice's children (stable keys
   `source_invoice_id`, `line_no`), `completeness` follows the source. When two `parsed`
   invoices of the same order disagree on a field both print (order date, merchant, merchant
   table totals), the newer one is `needs_review` with reason `conflicting_invoice` and
   replaces nothing.
   *Note (M2b):* "merchant table totals" means `(item_total, discount_total)`. Discounts come
   only from the merchant table, while fee and tax rows can come from either table, so the
   order row cannot give back merchant-only fees or taxes. The order date agrees when both
   invoices print a time and it is the same minute, or otherwise when both fall on the same
   IST date (a date-only invoice says nothing about the time of day).
   An order is created only from an invoice that has an order ID, an order date and a grand
   total; an invoice missing any of them stays invoice-only (`needs_review`, visible in the app
   as "could not read this invoice") and creates no order.
4. Order totals are recomputed from child rows in the same transaction; a test asserts they
   equal the sums.
5. The snapshot row is written only if `ParseOutcome.snapshot` is set (7.5); nothing else ever
   creates one.
6. Invoice status and fields set; commit. Storage upload happens before the transaction
   (step 7); the orphan sweep removes blobs whose transaction never committed. *(M2b note:
   each upload attempt stores at its own path `{user_id}/{invoice_id}/{attempt}`, the claim
   token in UTC; the sweep must spare objects younger than `stale_processing_seconds`, which
   in-flight uploads hold between their put and their commit.)*

### 7.4 Schema additions to foundation 7.4 *(call)*

| Table / change | Why |
|---|---|
| `merchant_name_reports` (`merchant_id`, `user_id`, `name_normalised`, `at`; unique per merchant and user) | Needed to apply R21's "2 distinct users" rule; user-owned, RLS, deleted with the account |
| `invoices.doc_kind`: drop `platform_fee_invoice` | A standalone platform page is refused (A1); backlog "Spec 7.4" leftover |
| Drop the unique (`user_id`, `platform`, `external_order_id`, `doc_kind`) on `invoices`; keep unique (`user_id`, `sha256`); add `invoices.order_id` (nullable FK) | Re-downloads of the same order are normal and handled by the source ranking (7.3) |
| `orders.merchant_id` nullable | A merchant with neither GSTIN nor FSSAI cannot be keyed; its printed name stays in `orders.merchant_name_raw` |
| `invoices.duplicate_of` is not added | The unique (`user_id`, `sha256`) already returns the existing invoice; nothing else needs it |
| Review reason `conflicting_invoice` | 7.3 step 3 |
| `invoices.snapshot_status` (`stored` / `skipped_unverified_redaction` / `skipped_unplaced_line` / `skipped_wrapped_name`) | Says why an invoice has no snapshot, so the re-parse job and support know which orders cannot be re-parsed after the PDF expires (replaces the "no snapshot implies needs_review" idea, see 8) |

### 7.5 P1: customer text inside wrapped item names *(call)*

The parser joins an item name printed over several lines. A customer instruction aligned like
such a line would be kept in the name and in the snapshot. Rule for M2, fail closed, narrowed
by the owner's decision of 2026-12-08 (the first rule, any wrapped name, skipped 2 of 5 real
snapshots):

- `ParserResult` gains `suspect_wrapped_names: bool` (an item name joined a continuation line
  that does not look like part of a dish name). A continuation line looks like a dish name iff
  it is at most 40 characters, has no run of 5 or more digits, no `:`, matches no redaction
  instruction pattern (`labels.INSTRUCTION_PATTERNS`) and contains no whole word from
  `labels.INSTRUCTION_WORDS` (please, ring, bell, call, gate, floor, no, extra, ...).
  The check is a heuristic that narrows, not closes, the P1 risk (an instruction with none of
  the listed words can still pass); the owner accepted this.
- The pipeline keeps no snapshot when it is true (same place as `all_table_lines_placed`), and
  the invoice is not flagged for that alone: `order_items.raw_name` is the user's own data,
  shown only to them under RLS. `snapshot_status` records `skipped_wrapped_name` (7.4).
- M2a measured the effect on the real samples and recorded it in `docs/PROGRESS.md`: with the
  narrowed rule 0 of 5 real snapshots are skipped.
- Note for SP3 (normalisation): wrapped names never train or feed any cross-user table.

### 7.6 API conventions *(call)*

- Paths under `/v1`. Request and response bodies are pydantic models with `extra="forbid"`.
- Errors: HTTP status plus `{"error": {"code": "<stable_code>", "message": "<safe text>",
  "request_id": "<id>"}}`. Codes are an enum shared with the parser's `ErrorCode` and listed in
  the OpenAPI document. Messages never echo input.
- `X-App-Version` required on every request; unknown or too-old versions get 426
  `app_update_required` (foundation 7.10's code; earlier drafts here said `upgrade_required`).
- Every endpoint other than consent returns `consent_required` until consent is current.
- OpenAPI dumped to `api/openapi.json` by a command; `scripts/check` fails if it is stale.

### 7.7 Auth in local development and tests *(call)*

- Local Supabase issues asymmetric signing keys if the installed CLI supports them (checked at
  build time); the API verifies only against JWKS with the algorithm it serves. If the local
  stack can only issue HS256, the M2b plan stops and asks rather than adding an HS256 path that
  production would not use.
- Tests create users through the local Auth admin API and sign in with a password grant (local
  only). Email OTP is exercised through local Mailpit in the end-to-end tests of M3.
- Recent-sign-in check for `DELETE /v1/me` uses the token's `iat` / auth time claim.

### 7.8 Quality bar for M2 *(call)*

- Coverage: `app.parsers` ≥ 95% branch (unchanged); `app.api` and `app.jobs` ≥ 90% branch,
  checked like the parser floor.
- Integration tests are pytest tests marked `db`, run by `scripts/check` against local
  Supabase, reset per test module with transactions or a truncate helper.
- No mocks for Postgres, Auth or Storage behaviour; fakes only for the clock and fault
  injection.
- Each PR: `scripts/check` green locally and in CI, CodeRabbit review addressed,
  `/security-review` run and findings fixed, `docs/PROGRESS.md` updated.

### 7.9 Decisions from the builder check *(call)*

**Re-uploading the same bytes.** The stored result is returned, except when the earlier
result was a retryable failure (`pdf_unprocessable`, which covers timeouts and crashes, and
rows reset by `reset-stuck`): then the same invoice row is parsed again. Deterministic failures
(`not_supported_invoice`, `too_many_pages`, `file_too_large`, encrypted, image-only) return the
stored result.

**No PDF is stored for a failed invoice.** The PDF is encrypted and stored only when the
outcome is `parsed` or `needs_review` (data minimisation: a refused file may be any personal
document). A failed row keeps only its error code and SHA-256, and is purged after 90 days.
Feedback on a failed invoice cannot pin a PDF; the app asks the user to try again instead.

**Feedback pins.** A pinned PDF is kept until the feedback is resolved or 60 days after the
pin, whichever comes first; `fsa-jobs resolve-feedback <id>` (owner command) resolves it and
`purge-pdfs` honours both. The notice states the 60-day cap.

**Corrections.** `PATCH /v1/orders/{id}` edits in place, in one transaction, and writes one
`order_corrections` row per changed field: order (`ordered_at`, `merchant_name_raw`), items
(`raw_name`, `variant_raw`, `quantity`, `unit_price`, `line_total`, `is_veg`) and charges
(`kind`, `amount`). Totals are recomputed from the child rows in the same transaction. The
arithmetic rule of the parser does not bind a user's correction (the user is the authority on
their own order).

**Re-parse.** `fsa-jobs reparse` re-parses from the snapshot (or the PDF while it exists) and
replaces an order's children only when the new result has the same order ID, is not worse
ranked than the stored one, and the order has no user correction. Every skipped order is
reported with its reason; corrections are never overwritten.

**Deleting one order or invoice.** M2c adds `DELETE /v1/orders/{id}` (the order, all its
invoices, PDFs and snapshots) and `DELETE /v1/invoices/{id}` (that invoice, its PDF and
snapshot; if it was the order's source, the next-ranked invoice becomes the source and the
children are rebuilt from its snapshot or PDF; if none can be rebuilt, the order is deleted
with it). Both are audited in `security_events` and covered by the catalog-driven tests. This is
the DPDP erasure right for one item, e.g. an invoice uploaded by mistake.

## 8. M2 backlog disposition

| Backlog item | Lands in |
|---|---|
| m4 snapshot freeze (BLOCKING) | M2a (7.2) |
| I2 persistence rule and DB test (BLOCKING) | M2a rule and test; M2b writes |
| P1 wrapped names | M2a (7.5) |
| T6 sandbox start (`-I`, explicit `cwd`), `MAX_EXTRACTED_CHARS` docstring, rogue-grandchild test | M2a (the API will run the sandbox on a server) |
| T9R `_opens_block` whole-label match; ZWJ/ZWNJ as word characters | M2a (privacy) |
| m1 shared "Label: value" helper | M2a (zero duplication) |
| T1 `gitleaks git`; test for `verify-pushed-signatures` | M2a |
| T11/12 M1, M2, M3, M5, M6, M7 (tools) | M2a |
| Spec leftovers (D2 wording, `doc_kind`, "no snapshot implies needs_review") | M2a, in the foundation spec. The last one is replaced: a missing snapshot is not by itself a review reason (P1 would flag every wrapped name); `ParseOutcome` carries the skip reason and `invoices.snapshot_status` stores it (7.4) |
| T5 fractional quantities | stays parked (SP5) |
| T1 owner details in `CLAUDE.md` | owner, before the repository is ever public |
| m9 more real samples | owner, ongoing |

## 9. What the owner must do

1. Before M2a starts: move Docker Desktop's disk image to drive D and start Docker (guided step
   by step; nothing is deleted).
2. Before M2c finishes: nothing required. The grievance email is needed before staging (M4).

## 10. Left to the builder

- Exact versions of the Supabase CLI, psycopg, FastAPI and cryptography (checked against
  current docs at build time).
- Module layout inside `api/src/app/` (`api/`, `db/`, `crypto/`, `jobs/`, following existing
  patterns).
- Index choices beyond the unique keys, and test-isolation mechanics.
