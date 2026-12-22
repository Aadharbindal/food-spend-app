# Design: Foundation + Zomato Invoice Parser (Sub-project 1 of 7)

- **Date:** 2026-12-06
- **Version:** v2 (after builder check + six-expert panel review), amended during M1
- **Status:** Approved v2, amended during M1 implementation with real-sample findings
  (changelog below). All owner decisions made (section 9)
- **Owner:** Aadhar (product owner; approves all designs and screens)
- **Product context:** `CLAUDE.md`, `docs/Spending_Intelligence_Research_Report.pdf`
- **Review log:** Appendix A lists every reviewer point and what was done with it.

Marks used below: *(owner)* = decided by the owner; *(call)* = decided by the designer
(Claude) in response to review, open to owner override.

**Changelog: amendments made during M1 implementation** (the owner provided 5 real Zomato
invoices mid-milestone; the parser and this spec follow what they show)

| # | Section | What changed and why |
|---|---|---|
| A1 | 5, 7.4, 7.5 | **One combined PDF.** A real Zomato PDF holds both GST invoices of an order (restaurant's invoice + Eternal's platform-fee invoice), parsed as one order (`doc_kind` `combined`). A platform-only document is refused as `unsupported_invoice_type`. `orders.completeness` is now `complete` / `merchant_only` (no `platform_only`), and the platform-only `ordered_at` rule is gone |
| A2 | 7.5 | **Dates and order IDs must agree exactly** across the two parts (was "more than 1 day apart -> review"); a disagreement leaves the value `null` and flags `missing_field` |
| A3 | 7.5, 7.10 | **Error codes:** `unsupported_invoice` renamed `not_supported_invoice` (the code the API returns); `too_many_pages` added |
| A4 | 7.3 | **Sandbox as built:** allow-listed child environment (not an "empty" one), a memory cap applied before the PDF is read (`RLIMIT_AS` on POSIX, a Job Object on Windows) and `MAX_EXTRACTED_CHARS` on extracted text, instead of a "decompressed stream cap" (bombs hit the memory cap) |
| A5 | 7.4, 7.7, 7.5 | **Snapshot = redacted document**, not "item/charge region only": re-parsing needs the business header (order ID, date, merchant). Customer blocks become label-only stubs; unknown lines and the never-read invoice number are dropped. **No snapshot at all** when redaction cannot be verified on every page or when the parser leaves any table line unplaced (final review I2: redaction keeps table lines verbatim, so an unplaced line could be a customer's instruction). `parse` returns `ParserResult` (invoice + `all_table_lines_placed`) to carry that |
| A6 | 7.4 | Earlier review rulings recorded in place: `payment_fee` charge kind, derived `round_off` charge for printed unrounded tax (R19), merchant `state` from the GSTIN code, and the merchant-name publishing rule with `orders.merchant_name_raw` (R21) |
| A7 | 7.1, 7.5 | **Tool names:** the scorecard and label helper are modules, `python -m app.tools.scorecard` and `python -m app.tools.label_helper` (not `scripts/`) |
| A8 | 7.4, 7.5, 9 | **Snapshot v1 and `snapshot_status` (M2a).** The snapshot JSON format is frozen as v1 (`docs/parsers/snapshot-format.md`, `schema_version` written with every snapshot, strict `from_json`, committed fixture). `ParseOutcome.snapshot_status` (`stored`, `skipped_unverified_redaction`, `skipped_unplaced_line`, `skipped_wrapped_name`) records why a snapshot was skipped; the database stores it as `invoices.snapshot_status` and refuses a snapshot row unless that status is `stored`. **P1** (a customer instruction read as a wrapped item name): an item name joined from a continuation line that does not look like part of a dish name keeps no snapshot (owner decision 2026-12-08). This heuristic narrows the risk, it does not close it. The `doc_kind` column no longer has `platform_fee_invoice` (a standalone platform page is refused) |

---

## 1. Intent and why

We are building a complete, production-quality **native mobile app** that shows Indian
food-delivery users what they spend at the dish level and helps them spend less. The product
is delivered in 7 sub-projects (order revised by the owner, decision D1):

1. **Foundation + Zomato parser** ← this document
2. Swiggy parser + basic dashboard + simple weekly spend email (first reason to come back)
3. Dish normalisation engine + email-forwarding ingest (less upload friction)
4. Savings simulator, fee X-ray, full weekly budget coach, "Food Wrapped"
5. Quick-commerce parsers (Zepto, Blinkit, Instamart) + LLM fallback parsing
6. Hinglish AI chat
7. Launch (Play Store production, payments, iOS, production hardening)

This sub-project lays the ground everything else stands on and ends with a build that **real
test users install from the Play Store internal testing track**: they give consent, sign in,
upload their Zomato invoices (one or many, from the app or the share sheet), see each parsed
order plus a "so far" summary, report parsing mistakes, and can export or delete everything.

**Why this order:** the parser is what the concierge validation (20 heavy users) needs first,
so it ships first as a command-line tool (milestone M1) while the rest is built. Every later
feature reads data stored here, and privacy, security and data shape are far cheaper to get
right now than to retrofit.

## 2. Goals

1. **M1 parser first:** a Zomato parser plus a CLI that batch-parses a folder of PDFs into
   JSON/CSV, so the owner can produce concierge reports by hand in weeks 1–2. *(call)*
2. Monorepo with `app/` (Expo / React Native, TypeScript), `api/` (FastAPI, Python),
   `supabase/` (migrations, RLS, pgTAP tests), one check script, CI.
3. Sign-in with **Google Sign-In** and **email OTP** (6-digit code) via Supabase Auth. *(owner)*
4. 18+ age confirmation and consent before sign-in, with a versioned, purpose-specific notice.
5. Upload Zomato invoice PDFs from inside the app (file picker, **multiple files at once**) and
   from the Android share sheet (single or multiple PDFs). *(owner + call)*
6. Parse Zomato invoices into structured, platform-neutral data that later sub-projects
   (other platforms, normalisation, fee X-ray) can use without schema rewrites.
7. Keep the original PDF **encrypted for 30 days**, then delete it automatically; the user can
   view the original while it exists. *(owner)*
8. "So far" summary on Home: total spent, total fees, number of orders, top 5 dishes (raw
   names). *(call)*
9. "Something's wrong" feedback on any order; correction of wrong values. *(call)*
10. "Export my data" and "Delete my data" (everything, immediately, incl. PDFs, keys, account).
11. Each user can read only their own data, enforced by Postgres grants + RLS.
12. Privacy-safe product analytics from day 1 (first-party events table, no third-party SDK).
13. **Android only** in this sub-project; code stays cross-platform. *(owner)*
14. A free-tier **staging** environment (Supabase cloud in Mumbai + hosted API) and Play
    internal testing distribution, so testers outside the owner's Wi-Fi can use it. *(call)*

## 3. Non-goals (later sub-projects)

- Swiggy, Zepto, Blinkit, Instamart parsers; email-forwarding ingest; LLM fallback (SP2).
- Dish normalisation and `normalised_items` (SP3). `order_items.normalised_item_id` exists
  now (nullable) so no rewrite is needed later.
- Dashboard charts, savings simulator, fee X-ray screens (SP4). The data model supports them now.
- Phone-number OTP (needs India DLT registration; launch).
- iOS builds and share extension (launch). iOS heavy users in the concierge cohort are
  served manually from their PDFs.
- Production deployment, Play Store production release, payments (SP7). Pre-selling during
  validation is a manual UPI collection outside the app.
- Third-party crash/analytics SDKs (Sentry etc.): deferred to SP7 with privacy settings
  specified in 7.11.

## 4. Anti-goals (failure even if it "works")

- Any scraping, browser-session API calls, or logging in to Zomato/Swiggy for the user.
- Storing the customer's name, delivery address, phone number, customer GSTIN or restaurant
  special instructions in any row, log line or snapshot. They exist only inside the encrypted
  PDF, for at most 30 days.
- A PDF readable after 30 days or after "Delete my data", **including in backups**.
- The app writing parsed financial data directly to the database.
- Logging PDF contents, file names, tokens, emails or other personal data.
- Silent guessing in the parser: unknown layouts or labels are flagged, never filed as `other`.
- Claiming something works without a test or a real run proving it.
- Duplicated logic or hand-written types that drift from the schema.

## 5. Constraints and risks

**Constraints**
- **Legal:** DPDP Act 2023 / Rules 2025; main obligations from 13 May 2027. Design to them now.
  Zomato/Swiggy ToS forbid automated access, so user-provided invoices only. Not legal advice;
  a one-hour lawyer review of the notice is planned before production launch.
- **Owner:** solo final-year student, new to mobile. Readable code, clear names, comments where
  intent is not obvious, zero duplication, everything passes locally before push.
- **Git:** signed commits, Conventional Commits, no AI attribution lines.
- **Machine:** Windows 11, Node 22, Docker, Android SDK, Java 17, Python 3.9 default.
- **Cost:** free tiers only (Supabase free, free API host, Play Console one-time $25 fee is
  the only spend and is needed for internal testing).
- **Invoice reality** *(amended in M1, A1)*: Zomato issues ONE combined PDF per order (5 of 5
  real samples). Page 1 is the restaurant's tax invoice, which Eternal (Zomato) issues on the
  restaurant's behalf as e-commerce operator under Section 9(5) of the CGST Act (items,
  packaging, food GST); page 2 is Eternal's own tax invoice for its fees (platform fee, pay on
  delivery fee, 18% GST). Both print the same order ID. A merchant-only document is parsed on
  its own; a platform-only document is refused (`unsupported_invoice_type`).

**Risks**
| Risk | Mitigation |
|---|---|
| Getting invoices out of the Zomato app is too slow for users (kills activation) | Before building screens, time downloading 20 invoices and record it in `docs/PROGRESS.md`; multi-file upload; in-app "how to get your invoice" guide; email forwarding in SP2 |
| Zomato changes its invoice layout | Layout fingerprint + `needs_review`; failure-rate query per parser version; synthetic + real regression suite |
| Malicious PDF crashes or compromises the API | Sandboxed parsing (7.3) |
| Supabase free project pauses after inactivity | Acceptable in staging; documented; production plan in SP7 |

## 6. Approaches considered

How app, Supabase and FastAPI connect:

| # | Approach | Trade-off | Decision |
|---|---|---|---|
| 1 | App reads Supabase directly (grants + RLS); FastAPI does writes and heavy work with the service role | Least code, proven auth; rules in two places, covered by tests on both | **Chosen** *(owner)* |
| 2 | Everything through FastAPI | One place for logic, ~2x work, more bug surface | Rejected |
| 3 | Supabase Edge Functions only (TS/Deno) | No server, but loses Python's PDF/ML ecosystem | Rejected |

Other decisions:

| Topic | Decision | Why |
|---|---|---|
| App technology | React Native + Expo (TypeScript) *(owner)* | Native app from one codebase; owner knows React/TS; OTA updates. Flutter/Kotlin rejected |
| Login | Google Sign-In + email OTP *(owner)* | Free, immediate. Founder reviewer suggested cutting OTP; kept because the owner chose it and it covers users who avoid Google |
| Original PDF | Encrypted 30 days, then auto-delete *(owner)* | Re-parse after fixes; "view original" |
| Platforms | Android only now *(owner)* | iOS needs paid Apple account + cloud builds |
| Age | 18+ only *(call)* | DPDP requires verifiable parental consent for minors; target users are adults spending ₹3,000+/month |
| Parsing order | M1 = parser + CLI before app *(call)* | Unblocks concierge validation in weeks 1–2 |

## 7. Design

### 7.1 Repository layout

```
food-spend-app/
├─ app/                 Expo app (TypeScript, expo-router)
├─ api/                 FastAPI service + parsers (Python 3.13 via uv, .python-version)
│  └─ src/app/parsers/  base.py (interface), registry.py, zomato/
├─ supabase/            config.toml, migrations/, tests/ (pgTAP), seed.sql
├─ samples/invoices/    REAL invoices + golden JSON; gitignored, never committed
├─ scripts/             check (single entrypoint), verify-pushed-signatures
│                       (scorecard, label helper: python -m app.tools.scorecard / .label_helper)
├─ docs/                specs/, plans/, PROGRESS.md, legal/, security/, research
├─ .github/             workflows/, dependabot.yml
├─ lefthook.yml         git hooks (pre-commit, commit-msg, pre-push)
└─ CLAUDE.md            updated: Expo (not PWA), commands, structure
```

Types are generated, never hand-written: DB types via `supabase gen types typescript`, API
client types from FastAPI's OpenAPI (`app.openapi()` dumped without a server). Generators are
version-pinned; CI fails if regenerated files differ.

### 7.2 Milestones

| Milestone | Delivers | Unblocks |
|---|---|---|
| **M1** Parser + CLI | Parser interface/registry, Zomato parser, sandbox, scorecard, `fsa-parse <folder>` → JSON/CSV | Concierge reports by hand |
| **M2** Backend + DB | Schema, grants/RLS, API (consent, upload, orders feedback/correction, export, delete, PDF view), jobs, security | App |
| **M3** Android app | Screens in 7.8 after mockup approval | Testers |
| **M4** Staging + distribution | Supabase cloud (Mumbai), hosted API, Play internal testing, Maestro flows passing | Real users |

### 7.3 Architecture and data flow

```
                ┌──────── sign-in, reads (grants + RLS) ───────┐
Expo app ───────┤                                              ▼
   │            └── upload / feedback / export / delete ─► FastAPI ─(service role)─► Supabase
   └── share sheet / multi-file picker ─────────────────────┘   │                  Postgres + Storage
                                                    parse in sandboxed child process
```

**Upload (atomic, idempotent):**
1. App checks connectivity, sends each PDF (multipart) to `POST /v1/invoices` with the
   Supabase access token and `X-App-Version`. Progress shown; ~90 s timeout; retries with
   backoff on network errors only (never on 4xx).
2. API streams the body with a hard 5 MB cap (rejected before buffering), verifies the JWT
   (7.6), checks the user is not tombstoned, consent is current, rate limit (7.6).
3. API checks PDF magic bytes (also accepts `application/octet-stream` with valid magic bytes,
   as WhatsApp/Gmail often send that).
4. SHA-256 computed. `INSERT ... ON CONFLICT (user_id, sha256)` returns the existing result for
   duplicates, making retries safe.
5. Insert invoice row with status `processing`.
6. **Sandboxed parse** *(amended in M1, A4)*: page count, encryption check and extraction run
   in a child process (`app.parsers.sandbox` / `app.parsers.worker`) with an allow-listed
   environment (only `PATH`, `SYSTEMROOT`, `PYTHONPATH` and the temp-dir variables; no secrets
   are inherited), no
   networking code (enforced by code, not by the OS: a residual risk documented in
   `app.parsers.sandbox`), a 512 MB memory cap applied before the PDF is read (`RLIMIT_AS` on
   POSIX, a Job Object on Windows; the worker refuses to parse if the cap cannot be applied),
   a 15 s wall timeout after which the worker is killed (on POSIX with its whole process
   group; on Windows the Job Object forbids child processes), at most 10 pages
   (`too_many_pages`) and at most `MAX_EXTRACTED_CHARS` (2,000,000) characters of extracted
   text. Decompression bombs hit the memory cap. A semaphore limits concurrent parses.
   Crashes, timeouts, oversized text or invalid output → `failed` with `pdf_unprocessable`.
7. PDF encrypted (7.6) and written to private Storage at `{user_id}/{invoice_id}`.
   *(M2b note: the path is `{user_id}/{invoice_id}/{attempt}`, the attempt being the claim
   token `uploaded_at` in UTC, `YYYYMMDDTHHMMSSffffffZ`. Each upload attempt writes and deletes
   only its own object, so a failed attempt's late cleanup cannot remove a retry's blob; the
   sweep (step 9) removes objects no row names once they are older than the stale window.)*
8. One DB transaction writes order/merchant/items/charges/snapshot and sets status
   `parsed` or `needs_review`, or `failed` with an error code.
9. A sweep job deletes Storage blobs with no row and resets/fails rows stuck in `processing`.

Parsing is synchronous (small PDFs); `status` already supports a background queue later.

### 7.4 Database schema

Money: integer **paise** (`bigint`), parsed via `Decimal` from printed strings, never float.
Times: `timestamptz`; parsed in `Asia/Kolkata`; analytics bucket `AT TIME ZONE 'Asia/Kolkata'`.
All tables have `created_at`. User-owned tables carry `user_id` (FK `auth.users`,
`on delete cascade`) so every RLS policy is the simple `user_id = auth.uid()`.

| Table | Key columns | Notes |
|---|---|---|
| `profiles` | `id`, `consent_version`, `consented_at`, `tombstoned_at`, `last_active_at` | No name column; Google name/photo discarded |
| `consent_events` | `user_id`, `purpose`, `notice_version`, `notice_sha256`, `age_confirmed`, `action` (granted / withdrawn), `at` | v1 purpose: `parse_and_show_invoices`. Later purposes (LLM fallback, nudges, concierge PDF access, anonymised use) each need their own off-by-default opt-in before they ship |
| `consent_audit` | `subject_hash` (HMAC-SHA256 of normalised email), `hmac_key_id`, `notice_version`, `age_confirmed`, `granted_at`, `withdrawn_at`, `account_deleted_at` | No FK; survives deletion; append-only trigger (service role bypasses RLS); kept 3 years; described as *pseudonymous* in the notice; used only to prove consent/deletion |
| `user_keys` | `user_id`, `wrapped_dek`, `master_key_id` | Per-user data key wrapped by the master key. Deleted on account deletion → PDFs unreadable even in backups (crypto-shredding) *(Superseded: a backup holds the wrapped DEK and the master key is not rotated on deletion, so backup copies stay readable with the master key until the backup expires; see the privacy notice, section 9, and the threat model, section 2.)* |
| `merchants` | `id`, `platform`, `name_raw` (nullable), `gstin`, `fssai`, `city`, `state` | Business identifiers only; never the customer's address (nor the place of supply, which is the customer's state). `state` is derived from the GSTIN's 2-digit state code with the exact official table (01–38 and 97 "Other Territory", `app.parsers.gst`), `null` without a valid GSTIN; `city` stays `null` (the restaurant address is free text and is not guessed from). Shared reference table (not user-owned); readable by `authenticated`, written by API. **Ruling R21 (binding for M2):** keyed on (`platform`, GSTIN, or FSSAI when unregistered); a shared `name_raw` is published only after ≥2 distinct users report the same name for that key; until then `merchants.name_raw` is `null` and each user's printed name lives only in their own `orders.merchant_name_raw` (user-owned, under RLS). Reason: a customer name printed on the same line as the restaurant name at normal word spacing cannot be told apart from a longer restaurant name by text rules (the parser flags only names sharing a word with the printed customer name) |
| `invoices` | `id`, `user_id`, `platform`, `doc_kind` (merchant_tax_invoice / combined / unknown; no `platform_fee_invoice`: a standalone platform-fee PDF is refused as `unsupported_invoice_type` and never stored, A1), `external_order_id`, `storage_path`, `sha256`, `status` (processing / parsed / needs_review / failed), `error_code`, `parser_version`, `layout_fingerprint`, `confidence` (0–1), `review_reasons text[]`, `uploaded_at`, `pdf_expires_at`, `pdf_deleted_at`, `pinned_for_feedback` | Unique (`user_id`, `sha256`). The (`platform`, `external_order_id`, `doc_kind`) uniqueness was dropped (M2 design 7.4). Original file name never stored |
| `invoice_snapshots` | `invoice_id`, `user_id`, `ciphertext`, `schema_version` | *(owner, D2)* Encrypted (per-user DEK, AAD-bound) redacted document: the item/charge tables plus only the allow-listed header and footer lines the parser needs or that are fixed layout text (e.g. restaurant name, GSTIN, FSSAI, invoice date; settled sentences, operator identifiers); customer blocks reduced to label-only stubs; customer name/address/phone, owner name, restaurant address, invoice number (never read), instructions and every unknown line dropped. **No snapshot is stored** (not by itself a review state; `invoices.snapshot_status` records the skip reason, see A8 and M2 design 7.4 and section 8) when redaction cannot be verified on every page, or when the parser leaves any table line unplaced (`ParserResult.all_table_lines_placed` false): redaction keeps table lines verbatim for the parser, so an unplaced one (e.g. a cooking instruction printed under an item) must not be stored (A5). Kept for the life of the order, deleted with the account, so re-parsing works after the PDF expires. The JSON format is frozen with a `schema_version` before the first snapshot is persisted (M2 backlog) |
| `orders` | `id`, `user_id`, `platform`, `external_order_id`, `merchant_id`, `merchant_name_raw` (nullable), `ordered_at`, `ordered_at_precision` (date / minute), `currency` (default INR), `completeness` (complete / merchant_only), `item_total`, `discount_total`, `fee_total`, `tax_total`, `grand_total` | Unique (`user_id`, `platform`, `external_order_id`). `completeness` is `complete` for a combined PDF and `merchant_only` when only the restaurant's invoice was uploaded (platform fees missing; the app hints to upload the full PDF). There is no platform-only order: a platform-only PDF is refused (A1). `merchant_name_raw` is the restaurant name as printed on this user's invoice (`ParsedInvoice.merchant.name_raw`), user-owned under the table's RLS policy like every other column; it is the only place a not-yet-published name is stored (ruling R21, see `merchants`). Totals recomputed from child rows by the merge function; a test asserts they equal the sums. `grand_total` equals the sum of the child rows exactly: when an invoice prints row totals from unrounded tax, the parser adds one derived `round_off` charge (`label_raw` "rounding (derived)") for the in-tolerance residual |
| `order_items` | `id`, `order_id`, `user_id`, `source_invoice_id`, `line_no`, `line_kind` (item / addon / combo_component), `parent_item_id`, `raw_name`, `variant_raw`, `is_veg` (nullable), `quantity`, `quantity_unit` (nullable), `unit_price`, `line_total`, `normalised_item_id` (nullable) | `raw_name` exactly as printed; no base-name splitting (that is normalisation's job). Stable key (`source_invoice_id`, `line_no`) so normalisation links survive re-parsing |
| `order_charges` | `id`, `order_id`, `user_id`, `source_invoice_id`, `kind` (delivery / platform / payment_fee / packaging / small_cart / surge / tip / donation / discount / tax / round_off / other), `label_raw`, `amount`, `tax_component` (cgst / sgst / igst / cess, nullable), `tax_rate_bp` (nullable), `taxed_charge_kind` (nullable), `discount_funder` (merchant / platform / unknown, nullable) | Discounts negative. `other` only after human review; unknown labels → `needs_review` |
| `parse_feedback` | `id`, `user_id`, `invoice_id`, `field_path`, `note`, `status`, `created_at` | From "Something's wrong"; feeds the accuracy dataset |
| `order_corrections` | `id`, `user_id`, `order_id`, `field_path`, `old_value`, `new_value`, `at` | Audit trail for the right to correction |
| `events` | `id`, `user_id`, `name`, `props jsonb`, `at` | First-party analytics, no personal data in props (7.9) |
| `security_events` | `subject_hash`, `event`, `request_id`, `at` | Exports, deletes, auth failures, rejected PDFs; kept 1 year |
| `rate_limits` | `user_id`, `bucket`, `window_start`, `count` | Postgres-backed so limits hold across instances/restarts |

**Grants and RLS** *(call)*
- `REVOKE ALL` on all `public` tables, sequences and functions from `anon`, `authenticated`
  and `PUBLIC`; then `GRANT SELECT` to `authenticated` only on user tables (and `merchants`).
- RLS enabled on every table with explicit policies (`user_id = auth.uid()`); no client
  INSERT/UPDATE/DELETE anywhere. `consent_audit`, `user_keys`, `security_events`,
  `rate_limits`, `invoice_snapshots` ciphertext: no client access at all.
- Views use `security_invoker = true`; no table in the realtime publication.
- Storage bucket `invoices` private, no policies for `anon`/`authenticated`.

### 7.5 Parser

**Interface (platform-neutral)** *(call)*
- `parsers/base.py`: `ExtractedDocument` (pdfplumber words, lines with positions, metadata),
  `InvoiceParser` protocol with `platform`, `detect(doc) -> Detection(score, doc_kind)`,
  `parse(doc) -> ParserResult` (the `ParsedInvoice` plus `all_table_lines_placed`, which
  decides whether a snapshot may be stored, A5) and `redaction_labels()`.
- `parsers/registry.py` runs every registered detector and picks the highest score; below a
  threshold → `not_supported_invoice`. Swiggy/Zepto/Blinkit/Instamart plug in as new modules.
- `ParsedInvoice` (Pydantic) uses neutral names: `merchant`, `doc_kind`, items, charges.
- Pure Python, no web/DB code; used by the API, the CLI and the future email worker.

**Steps**
1. Extract (inside the sandbox) with pdfplumber.
2. Detect platform and `doc_kind`; compute `layout_fingerprint` (hash of anchor labels, PDF
   producer, page size).
3. Extract fields with layout-aware rules: order ID, date/time (IST, with precision),
   merchant (name, GSTIN, FSSAI, city/state), item lines (line number, kind, parent,
   variant, veg flag where printed, qty, unit, unit price, line total), charges, tax lines
   (component, rate, which charge it taxes), discounts (funder), round-off, grand total.
4. **Drop personal data at extraction:** customer name, address, phone, customer GSTIN and
   special-instruction lines never enter the model.
5. **Validate:** each invoice must add up on its own: items + charges + taxes + round-off −
   discounts = grand total, exact to the paisa after round-off. A round-off the invoice does
   not print is derived only within the rounding its layout explains (Zomato: 1 paisa per
   taxed row) and only when every printed table checks out; anything else is a mismatch. Mismatch, unknown charge
   label, unknown fingerprint or missing field → `needs_review` with `review_reasons` and a
   lower `confidence`. Never guess.
6. Record `parser_version`. `python -m app.jobs.reparse --version <v>` re-parses from the PDF
   while retained, and from the snapshot after the PDF has expired.

**Merging the two invoices of one order** *(call, amended in M1: A1, A2)*
- Both invoices arrive in ONE PDF and become ONE `ParsedInvoice` with `doc_kind` `combined`.
  The merchant part owns merchant, items, restaurant charges (packaging) and their taxes; the
  platform part owns the platform and pay-on-delivery fees and their taxes.
- `grand_total` = merchant `Total Value` + platform `Total` (what the user paid), and each
  part's total must equal its printed "Amount of ... settled" sentence.
- The order ID and the order date come from the settled sentences of both parts ("against
  Order ID ... dated ..."). They must agree **exactly**; if they differ the value is `null` and
  the invoice is `needs_review` (`missing_field`). Only when no sentence prints a date is the
  merchant `Invoice Date` used (date precision).
- A merchant-only PDF is parsed as `merchant_tax_invoice` (`completeness` `merchant_only`); a
  half order is not an error and the app hints to upload the full PDF.
- A platform-only PDF is refused with `unsupported_invoice_type`: it has no food items, so on
  its own it is not an order the product can show. Two separately uploaded halves are not
  merged (no real sample comes that way); revisit only if one appears.

**CLI (M1)**: `fsa-parse <folder> --out report.json|.csv` parses every PDF locally, with no
database and no network, and prints a per-file status table. Reports hold real order data, so
they are written under `samples/` (gitignored; `report.*` and `*.report.*` are ignored anywhere). This is what the owner uses for
concierge reports.

**Accuracy bars and ground truth** *(call)*
- Golden set: each real sample gets an expected JSON (own schema version) in
  `samples/invoices/` (gitignored). `python -m app.tools.label_helper` pre-fills it from the
  parser for a human to correct.
- Release gate on the real set: order ID and grand total exact on **100%**; item-line
  exact match (name, qty, unit price, line total) **≥ 98%** field-level; charges measured by
  precision/recall per `kind`.
- `python -m app.tools.scorecard` prints a per-file diff; with `--gate` (run by `scripts/check`,
  so by the pre-push hook and CI) it fails when the real set drops below the release bars.
  An empty `samples/` prints a loud `SKIPPED`, never a silent pass.
- Synthetic fixtures (reportlab, deterministic metadata/dates, committed with golden JSON)
  cover both layouts and edge cases so CI runs without real data: multiple quantities,
  half/full variants, add-ons, combos, coupons, zero delivery fee (Gold), tips, donations,
  round-off, multi-page, missing fields, non-Zomato PDF, image-only PDF (→ `image_pdf_unsupported`),
  password-protected PDF, malformed/bomb PDFs (sandbox tests).
- With explicit consent, concierge users' invoices join the golden set.

### 7.6 Security *(call)*

**JWT verification:** algorithm pinned to what Supabase's JWKS serves (reject `HS256`/`none`
on the asymmetric path); check `iss`, `aud = authenticated`, `exp`, `sub`,
`role = authenticated`; JWKS cached, refresh on unknown `kid` at most once a minute; tokens of
tombstoned/deleted users rejected (tokens can live up to an hour after deletion).

**Encryption:**
- AES-256-GCM, random 96-bit nonce per object, **AAD = `invoice_id|user_id|key_id`** so a blob
  cannot be swapped to another row or user. *(M2b note: `key_id` is the DEK's own id,
  `user_keys.dek_id`, so a master-key re-wrap changes no AAD; and the AAD now starts with a
  domain prefix, `pdf|invoice_id|user_id|dek_id` for the PDF and
  `snapshot|invoice_id|user_id|dek_id` for the snapshot, so a snapshot ciphertext placed at the
  PDF's path does not open as the PDF, nor the reverse. One helper builds both:
  `app.crypto.envelope.invoice_aad`.)*
- Per-user data key (DEK) in `user_keys`, wrapped by a master key from a keyring env var
  (`INVOICE_MASTER_KEYS={kid: key}` + `ACTIVE_MASTER_KID`). A re-wrap job rotates master keys.
  Deleting a user deletes their DEK, so backup copies of their PDFs/snapshots are unreadable.
  *(Superseded: a backup holds the wrapped DEK and the master key is not rotated on deletion, so backup copies stay readable with the master key until the backup expires; see the privacy notice, section 9, and the threat model, section 2.)*
- **Residual risk (documented):** master key and service-role key live on the API host, so
  encryption protects against Storage/backup leaks, not a fully compromised API host.

**Secrets:** pydantic-settings fails startup on missing keys; `.env.example` per package; only
`EXPO_PUBLIC_*` values reach the app bundle; CI fails if the bundle contains a service-role or
`sb_secret_` key; gitleaks in pre-push and CI.

**Rate limits (Postgres-backed):** uploads 30/user/hour (rejected uploads count), export
5/day, consent 10/hour, delete 3/hour; auth uses Supabase limits.

**Logging:** structured JSON with request IDs; a redaction filter for emails/phones/tokens;
never log auth headers, request bodies, PDF text or file names.

**Breach readiness:** `security_events` table; `docs/security/breach-runbook.md` covering key
rotation (service role, JWT, master key, HMAC key), DPDP intimation to affected users without
delay and a detailed report to the Board within 72 hours.

### 7.7 Privacy and data rights *(call unless marked)*

**Age:** consent screen requires "I am 18 or older"; without it the flow stops. Notice states
18+ only; a known minor's account is deleted. Play target audience 18+.

**Notice** (`docs/legal/privacy-notice-v1.md`, versioned, `notice_sha256` stored): itemised
data collected; purpose of each; retention of each (table below); processors; how to
withdraw; how to exercise access, correction, erasure, grievance and nomination rights; how to
complain to the Data Protection Board; users should upload only their own orders; the 30-day
PDF rule; backup window. English now, Hindi before production launch. Re-prompt on material
changes only.

**Consent flow:** short summary screen with the full notice one tap away; 18+ checkbox;
acceptance kept on device until sign-in, then `POST /v1/consent` creates the profile and
writes `consent_events` + `consent_audit`. Every data endpoint returns `consent_required`
until then. Re-checked on app resume, not only at cold start.

**Withdrawal = account deletion** (the app cannot work without processing invoices);
"Export my data" is offered first.

**Processors** (listed in the notice; DPA links in `docs/legal/processors.md`):
| Vendor | Data | Region |
|---|---|---|
| Supabase (DB, Storage, Auth) | All app data, email | Mumbai (ap-south-1) |
| Google (Sign-In) | Identity token at sign-in | Global |
| Email provider for OTP (e.g. Resend, chosen at M4) | Email address, OTP | Per vendor |
| API host (chosen at M4) | Transient request data | Nearest region to India |

**Retention schedule:**
| Data | Kept |
|---|---|
| Original PDF | 30 days, then deleted *(owner)* |
| Invoice snapshot (the redacted document described in `invoice_snapshots`, encrypted; none stored when redaction or table placement cannot be verified) | Life of the order; deleted with the account *(owner)* |
| Orders, items, charges, feedback, corrections | Until the user deletes, or 3 years of inactivity (48-hour warning email first) |
| `auth.users` email | Same as above |
| Failed-invoice rows | 90 days |
| `consent_events` | With the account |
| `consent_audit` | 3 years after the last event |
| `security_events`, access logs (no personal data) | 1 year (DPDP Rule 6) |
| On-device consent cache, temp PDFs | Cleared after sync / on app start |
| Backups | Provider window (Supabase free: none/short; documented); deleted users' PDFs crypto-shredded; after any restore, deletions are replayed from `consent_audit.account_deleted_at` *(Superseded by M2c-2 spec 6.13: deletions are replayed from the deletion ledger by `fsa-jobs replay-deletions`, and backups are not crypto-shredded; see the privacy notice, section 9.)* |

**Delete my data** (`DELETE /v1/me`): requires a sign-in within the last 5 minutes; sets a
tombstone first (checked inside the upload transaction); deletes the whole `{user_id}/`
Storage prefix, the user's DEK, all rows (cascade), then the auth user; records
`account_deleted_at` in `consent_audit`. Every step is retry-safe. Built so a web page can
reuse it later (Play requires a web deletion URL).

**Export** (`GET /v1/me/export`): every user table as JSON (catalog-driven, so new tables are
included automatically); PDFs listed with expiry dates.

**Correction:** `PATCH /v1/orders/{id}` for supported fields, audited in `order_corrections`.

**Feedback:** "Something's wrong" writes `parse_feedback`; the user may opt in to pin that PDF
beyond 30 days for debugging (default off, auto-released when resolved).

**Grievance:** contact email (owner to provide before staging), response within 90 days.

### 7.8 Android app *(call unless marked)*

**Session and storage:** supabase-js session stored with the LargeSecureStore pattern (AES key
in expo-secure-store, encrypted session in AsyncStorage); `startAutoRefresh`/`stopAutoRefresh`
on AppState; API client refreshes before upload and retries once on 401;
`android:allowBackup="false"`.

**Share sheet:** on receipt, the PDF is copied into app cache at once (the `content://`
permission is temporary) with a pending-upload record that survives consent and sign-in and
is deleted after upload or cancel; cold and warm starts handled; `launchMode=singleTask`;
accepts `application/pdf` and `application/octet-stream` (magic bytes checked); single and
multiple items; routed via expo-router's native-intent hook. System document picker only, no
storage permissions.

**Google Sign-In:** `@react-native-google-signin/google-signin` → Supabase `signInWithIdToken`;
Web client ID as `webClientId`; Android OAuth client registered with the debug keystore SHA-1
(and later the Play App Signing SHA-1, otherwise `DEVELOPER_ERROR`); nonce handled as Supabase
requires; Google provider configured in `supabase/config.toml` for local dev. Requires a
development build (not Expo Go).

**Versioning:** app sends `X-App-Version`; API returns 426 `app_update_required` below a minimum;
expo-updates configured with `runtimeVersion: { policy: "fingerprint" }` so OTA bundles never
reach an incompatible native build.

**View original invoice:** `GET /v1/invoices/{id}/pdf` (ownership check, `Cache-Control:
no-store`, `Content-Disposition: attachment`); app writes to cache and opens via an Android
intent/FileProvider; the cached copy is deleted when the app returns to the foreground and on
every start.

**Performance:** virtualised lists (FlashList/FlatList); tested on a 2–3 GB RAM device and at
360 dp width.

**Screens (mockups approved by the owner before any UI code):**
1. Welcome + sample "Aha" report built from fake data (value before sign-in)
2. Consent summary + 18+ confirmation (full notice one tap away)
3. Sign-in (Google, email → OTP code)
4. "How to get your Zomato invoice" illustrated guide (also reachable from Home)
5. Home: "so far" summary card + upload button (multi-select) + order list with status
6. Order detail: items, charges, totals, `needs_review` banner, "Something's wrong",
   correct a value, "View original invoice" (days left shown)
7. Share-sheet upload confirmation (single/multiple)
8. Settings: privacy notice, export, delete (re-auth), sign out

All screens: WCAG AA contrast, screen-reader labels, loading/empty/error states, small phones.
Visual design system (colour, type, spacing, dark mode, language: English/Hinglish copy)
is decided in the mockup step with the owner.

### 7.9 Product analytics *(call)*

First-party `events` table, written by the API, no third-party SDK, no personal data in
`props`. Events: `consent_shown`, `consent_accepted`, `signin_started`, `signin_completed`,
`upload_attempted`, `upload_result {status, error_code, ms}`, `order_viewed`,
`feedback_submitted`, `export_requested`, `account_deleted`. Activation (time to first parsed
order), upload success rate, `needs_review` rate per `parser_version` and per
`layout_fingerprint` are saved SQL queries in `docs/metrics.md`. A spike in parse failures is
the format-drift alarm. Disclosed in the notice under purpose "service improvement".

### 7.10 Error handling

One JSON shape `{ "error": { "code", "message", "request_id" } }` with stable codes
(`not_supported_invoice`, `unsupported_invoice_type`, `image_pdf_unsupported`,
`pdf_unprocessable`, `password_protected_pdf`, `file_too_large`, `too_many_pages`, `rate_limited`,
`consent_required`, `reauth_required`, `app_update_required`). The app maps codes to friendly
copy. Unexpected errors: logged with request ID (no personal data), retry offered.

### 7.11 Quality, testing and tooling *(call)*

**Test pyramid**
- *Unit:* parser (≥ 95% branch coverage), API services, app components (Jest + RNTL).
- *Integration:* pytest against local Supabase with real JWTs; JWT negative cases (expired,
  wrong issuer/audience, alg swap); IDOR tests (user A requests B's invoice/PDF/export);
  upload atomicity and duplicate handling; sandbox limits (bomb/huge/malformed PDFs).
- *Database:* pgTAP: `anon` denied everywhere; `authenticated` reads only own rows and cannot
  write; storage denied; functions not executable by `PUBLIC`; `consent_audit` append-only.
- *Data-rights tests (catalog-driven):* after `DELETE /v1/me` every user table has zero rows
  for that user, Storage prefix empty, DEK gone, auth user gone, audit row updated; partial
  failure retried; export contains every user table and no personal-data keys; purge tested
  with a frozen clock; log-capture test asserts no PDF text/tokens/emails in logs; master-key
  rotation test decrypts with an old key id.
- *E2E (local, emulator):* Maestro flows: consent → email OTP (read from local Mailpit) →
  upload synthetic PDF → order detail → feedback → export → delete. Not run in CI.
- *Accuracy:* parser scorecard (7.5).
- Coverage floors: parser ≥ 95% branch, API ≥ 90%.

**One check entrypoint:** `scripts/check` runs typecheck, lint, format check, unit,
integration, pgTAP, scorecard, type freshness, audits and gitleaks. CI and the pre-push hook
both call it (no duplicated check logic). Fails fast with a clear message if Docker is not
running.

**Hooks (lefthook, works in Git Bash and PowerShell):** pre-commit (format/lint staged),
commit-msg (commitlint, Conventional Commits), pre-push (`scripts/check`, gitleaks, verify the
pushed commits are signed).

**CI (GitHub Actions):** target under 15 minutes; app, API and DB jobs in parallel; caches for
uv, npm, Gradle; `supabase start` with only needed services; `concurrency: cancel-in-progress`;
actions pinned to commit SHAs; Android debug APK build on `main`/nightly only.

**Migrations:** forward-only, immutable once merged (CI check); CI runs `supabase db reset`
from zero then `supabase db diff` must be empty.

**Dependencies and scanning:** Dependabot (npm, uv/pip, github-actions); `pip-audit` and
`npm audit --omit=dev` fail on high severity; parser dependencies pinned; gitleaks.

**Git:** feature branches, signed commits (SSH key), private repo; branch protection on `main`
if the account has GitHub Pro (Student Developer Pack), otherwise enforced by the pre-push hook.

**Observability:** structured logs now; Sentry deferred to SP7 with `sendDefaultPii=false`, a
`beforeSend` scrubber, no request-body breadcrumbs or local variables, and declared in the
Play Data Safety form.

**Definition of Done (every task):** `scripts/check` green; Maestro green for UI changes; the
feature checked on a real device/emulator; `docs/PROGRESS.md` updated; commit signed.

### 7.12 Environments and deployment *(call)*

| Env | Where | Data |
|---|---|---|
| Local | Docker Supabase + local API + emulator/dev build | Synthetic + owner's own samples |
| Staging | Supabase cloud free (Mumbai) + free-tier API host near India + custom SMTP for OTP | Test users with real consent |
| Production | SP7 | — |

Each env has its own keys; CI uses test keys only. Distribution: Play Console internal testing
track (the $25 one-time Play developer fee is the only cost). The 30-day purge, orphan sweep
and inactivity jobs run on a scheduler in staging.

## 8. What the owner must provide

1. 5–10 real Zomato invoice PDFs (merchant and Zomato fee invoices if available) in
   `samples/invoices/`, and the time it took to download them.
2. A Google Cloud OAuth client (guided step by step).
3. GitHub login for the private repo; an SSH key for commit signing (guided). Whether the
   account has the Student Developer Pack.
4. A grievance/contact email for the privacy notice (before staging).
5. Play Console developer account ($25 one-time) before M4.
6. Approval of screen mockups before UI coding.

## 9. Owner decisions from the review

- **D1 — Sub-project order.** **Decided by owner:** adopt the founder reviewer's order
  (SP2 = Swiggy + basic dashboard + simple weekly email; quick-commerce and LLM fallback move
  to SP5). Section 1 updated.
- **D2 — Invoice snapshot retention.** Data/ML reviewer proposes keeping an encrypted
  snapshot of only the item/charge table (no name/address/phone/instructions) for the life of
  the order, so future parser and normalisation improvements can re-process orders after the
  PDF is deleted at 30 days. Disclosed in the notice; deleted with the account. Without it,
  re-parsing is impossible after 30 days. **Decided by owner: keep the snapshot.** The scope
  described above is superseded by A5 (the snapshot is the redacted document, and none is
  stored when redaction is unverified or a table line is unplaced) and A8 (snapshot v1,
  `snapshot_status`, wrapped-name rule).

## 10. Left to the builder

- Exact library versions (checked against current docs at build time).
- Internal module structure inside `app/` and `api/` following the patterns above.
- Exact parsing rules, driven by the real samples.
- Share-intent library choice, if it meets 7.8 in a development build.
- API host and SMTP vendor for staging, within free tiers and the processor rules.
- Sandbox mechanism on each OS (e.g. `multiprocessing` + resource limits on Linux, job objects
  or a constrained subprocess on Windows dev), meeting the limits in 7.3.

---

## Appendix A — Review log

Six expert-persona reviews (AI reviewers instructed to think as these roles), all
**APPROVE WITH CHANGES**. Every point was accepted unless listed below.

| Reviewer | Main points accepted |
|---|---|
| Staff mobile engineer | Secure session storage, share-intent lifecycle, flaky-network upload, app-version contract + fingerprint OTA, Google Sign-In config, safe PDF viewing, Play deletion URL, resume checks, low-end perf |
| Backend/security engineer | Sandboxed parsing, JWT rules, REVOKE-then-GRANT, AAD + per-user DEK + keyring, atomic upload + sweep, deletion tombstone/prefix/re-auth, Postgres rate limits, security events + runbook, PII in instructions/filenames, residual-risk note |
| Privacy/DPDP lead | 18+ gate, notice spec, processors + Mumbai region, full retention schedule, backups, consent purposes, grievance/breach, correction, HMAC on email + pseudonymous wording, third-party data note, Data Safety prep |
| Startup founder | Parser CLI as M1, staging + Play internal testing, multi-file upload, invoice-download timing test, "so far" summary, how-to guide, events analytics, "Something's wrong" feedback, sample report before sign-in, format-drift risk |
| QA/DevOps lead | Integration + E2E (Maestro) layers, accuracy numbers + scorecard, catalog-driven delete/export tests, single check script, lefthook, CI design, migration checks, type freshness, env/secrets, scanning, coverage floors, DoD |
| Data/ML engineer | Parser interface/registry + neutral naming, drift fingerprint + confidence, item structure, tax components + round-off, merchants table, IST handling, ground-truth strategy, currency/units, recomputed totals, dedupe by order+kind, discount funder |

**Not accepted / changed:**
| Point | Decision |
|---|---|
| Founder: cut email OTP | Kept: owner decision |
| Founder: cut `consent_audit` | Kept and strengthened: privacy reviewer showed it is the proof of consent/deletion |
| Founder: cut "View original invoice" | Kept: owner decision; secured per mobile/security reviews |
| Founder: cut key rotation, type-freshness check, branch protection | Kept: low cost; rotation via keyring is a few lines; protection is conditional on GitHub Pro |
| Founder: reorder sub-projects | Accepted by owner (D1) |
| Data/ML: lifetime snapshot | Accepted by owner (D2) |
| Data/ML: grand-total bar ≥ 99% | Raised to 100% (QA bar); totals are printed numbers, any miss is a bug |
