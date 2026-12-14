# M2b Upload Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A FastAPI service in `api/src/app/api/` that verifies Supabase JWTs, records consent, and stores uploaded Zomato PDFs end to end. Each upload is atomic, idempotent and encrypted. The result is an order, merchant, items, charges and snapshot in local Supabase, readable by the owner only.

**Architecture:**
- **HTTP layer:** sync FastAPI endpoints run in the threadpool. They call a sync psycopg 3 connection pool that logs in as `fsa_api_local`, a member of `fsa_api`.
- **Parsing:** the existing sandbox (`parse_pdf_sandboxed`) runs behind a semaphore.
- **Encryption:** PDFs and snapshots use AES-256-GCM with a per-user data key (DEK). The DEK is wrapped by a master key from the environment.
- **Storage:** PDFs go to Supabase Storage through its HTTP API with the service-role key.
- **Ingest:** one Postgres transaction writes the merchant, order, children and snapshot, and sets the invoice status.
- **Tests:** integration tests run against the real local stack with real ES256 tokens.

**Tech Stack:** Python 3.13/uv, FastAPI, pydantic-settings, psycopg 3 + psycopg_pool, PyJWT[crypto] (JWKS), cryptography (AESGCM), httpx, python-multipart. Local Supabase via the CLI 3.5.0 already in the repo. Before using any library API, check its installed version and docs (Context7, or the package's own docs).

**Spec:** `docs/superpowers/specs/2026-12-07-m2-backend-db-design.md` (M2 design; M2b is in 7.1, the ingest rules in 7.3, API conventions in 7.6, auth in 7.7, the quality bar in 7.8, re-upload and PDF rules in 7.9). It builds on `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md` (foundation: the upload flow in 7.3, the schema in 7.4, security in 7.6, consent in 7.7, error codes in 7.10, tests in 7.11). Also read `docs/M2-backlog.md`: the rows I2, T8R key id, "Rate limit isolation" and "Gate needs Docker" are M2b work.

## Global Constraints

- **Git:** branch `feat/m2b-upload-pipeline`. Signed Conventional Commits. No AI attribution lines anywhere. Push only when the owner asks.
- **Money and time:** money is integer paise and never a float. Dates are parsed in `Asia/Kolkata` and stored as `timestamptz`.
- **Migrations:** forward-only. A migration already on `main` (the six M2a files) is never edited; schema changes go in new migration files.
- **Database role:** the API connects as a member of `fsa_api` and never as `postgres` or `service_role`. Every query carries an explicit `user_id` predicate. Reads made for a user go through `as_user` (Task 3).
- **Service-role key:** used only for Storage calls (and Auth admin, in tests). It never appears in logs, errors or OpenAPI.
- **Errors:** the body is `{"error": {"code", "message", "request_id"}}`. Messages never echo input. `ApiErrorCode` is the parser's `ErrorCode` values plus `unauthorized`, `consent_required`, `app_update_required`, `rate_limited`, `not_a_pdf`, `upload_in_progress`, `validation_error`, `not_found` and `internal_error`.
  - Foundation 7.10's `app_update_required` is used. The M2 design's `upgrade_required` is the same thing; Task 1 records this in the design doc.
- **Request models:** `extra="forbid"` on every request and response model. Every path is under `/v1`.
- **App version header:** `X-App-Version` is required on every `/v1` request. If it is missing or older than `MIN_APP_VERSION` (semver), the API returns 426 `app_update_required`.
- **Never logged or returned:** auth headers, request bodies, PDF bytes or text, file names, emails, tokens.
- **Never stored:** the original file name, address or phone number.
- **Limits:**
  - Uploads: 30 per user per hour, and rejected uploads count.
  - Consent: 10 per user per hour.
  - Upload size: hard cap 5 MiB (5,242,880 bytes) on the PDF, enforced while streaming, before the body is buffered.
  - PDF retention: 30 days (`pdf_expires_at = uploaded_at + 30 days`).
  - Each rate-limit call runs in its own READ COMMITTED transaction.
- **Coverage floors:** `app.parsers` at least 95% branch (unchanged); `app.api` at least 90% branch.
- **No mocks** for Postgres, Auth or Storage. Fakes are allowed only for the clock and for fault injection.
- **`db`-marked tests:**
  - These tests need the local stack. Outside the gate they skip with a reason when the stack is unreachable. Inside `scripts/check` (`FSA_REQUIRE_DB=1`) they fail instead.
  - Each test creates its own users and deletes them afterwards.
- **Real samples:** never copy anything from `samples/` into tracked files. Real-sample results are reported as counts only.

## Review Focus

1. **Double tap:** the same PDF is uploaded twice at the same moment by one user. Expected: one invoice row, both responses carry the same `invoice_id`, no duplicate children, and the second response is either the stored result or 409 `upload_in_progress`. Test: Task 9 `test_concurrent_same_bytes_create_one_invoice`.
2. **Crash mid-upload:**
   - A failure after the Storage write but before commit leaves a row with no children, and no readable blob. Expected: the row ends `failed`/`pdf_unprocessable`, the blob is deleted, and re-uploading the same bytes parses again.
   - A hard crash leaves the row in `processing`. Expected: once that row is older than `STALE_PROCESSING_SECONDS` (120), a re-upload parses again.
   - Test: Task 9 `test_fault_at_each_step_leaves_no_partial_order` (parametrized over every fault point) and `test_stale_processing_row_is_reparsed` (frozen clock).
3. **Merchant-only then combined, and the reverse:** the same order arrives as a merchant-only PDF and as a combined PDF. Expected: the children come from the combined invoice whatever the upload order, `completeness` becomes `complete`, and totals equal the child sums. Test: Task 8 `test_better_ranked_invoice_replaces_children` and `test_worse_ranked_invoice_replaces_nothing`.
4. **Plain octet-stream uploads:** WhatsApp and Gmail send `application/octet-stream`, odd file names, or no file name. Expected: accepted on the `%PDF-` magic bytes, with the file name neither stored nor logged. Test: Task 9 `test_octet_stream_with_pdf_magic_is_accepted` and Task 10 `test_logs_hold_no_pdf_text_names_tokens_or_emails`.
5. **Rejected tokens:** a token for a user deleted or tombstoned since sign-in, an HS256 token signed with the legacy JWT secret, or a token expired by one second. Expected: 401 `unauthorized` every time, and an `auth_failed` security event. Test: Task 2 `test_token_rejections` (parametrized) and `test_tombstoned_user_is_rejected`.

---

### Task 1: API skeleton, settings, errors, logging and the gate

**Files:**
- Modify: `api/pyproject.toml`: dependencies `fastapi`, `pydantic-settings`, `psycopg[binary]`, `psycopg-pool`, `pyjwt[crypto]`, `cryptography`, `httpx`, `python-multipart`, `uvicorn`, each with the latest version floor. Add the script `fsa-api-openapi = "app.api.openapi_dump:main"`. Add the pytest marker `db`.
- Create: `api/src/app/api/__init__.py`, `app.py` (`create_app`), `settings.py`, `errors.py`, `logging.py`, `version.py`, `openapi_dump.py`, `routers/__init__.py`, `routers/health.py`
- Create: `api/openapi.json` (generated)
- Modify: `scripts/check`:
  - pytest measures `--cov=app` and enforces branch floors per package from the coverage JSON (`app.parsers` ≥ 95, `app.api` ≥ 90);
  - a new step fails when `api/openapi.json` is stale;
  - the db section moves **before** pytest, and pytest runs with `FSA_REQUIRE_DB=1`.
- Modify: `api/.env.example` with every setting below, with local values, or a generate command for keys.
- Modify: M2 design 7.6, with one line on `app_update_required`.
- Test: `api/tests/api/test_app.py`, `test_errors.py`, `test_logging.py`, `test_version.py`, `test_settings.py`

**Interfaces:**
- Produces:
  - **`Settings` (pydantic-settings, `env_file=api/.env`).** Startup fails on any missing secret. Fields:
    - `database_url: SecretStr`
    - `supabase_url: AnyHttpUrl`
    - `supabase_service_role_key: SecretStr`
    - `jwt_issuer: str` (default `f"{supabase_url}/auth/v1"`)
    - `invoice_master_keys: dict[str, SecretStr]` (base64 32-byte keys)
    - `active_master_kid: str`
    - `consent_hmac_keys: dict[str, SecretStr]`
    - `active_hmac_kid: str`
    - `consent_notice_version: str`
    - `consent_notice_sha256: str`
    - `min_app_version: str`
    - `max_concurrent_parses: int = 2`
    - `stale_processing_seconds: int = 120`
    - **Validators:** the active kids exist; every key decodes to 32 bytes; `consent_notice_sha256` matches `^[0-9a-f]{64}$`.
  - `get_settings() -> Settings` (cached).
  - `create_app(settings: Settings | None = None) -> FastAPI`.
  - `ApiError(code: ApiErrorCode, status: int, headers: dict[str, str] | None = None)` (exception).
  - `ApiErrorCode` (StrEnum, values above).
  - `error_body(code, request_id) -> dict`.
  - A fixed `SAFE_MESSAGES: dict[ApiErrorCode, str]`.
  - The request-ID middleware: it accepts an inbound `X-Request-ID` matching `^[A-Za-z0-9-]{1,64}$` and otherwise makes a uuid4. It echoes the ID in the response header and stores it in a contextvar `request_id_var`.
  - A JSON log formatter carrying `request_id`, plus a `RedactingFilter` that masks emails, 10-digit Indian mobile numbers, `eyJ…` JWTs, `sb_secret_…` and `Bearer …`.
  - `require_app_version` (dependency) → 426 `app_update_required`.
  - `GET /v1/health` → `{"status": "ok"}`. It needs the app version only, with no auth.
  - Validation errors map to 422 `validation_error`, and any unhandled exception to 500 `internal_error`. Both use the error body and are logged with the request ID only.

- [ ] **Step 1: Write failing tests.**
  - `test_missing_secret_fails_startup`: constructing `Settings` without `INVOICE_MASTER_KEYS` raises.
  - `test_health_needs_app_version`: no header → 426 with `body["error"]["code"] == "app_update_required"`. `"0.0.1"` with `MIN_APP_VERSION="1.0.0"` → 426. `"1.0.0"` → 200.
  - `test_unhandled_error_is_generic_500`: the code is `internal_error`, the message holds no exception text, and `request_id` equals the response's `X-Request-ID`.
  - `test_validation_error_does_not_echo_input`: the response text does not contain the posted value.
  - `test_bad_inbound_request_id_is_replaced`.
  - `test_redacting_filter_masks` (parametrized over an email, `9876543210`, `+91 98765 43210`, a JWT, `Bearer x`, `sb_secret_x`): the formatted record contains none of them.
  - `test_openapi_is_fresh`: `create_app().openapi()` equals the JSON in `api/openapi.json`.
- [ ] **Step 2: Run** `cd api && uv run pytest tests/api -q`. Expected: FAIL (no module `app.api`).
- [ ] **Step 3: Implement** the files above. In `openapi_dump.py`, `main()` writes `create_app(settings=<dummy settings>).openapi()` with `indent=2`, sorted keys and a trailing newline. The dummy settings come from a test-only constructor. They hold no real secrets and never appear in the output.
- [ ] **Step 4: Run** `uv run fsa-api-openapi`, then `uv run pytest tests/api -q`. Expected: PASS.
- [ ] **Step 5: Update `scripts/check`** as listed under Files. Run `bash scripts/check`. Expected: `All checks passed.`
- [ ] **Step 6: Commit** `feat(api): add the FastAPI skeleton, settings, error model and request logging`.

### Task 2: Local-stack test harness and JWT verification

**Files:**
- Create: `api/src/app/api/auth.py`
- Create: `api/tests/db_harness.py`: reads `npx supabase status -o json` once per session (check the key names this CLI version prints), creates users through the Auth admin API, gets tokens with the password grant, and deletes users. It also provides the `db` marker, which skips or fails per `FSA_REQUIRE_DB`.
- Create: `api/tests/conftest.py` fixtures `stack`, `make_user`, `api_client` (a `TestClient` with settings for the local stack and test-generated master and HMAC keys)
- Test: `api/tests/api/test_auth.py` (marked `db`)

**Interfaces:**
- Produces:
  - `@dataclass(frozen=True) class Caller: user_id: UUID; email: str; claims: Mapping[str, object]; issued_at: datetime`.
  - `current_caller` (FastAPI dependency) → `Caller`. It raises 401 `unauthorized`.
  - `JwksVerifier(jwks_url: str, issuer: str, clock: Callable[[], datetime])` with `.verify(token: str) -> Mapping[str, object]`.
  - `test_harness`: `make_user() -> TestUser(id, email, token)` and `stack.service_role_key`.
- **Rules:**
  - The algorithms come from the JWKS (`ES256` today), never `HS256` or `none`.
  - `aud == "authenticated"`, `role == "authenticated"`, `iss == settings.jwt_issuer`.
  - `exp` is checked with zero leeway.
  - `sub` must be a UUID, and the `email` claim is required.
  - The JWKS is cached. An unknown `kid` refreshes it at most once per 60 s.
  - A caller whose `profiles.tombstoned_at` is set is rejected. A missing profile is not a rejection, because consent creates it.
  - Each rejection writes `security_events(event='auth_failed', subject_hash=null, request_id)`.

- [ ] **Step 1: Write failing tests (`db`).**
  - `test_valid_token_yields_caller`.
  - `test_token_rejections`, parametrized over:
    - no header;
    - `Basic x`;
    - expired by 1 s, using the frozen clock;
    - wrong `aud`;
    - wrong `iss`;
    - an HS256 token signed with the stack's legacy JWT secret;
    - `alg: none`;
    - an unknown `kid` whose JWKS refresh does not contain it;
    - a tampered payload.

    Each case returns 401 with code `unauthorized`, and one new `auth_failed` security event exists.
  - `test_tombstoned_user_is_rejected` (set `tombstoned_at` directly as `postgres` in the test).
  - `test_jwks_refresh_is_rate_limited` (two unknown kids within 60 s → one fetch).
- [ ] **Step 2: Run** `uv run pytest tests/api/test_auth.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** `auth.py` with `jwt.PyJWKClient` or an equivalent cached fetch. Check the installed PyJWT's API first.
- [ ] **Step 4: Run** the tests. Expected: PASS. Also run them with Docker stopped and without `FSA_REQUIRE_DB`. Expected: SKIPPED with the reason "local Supabase not reachable".
- [ ] **Step 5: Commit** `feat(api): verify Supabase JWTs against the local JWKS`.

### Task 3: Database access, rate limits and security events

**Files:**
- Create: `api/src/app/db/__init__.py`, `pool.py`, `rate_limit.py`, `security_events.py`
- Test: `api/tests/db/test_pool.py`, `test_rate_limit.py` (marked `db`)

**Interfaces:**
- Produces:
  - `open_pool(settings) -> ConnectionPool` (opened in the app lifespan) and `get_conn()` (dependency).
  - `as_user(conn, caller: Caller) -> ContextManager[Connection]`. It opens a transaction, runs `set local role authenticated`, and sets `request.jwt.claims` to the verified claims as JSON with `set_config(..., true)`.
  - `take_rate_limit(pool, user_id: UUID, bucket: str, limit: int, window: timedelta) -> bool`. It runs in its own READ COMMITTED transaction that calls `public.take_rate_limit`.
  - `enforce_rate_limit(bucket, limit, window)`: a dependency factory that raises 429 `rate_limited` with a `Retry-After` header.
  - `BUCKETS = {"upload": (30, 1h), "consent": (10, 1h)}`.
  - `record_security_event(pool, event: str, request_id: str, subject_hash: str | None = None) -> None`.

- [ ] **Step 1: Write failing tests (`db`).**
  - `test_as_user_sees_only_own_rows`: insert an invoice for A and one for B as `fsa_api`; inside `as_user(A)`, `select count(*) from invoices` returns 1.
  - `test_as_user_cannot_write` (42501).
  - `test_rate_limit_allows_limit_then_refuses`: limit 3 → True ×3, then False.
  - `test_rate_limit_concurrent_calls_are_exact`: 20 threads with limit 5 → exactly 5 True.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(db): add the connection pool, as_user reads and rate limits`.

### Task 4: Consent

**Files:**
- Create: `api/src/app/api/routers/consent.py`, `api/src/app/api/consent.py`
- Test: `api/tests/api/test_consent.py` (marked `db`)

**Interfaces:**
- Produces:
  - `POST /v1/consent`, body `ConsentIn{notice_version: str, notice_sha256: str, age_confirmed: Literal[True]}` → 200 `ConsentOut{consent_version, consented_at}`.
  - In **one** transaction it:
    - upserts `profiles(id, consent_version, consented_at, last_active_at)`;
    - inserts `consent_events(purpose='parse_and_show_invoices', action='granted', …)`;
    - inserts `consent_audit(subject_hash, hmac_key_id, notice_version, age_confirmed, granted_at)`.
  - `subject_hash = HMAC-SHA256(active HMAC key, NFC(strip(casefold(email))))` as hex.
  - Errors:
    - a version or SHA other than the settings' current one → 422 `validation_error`;
    - `age_confirmed` false → 422 `validation_error`.
  - Rate bucket `consent`.
  - `require_consent` (dependency, after `current_caller`) → 403 `consent_required` unless `profiles.consent_version == settings.consent_notice_version`.

- [ ] **Step 1: Write failing tests (`db`).**
  - `test_consent_creates_profile_event_and_audit`: one row each; the audit row has no `user_id` column value derivable from the email.
  - `test_consent_is_idempotent_per_version`: a second POST adds one more event and audit row and returns the same version.
  - `test_wrong_notice_is_refused`.
  - `test_age_not_confirmed_is_refused`.
  - `test_require_consent_blocks_until_current`: with no consent, an endpoint guarded by `require_consent` returns 403; after consent it passes; after bumping the settings version it returns 403 again.
  - `test_consent_rate_limited_after_10`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): record consent and gate data endpoints on it`.

### Task 5: Envelope encryption and the DEK id (backlog T8R key id)

**Files:**
- Create: `supabase/migrations/<ts>_user_keys_dek_id.sql` (via `npx supabase migration new user_keys_dek_id`): `alter table public.user_keys add column dek_id uuid not null default gen_random_uuid()`, plus `unique (dek_id)`.
- Create: `supabase/tests/005_user_keys_test.sql` (the column exists, is not null and unique; clients still have no access).
- Create: `api/src/app/crypto/__init__.py`, `envelope.py`, `keys.py`
- Test: `api/tests/crypto/test_envelope.py`, `api/tests/crypto/test_keys.py` (`db`)

**Interfaces:**
- Produces:
  - `seal(dek: bytes, plaintext: bytes, aad: bytes) -> bytes`. Format: `b"FSA1" + nonce(12) + AESGCM ciphertext+tag`.
  - `open_sealed(dek: bytes, blob: bytes, aad: bytes) -> bytes`. It raises `DecryptError` on a bad header or a failed tag.
  - `invoice_aad(invoice_id: UUID, user_id: UUID, dek_id: UUID) -> bytes`, which is `f"{invoice_id}|{user_id}|{dek_id}".encode()`. The key id in the AAD is the **DEK id**, so a master-key re-wrap changes no AAD.
  - `wrap_dek(master: bytes, kid: str, dek: bytes, user_id: UUID) -> bytes` and `unwrap_dek(...)`. Both use AESGCM with AAD `f"dek|{user_id}|{kid}"`.
  - `UserKey(dek_id: UUID, dek: bytes)`.
  - `get_or_create_user_key(conn, settings, user_id) -> UserKey`. It is race-safe (`insert … on conflict (user_id) do nothing`, then select). It unwraps with `settings.invoice_master_keys[row.master_key_id]`, so an old kid still decrypts.

- [ ] **Step 1: Write failing tests.**
  - `test_round_trip`.
  - `test_wrong_aad_fails`: swapping in another invoice id or user id raises `DecryptError`.
  - `test_nonce_is_random`: two seals of the same plaintext differ.
  - `test_truncated_or_bad_header_fails`.
  - `test_unwrap_with_old_master_kid` (`db`): create the key under kid `k1`, switch active to `k2` while keeping `k1` in the keyring, and decrypt the same.
  - `test_concurrent_get_or_create_makes_one_key` (`db`, 2 threads).
- [ ] **Step 2: Run** `npm run db:reset && npm run db:test` and `uv run pytest tests/crypto -q`. Expected: FAIL.
- [ ] **Step 3: Implement.** Update the T8R key-id backlog row to say it is done this way.
- [ ] **Step 4: Run** the same commands. Expected: PASS.
- [ ] **Step 5: Commit** `feat(crypto): add per-user envelope encryption keyed by a DEK id`.

### Task 6: Storage client

**Files:**
- Create: `api/src/app/storage.py`
- Test: `api/tests/test_storage.py` (`db`)

**Interfaces:**
- Produces: `InvoiceStore(base_url, service_role_key, http: httpx.Client)` with three methods:
  - `.put(path: str, data: bytes) -> None` (`x-upsert: false`, content type `application/octet-stream`);
  - `.delete(path: str) -> None` (idempotent: a missing object is not an error);
  - `.get(path: str) -> bytes`, used in tests and by M2c.
  - It raises `StorageError` (no URL, key or body in the message).
  - The bucket is `invoices`. The path is always `f"{user_id}/{invoice_id}"`, built by `storage_path(user_id, invoice_id)`.
- **Bucket MIME types:** the bucket allows only `application/pdf`, but the stored object is ciphertext. Either upload with `content-type: application/pdf`, or add a forward migration that allows `application/octet-stream`. Prefer the header, with a code comment explaining why. Check what Storage actually enforces.

- [ ] **Step 1: Write failing tests (`db`).**
  - `test_put_get_delete_round_trip`.
  - `test_delete_missing_is_ok`.
  - `test_put_existing_path_fails` (no silent overwrite).
  - `test_anon_cannot_read_stored_object`: a plain GET with the anon key → 400 or 404.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(storage): add the private invoice blob store`.

### Task 7: Merchants and the name rule (ruling R21)

**Files:**
- Create: `api/src/app/db/merchants.py`
- Test: `api/tests/db/test_merchants.py` (`db`)

**Interfaces:**
- Produces:
  - `normalise_merchant_name(name: str) -> str`: NFC, casefold, whitespace collapsed, stripped.
  - `upsert_merchant(conn, platform: Platform, merchant: Merchant, user_id: UUID) -> UUID | None`.
  - **Keying:**
    - Returns `None` when the merchant has neither a GSTIN nor an FSSAI (the order then has a null `merchant_id`).
    - Keyed on (`platform`, `gstin`), or (`platform`, `fssai`) when there is no GSTIN, matching the partial unique indexes.
    - `state` comes from `app.parsers.gst`, and `city` stays null.
  - **Name reports:**
    - It upserts `merchant_name_reports(merchant_id, user_id, name_normalised)`. A user's later report replaces their earlier one.
    - It sets `merchants.name_raw` to this user's printed name only when `name_raw` is null and at least **2 distinct users** report the same `name_normalised`.

- [ ] **Step 1: Write failing tests (`db`).**
  - `test_same_gstin_reuses_merchant`.
  - `test_fssai_key_when_unregistered`.
  - `test_no_key_returns_none`.
  - `test_name_published_only_after_two_users`: one report → `name_raw` is null; a second user with the same normalised name → set; a second user with a different name → still null.
  - `test_state_from_gstin`.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(db): upsert merchants and publish names only after two reports`.

### Task 8: Ingest transaction and order merging (M2 design 7.3)

**Files:**
- Modify: `api/src/app/parsers/models.py`: add `ReviewReason.CONFLICTING_INVOICE = "conflicting_invoice"`, with a comment that it is set by ingest and never by a parser. Update `api/tests/repo/test_db_enums_match_parser.py` if it special-cases this value.
- Create: `api/src/app/db/ingest.py`
- Test: `api/tests/db/test_ingest.py` (`db`)

**Interfaces:**
- Consumes: `upsert_merchant` (Task 7), `seal` / `invoice_aad` / `UserKey` (Task 5).
- Produces:
  - `IngestResult(status: Literal["parsed","needs_review"], review_reasons: list[str], order_id: UUID | None)`.
  - `ingest(conn, *, user_id, invoice_id, outcome: ParseOutcome, key: UserKey, storage_path: str | None, now: datetime, fault: Callable[[str], None] = lambda _: None) -> IngestResult`.
  - The caller owns the transaction. Fault points are named `"merchant"`, `"order"`, `"children"`, `"totals"` and `"snapshot"`, and `fault(name)` is called after each step.
- **Rules (M2 design 7.3, in order):**
  1. **Tombstone check:** `select tombstoned_at from profiles where id = %s for share`. If it is set, raise `Tombstoned`.
  2. **Merchant:** upsert it.
  3. **Order:** create or find one only when `external_order_id`, `ordered_at` and `grand_total` are all present. Otherwise the invoice is `needs_review` with `missing_field` (added if absent), and it gets no order.
  4. **Rank:** `(doc_kind == combined, status == parsed)`, compared as a tuple.
  5. **When this invoice becomes the source:** it does so if the order has no source yet, or it ranks strictly higher than the current source. Then:
     - delete the current source's items and charges;
     - insert this invoice's items and charges, with `parent_item_id` resolved from `parent_line_no` and `source_invoice_id = invoice_id`;
     - set `completeness` to `complete` for `combined` and `merchant_only` otherwise;
     - take `ordered_at`, `merchant_id` and `merchant_name_raw` from this invoice.
  6. **Conflicting invoices:** if this invoice and the current source are both `parsed` and disagree on `ordered_at`, merchant GSTIN/FSSAI or the merchant-table totals, this invoice becomes `needs_review` with `conflicting_invoice` and replaces nothing. Ties keep the first.
  7. **Totals:** recompute `item_total`, `discount_total`, `fee_total`, `tax_total` and `grand_total` from the child rows with one SQL aggregate. Use the same charge-kind buckets as the parser's validation (check `app.parsers.validation`; do not duplicate its kind lists, import them).
  8. **Snapshot:** only if `outcome.snapshot` is set, insert `invoice_snapshots(invoice_id, user_id, ciphertext = seal(key.dek, snapshot.to_json().encode(), invoice_aad(...)), schema_version = SNAPSHOT_SCHEMA_VERSION)`.
  9. **Invoice row:** update it with `status`, `platform`, `doc_kind`, `external_order_id`, `parser_version`, `layout_fingerprint`, `confidence`, `review_reasons`, `snapshot_status`, `order_id`, `storage_path`, and `pdf_expires_at` (= `now + 30 days` when `storage_path` is set). Also set `profiles.last_active_at = now`.

- [ ] **Step 1: Write failing tests (`db`).** Build outcomes from the synthetic fixtures through `parse_document`; never use real samples.
  - `test_parsed_invoice_creates_order_children_snapshot`: the totals equal `sum()` over the children.
  - `test_better_ranked_invoice_replaces_children`: merchant-only first, then combined → the children's `source_invoice_id` is the combined invoice and `completeness = complete`.
  - `test_worse_ranked_invoice_replaces_nothing`: the reverse order.
  - `test_conflicting_parsed_invoice_is_flagged`.
  - `test_invoice_without_order_id_date_or_total_creates_no_order` (parametrized over the three).
  - `test_no_snapshot_row_when_outcome_has_none`: `snapshot_status` is stored as given.
  - `test_snapshot_decrypts_to_the_same_document`.
  - `test_tombstoned_user_ingest_raises`.
  - `test_fault_rolls_back_everything` (parametrized over the five fault points): after a rollback, no order, merchant report, children or snapshot exists, and the invoice row is unchanged.
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Keep each rule in its own small function. Write the SQL with parameters only.
- [ ] **Step 4: Run.** Expected: PASS.
- [ ] **Step 5: Commit** `feat(db): ingest parsed invoices into orders with source ranking`.

### Task 9: `POST /v1/invoices`

**Files:**
- Create: `api/src/app/api/routers/invoices.py`, `api/src/app/api/upload.py`
- Test: `api/tests/api/test_upload.py` (`db`)

**Interfaces:**
- Consumes: `current_caller`, `require_consent`, `enforce_rate_limit("upload")`, `get_or_create_user_key`, `InvoiceStore`, `ingest`, `parse_pdf_sandboxed`.
- Produces: `POST /v1/invoices` (multipart, field `file`) → `InvoiceOut{invoice_id: UUID, status, error_code: str | None, review_reasons: list[str], order_id: UUID | None, duplicate: bool}`. It returns 201 for a new row and 200 for a returned existing row.
- **Flow (foundation 7.3, plus M2 design 7.9):**
  1. Auth, consent and the rate limit (a rejected upload has already counted).
  2. Stream the body, and stop with 413 `file_too_large` as soon as the file part exceeds 5,242,880 bytes or the request exceeds that plus 64 KiB. Reject early when `Content-Length` already says so.
  3. Require `%PDF-` magic bytes whatever the content type. Otherwise return 415 `not_a_pdf` and record the security event `pdf_rejected`. No row is created.
  4. Compute the SHA-256. Run `insert … on conflict (user_id, sha256) do nothing returning id`. On conflict, read the existing row through `as_user`:
     - `processing` younger than `stale_processing_seconds` → 409 `upload_in_progress`;
     - `failed` with `pdf_unprocessable`, or `processing` that is stale → parse again on the same row;
     - otherwise → 200 with the stored result and `duplicate: true`.
  5. Parse under a `threading.BoundedSemaphore(settings.max_concurrent_parses)`.
  6. **Failed outcome:** one transaction sets `failed` and the `error_code`, with no PDF stored → 201.
  7. **Parsed or needs_review:** `get_or_create_user_key`, then `seal` the PDF with `invoice_aad`, then `InvoiceStore.put`, then one transaction runs `ingest`. On any exception after `put`, delete the blob (best effort, logged), mark the row `failed`/`pdf_unprocessable` in a new transaction, and return 500 `internal_error`.
- **Never logged:** the file name. The `filename` field is never read into a model.

- [ ] **Step 1: Write failing tests (`db`).** Upload with synthetic fixture PDFs.
  - `test_upload_parsed_end_to_end`: 201; the order is readable as user A through PostgREST with A's token; `storage.objects` has the path; the blob does not start with `%PDF`; it decrypts to the uploaded bytes.
  - `test_duplicate_returns_stored_result` (200, `duplicate: true`, same id).
  - `test_retryable_failure_is_reparsed`.
  - `test_deterministic_failure_is_returned` (a `too_many_pages` fixture is uploaded twice → the same failed row, no PDF stored).
  - `test_failed_invoice_stores_no_pdf`.
  - `test_file_too_large_is_rejected_before_buffering`: a 5 MiB + 1 body yields 413, and the server read at most cap + 64 KiB + one chunk. Measure with a counting stream.
  - `test_exactly_5_mib_is_accepted_for_size` (it then fails parsing, which is fine).
  - `test_not_a_pdf_is_415_and_creates_no_row`.
  - `test_octet_stream_with_pdf_magic_is_accepted`.
  - `test_upload_requires_consent`.
  - `test_upload_rate_limited_after_30` (the window is faked through the DB row; do not upload 31 times for real).
  - `test_user_b_cannot_see_user_a_upload`: the same bytes uploaded by B create B's own row; B cannot read A's invoice through PostgREST or the API; timings are not asserted.
  - `test_concurrent_same_bytes_create_one_invoice` (2 threads).
  - `test_fault_at_each_step_leaves_no_partial_order`: inject at `"after_put"` and at each ingest fault point; then the row is `failed`, there is no order, no snapshot and no blob, and a re-upload is `parsed`.
  - `test_stale_processing_row_is_reparsed` (frozen clock).
- [ ] **Step 2: Run.** Expected: FAIL.
- [ ] **Step 3: Implement.** Keep the endpoint thin and put the flow in `upload.py` as small functions. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** `bash scripts/check`. Expected: `All checks passed.`, with the `app.api` branch coverage at least 90%.
- [ ] **Step 5: Commit** `feat(api): add the atomic, idempotent, encrypted invoice upload`.

### Task 10: Real samples end to end and the log-capture test

**Files:**
- Create: `api/tests/real/test_real_upload.py` (local only; skips without samples, like the other `tests/real` files)
- Create: `api/tests/api/test_log_privacy.py` (`db`)

**Interfaces:**
- Consumes: the harness, `tests.golden.comparable` and `load_expected`.

- [ ] **Step 1: Write the tests.**
  - `test_real_samples_upload_and_read_back`: for each real PDF with a golden, upload it as one user, read the order, items and charges back through PostgREST with that user's token, and compare to the golden with `comparable`. Report counts only.
  - `test_logs_hold_no_pdf_text_names_tokens_or_emails`: capture all log records (root logger, JSON output) during a consent and an upload of a synthetic fixture named `Ravi Kumar 9876543210.pdf`. Assert that no record contains:
    - the user's email;
    - the token;
    - the file name;
    - any word of the fixture's customer name (`FAKE_PII_MARKERS`);
    - the service-role key.
- [ ] **Step 2: Run** `uv run pytest tests/real tests/api/test_log_privacy.py -q`. Expected: PASS, with the real-sample count printed (5 of 5 match). Fix any leak found before moving on.
- [ ] **Step 3: Commit** `test(api): upload real samples end to end and pin log privacy`.

### Task 11: Threat model, docs, security review, PR

**Files:**
- Create: `docs/security/threat-model.md`. It covers:
  - assets: PDFs, snapshots, orders, keys, tokens;
  - actors: another user, a stolen token, a malicious PDF, a leaked backup, a compromised API host;
  - for each, the control and the test that pins it;
  - the residual risks, including master key and service-role key on the host, the P1 heuristic, and no OS network sandbox.
- Modify: `docs/M2-backlog.md`: close I2 (M2b writes), T8R key id and "Rate limit isolation"; add any new hand-offs for M2c.
- Modify: `docs/PROGRESS.md` (M2b entry: test counts, coverage, real-sample count); `CLAUDE.md` (status M2b done and next M2c; commands `fsa-api-openapi`, running the API locally with `uv run uvicorn app.api.app:create_app --factory`; structure `app/api`, `app/db`, `app/crypto`).

- [ ] **Step 1:** Write the docs.
- [ ] **Step 2: Run** `bash scripts/check`. Expected: `All checks passed.`
- [ ] **Step 3: Commit** `docs: record M2b and add the threat model`.
- [ ] **Step 4:** Run `/security-review` on the branch, and fix each finding in its own commit with a test. Then do the final whole-branch review. Push and open the PR when the owner asks.
