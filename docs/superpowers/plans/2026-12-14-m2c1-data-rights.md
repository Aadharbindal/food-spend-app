# M2c-1 Data Rights Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every endpoint a user needs to see, correct, export and erase their own data: `GET /v1/me/export`, `DELETE /v1/me`, `PATCH /v1/orders/{id}`, `DELETE /v1/orders/{id}`, `POST /v1/feedback`, `GET /v1/invoices/{id}/pdf` and `DELETE /v1/invoices/{id}`. It also covers the M6 layering refactor that the M2c-2 jobs need and the two M2b re-review Minors.

**Architecture:**
- **Layering first.** `Settings` moves to `app.config`, and `Caller` and the subject hash move to `app.identity`. The `request.app.state` accessors move to `app.api.state`. After this, `app.db`, `app.crypto`, `app.storage`, `app.config` and `app.identity` never import `app.api` or `fastapi`.
- **Domain logic** lives in `app.db` (`feedback`, `corrections`, `item_deletion`, `rebuild`, `export`, `deletion`), so M2c-2 jobs can reuse it. Routers stay thin.
- **Writes** take `lock_live_profile` first, inside `read_committed_transaction`. Reads made for a user run under `as_user`.
- **One SQL definition** decides when a PDF is held: `public.pdf_held_until`. It is used by the PDF route, the export and the feedback pin check, and later by `purge-pdfs`.
- **External calls.** Account deletion and the export's email use a small Auth admin client (`app.identity.auth_admin`). The Storage prefix delete is added to `InvoiceStore`.

**Tech Stack:** Python 3.13/uv, FastAPI, pydantic v2, psycopg 3 + psycopg_pool, httpx, cryptography, local Supabase (CLI pinned in `package.json`), pgTAP. Before using a Storage or Auth admin endpoint, check its request and response shape against the local stack. Check any library API against the installed version.

**Spec:** docs/superpowers/specs/2026-12-14-m2c1-data-rights-design.md (section 7.11 overrides earlier text in it). It builds on `2026-12-07-m2-backend-db-design.md` and on sections 7.6, 7.7 and 7.11 of `2026-12-06-foundation-zomato-parser-design.md`. Also read `docs/M2-backlog.md`.

## Global Constraints

- **Git:** branch `feat/m2c1-data-rights`. Signed Conventional Commits with no AI attribution line. Run `bash scripts/check` before every commit; expect `All checks passed.` Push only when the owner asks.
- **Money:** integer paise, never float. `quantity` is numeric and > 0 (0.5 stays valid). `line_total` ≥ 0. A discount is never positive.
- **Migrations:** forward-only new files (`npx supabase migration new <name>`). Every migration also gets a pgTAP update. No merged migration is ever edited.
- **Database role:** the API connects as `fsa_api` only, and every query has an explicit `user_id` predicate.
- **Reads for a user:** they go through `as_user`. The exceptions run as `fsa_api`: the catalog query, the `consent_audit` lookup, `user_keys` and `invoice_snapshots` reads.
- **Writes:** every write that can race an upload takes `lock_live_profile` in `read_committed_transaction`. Deletion step 1 is the one exception: it uses `lock_profile` and admits a tombstone.
- **Foreign rows:** a row of another user is answered exactly like a missing one, 404 `not_found`, never 403.
- **New error codes:** `reauth_required` (403), `pdf_not_available` (409), `invoice_processing` (409), each with a fixed safe message and listed per route in OpenAPI.
- **Request rules:** every body model has `extra="forbid"`, and every path is under `/v1`. `X-App-Version` is required. Current consent is required on every new route except `DELETE /v1/me`.
- **Rate buckets:** `export` 5 per day; `delete` 3 per hour; `pdf` 60 per hour; `correction` 60 per hour; `feedback` 30 per hour; `item_delete` 60 per hour.
- **Security events:** `export_requested`, `account_deleted`, `order_deleted`, `invoice_deleted` and `pdf_viewed`. Each carries the caller's subject hash (active HMAC key), never an ID or a name.
- **Recent sign-in:** the newest `amr[].timestamp` must be within 5 minutes of the server clock. A token without `amr` is refused, and so is one whose newest timestamp is more than `IAT_FUTURE_SKEW` (60 s) ahead.
- **Feedback pins:** a pin lasts at most 60 days from the earliest open pin's `pinned_at`. A note is ≤ 2000 characters, and `field_path` is ≤ 200.
- **Response headers:**
  - every new route: `Cache-Control: no-store`;
  - export: `Content-Disposition: attachment; filename="food-spend-export.json"`;
  - PDF: `Content-Disposition: attachment; filename="invoice.pdf"` and `Content-Type: application/pdf`.
- **Never logged or returned in errors:** PDF bytes, export content, emails, merchant or dish names, feedback notes, tokens. Logs carry error classes, SQLSTATEs and Storage statuses only.
- **Coverage floors:** `app.parsers` 95% (required). `app.api`, `app.db`, `app.crypto`, `app.storage`, `app.config` and `app.identity` 90% (required). Each floor counts both in branch terms and in statements + branches.
- **OpenAPI:** run `cd api && uv run fsa-api-openapi` after every endpoint change.
- **Zero duplicated code.** Move code; never copy it.
- **No mocks** for Postgres, Auth or Storage. The only fakes are `FakeClock` and fault hooks.
- **`db`-marked tests** use the existing harness (`stack`, `make_user`, `uploader`, `api_client`, `clock`), and each test creates its own users.
- **Samples:** never open or copy anything under `samples/`.

## Review Focus

1. **Double tap on "Delete my account":** two `DELETE /v1/me` requests arrive at once. Expected: both answer 204, exactly one `account_deleted` event is written, and nothing is left. Test: Task 8 `test_two_deletes_at_once_both_answer_204_with_one_event`.
2. **Deleting an account that never consented:** the user signed in, declined the notice, and asks to delete. There is no profile and no rows. Expected: 204 and the auth user is gone. Test: Task 8 `test_user_who_never_consented_can_delete`.
3. **A correction the table checks refuse:** for example a positive discount, a tax charge re-kinded while its tax fields are set, totals pushing `grand_total` below 0, or an amount above the bigint range. Expected: 422 `validation_error` with no correction row and no change (never 500). Test: Task 4 `test_correction_refused_by_a_table_check_is_422_and_writes_nothing`.
4. **A held PDF whose blob is gone** (a crash, or a sweep): the row says the PDF is held but Storage has no object. Expected: 404 `not_found`, not 500, with the Storage status logged. Test: Task 3 `test_held_pdf_with_missing_blob_is_404`.
5. **NUL or lone-surrogate text in a body** (`note`, `raw_name`, `merchant_name_raw`): Postgres text cannot hold U+0000, and a surrogate cannot be UTF-8 encoded. Expected: 422, never 500. Tests: Task 2 `test_feedback_text_with_nul_or_surrogate_is_422` and Task 4 `test_correction_text_with_nul_or_surrogate_is_422`.

---

## File Structure

| File | Responsibility |
|---|---|
| `api/src/app/config/__init__.py`, `settings.py`, `version.py`, `http.py` | `Settings`, `get_settings`, `KEY_BYTES`, `key_bytes`, `SHA256_HEX` and `ENV_FILE` (moved from `app/api/settings.py`). `parse_version` (moved from `app/api/version.py`). `SERVICE_HTTP_TIMEOUT`, shared by the Storage and Auth admin clients |
| `api/src/app/identity/__init__.py`, `caller.py`, `subject.py`, `auth_admin.py` | `Caller` (moved from `app.api.auth`). `normalise_email`, `subject_hash` and `subject_hashes` (moved from `app.api.consent`). `AuthAdminClient`, which looks up a user's email and deletes the user through the Auth admin API |
| `api/src/app/api/state.py` | `pool_of`, `settings_of`, `invoice_store_of`, `auth_admin_of` and `RequestContext` (renamed from `upload.UploadContext`) |
| `api/src/app/api/models.py` | `PlainText`: a string with no U+0000 and no surrogate, for every free-text body field |
| `api/src/app/api/errors.py` | the three new codes; `ERROR_STATUS`; `error_responses(*codes)` |
| `api/src/app/api/auth.py` | `deletion_caller` and `check_recent_sign_in` |
| `api/src/app/api/routers/feedback.py`, `orders.py`, `me.py`; `invoices.py` (modified) | the routes |
| `api/src/app/api/invoice_deletion.py` | the `DELETE /v1/invoices/{id}` flow: plan, prepare the rebuild source (replay or sandboxed parse), apply, retry once |
| `api/src/app/db/errors.py` | `NotFound` and `InvoiceProcessing` |
| `api/src/app/db/profiles.py` | `lock_profile` plus the existing `lock_live_profile` |
| `api/src/app/db/feedback.py` | `record_feedback`, with the pin rules |
| `api/src/app/db/pdfs.py` | `held_pdf_path`, a thin wrapper over `public.pdf_held_until` |
| `api/src/app/db/order_children.py` | moved from `ingest.py`: source rank, child writer, child delete, source fields, totals aggregate |
| `api/src/app/db/orders.py` | `read_order`, the order with its items and charges, read as the caller |
| `api/src/app/db/corrections.py` | `correct_order` |
| `api/src/app/db/rebuild.py` | `read_order_state`, `rebuild_candidates`, `replay_snapshot` and `rebuild_order` (M2c-2 `reparse` reuses them) |
| `api/src/app/db/item_deletion.py` | `delete_order`, `plan_invoice_deletion` and `delete_invoice` |
| `api/src/app/db/export.py` | `EXPORT_REGISTRY`, `user_tables` and `build_export` |
| `api/src/app/db/deletion.py` | `delete_account`: the five steps, each idempotent |
| `api/src/app/storage/store.py` | `delete_user_prefix`, plus `delete_blobs_best_effort` (moved from `upload._delete_blob`) |
| `api/src/app/crypto/keys.py` | `get_user_key`, which reads a key and never creates one |
| `supabase/migrations/<ts>_feedback_pin_time.sql`, `<ts>_order_corrected_at.sql` | the two migrations |
| `supabase/tests/007_feedback_pins_test.sql`, `008_order_corrected_at_test.sql` | their pgTAP tests |
| `api/tests/order_support.py` | moved from `tests/db/test_ingest.py`: `outcome_of`, `run_ingest`, `invoice_row`, `printed_merchant`. Plus `seed_order(...)`, which ingests fixture outcomes and puts their sealed PDFs |

---

### Task 1: M6 layering: `app.config`, `app.identity`, `app.api.state`

**Files:**
- Create: `api/src/app/config/__init__.py` and `settings.py` (moved from `app/api/settings.py`, without `settings_of`); `version.py` (moved from `app/api/version.py`); and `http.py` (`SERVICE_HTTP_TIMEOUT = httpx.Timeout(30.0, connect=5.0)`, moved from the constants in `storage/store.py`).
- Create: `api/src/app/identity/__init__.py`, `caller.py` (`Caller`, moved from `app/api/auth.py`) and `subject.py` (`normalise_email` and `subject_hash`, moved from `app/api/consent.py`).
- Create: `api/src/app/api/state.py`, with `pool_of` (moved from `app/db/pool.py`), `settings_of`, `invoice_store_of`, and `RequestContext` (moved and renamed from `upload.UploadContext`).
  - Spec 7.9 names `app.api.dependencies` as the home of `pool_of`. That module imports `app.api.auth`, and `auth` needs `pool_of`, so putting it there would make an import cycle. `state.py` breaks the cycle; record this in the spec's 7.9 as a one-line note.
- Delete: `api/src/app/api/settings.py`, `api/src/app/api/version.py`.
- Modify: every importer (`git grep -n "app.api.settings\|app.api.version\|pool_of\|UploadContext\|normalise_email\|subject_hash\|import Caller"`), `app/db/pool.py` (`as_user` imports `Caller` from `app.identity` and the `TYPE_CHECKING` block goes), `api/tests/db_harness.py`, `api/tests/conftest.py`.
- Modify: `scripts/check`: the floors become `app.parsers=95! app.api=90! app.db=90! app.crypto=90! app.storage=90! app.config=90! app.identity=90!`.
- Move: `tests/api/test_settings.py` and `tests/api/test_version.py` to `tests/config/`; the `subject_hash` tests in `tests/api/test_consent.py` to `tests/identity/test_subject.py` (`git mv`, then fix the imports).
- Test: `api/tests/repo/test_layering.py`

**Interfaces:**
- Produces:
  - `app.config`: `Settings`, `get_settings() -> Settings`, `KEY_BYTES`, `key_bytes(keys, kid) -> bytes`, `SHA256_HEX`, `ENV_FILE`, `parse_version(text: str) -> tuple[int, int, int] | None`, and `SERVICE_HTTP_TIMEOUT`.
  - `app.identity`: `Caller`, `normalise_email(email: str) -> str` and `subject_hash(settings: Settings, email: str) -> tuple[str, str]`.
  - `app.api.state`:
    - `pool_of(request) -> Pool`;
    - `settings_of(request) -> Settings`;
    - `invoice_store_of(request) -> InvoiceStore`;
    - `RequestContext` (the fields of the old `UploadContext`) with `RequestContext.of(request) -> RequestContext`.
  - Behaviour is unchanged; this is a pure move.

- [ ] **Step 1: Write the failing test** `test_lower_layers_never_import_the_http_layer`, parametrized over `("app.db", "app.crypto", "app.storage", "app.config", "app.identity")`. It parses every `.py` file of the package with `ast` and collects every `Import`/`ImportFrom` module, including those inside `if TYPE_CHECKING:`. Then:
  ```python
  assert not [m for m in imported if m == "fastapi" or m.startswith(("fastapi.", "starlette", "app.api"))]
  assert files  # the package exists, so the check is not vacuous
  ```
- [ ] **Step 2: Run** `cd api && uv run pytest tests/repo/test_layering.py -q`. Expected: FAIL (`app.config` has no files; `app.db.pool` imports `fastapi`).
- [ ] **Step 3: Implement** the moves listed above. `app/config/__init__.py` and `app/identity/__init__.py` re-export their public names with an `__all__`. Run `uv run fsa-api-openapi`; expected: no diff.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: PASS, the same test count as before plus the layering test. Run `bash scripts/check`. Expected: `All checks passed.`, with `app.config` and `app.identity` both reported `ok`.
- [ ] **Step 5: Commit** `refactor(api): move settings and identity out of the HTTP layer`.

### Task 2: Feedback pins, the held-PDF predicate and `POST /v1/feedback`

**Files:**
- Create: `supabase/migrations/<ts>_feedback_pin_time.sql`, `supabase/tests/007_feedback_pins_test.sql`
- Create: `api/src/app/db/errors.py`, `api/src/app/db/feedback.py`, `api/src/app/api/models.py`, `api/src/app/api/routers/feedback.py`
- Modify: `api/src/app/api/errors.py`, `api/src/app/api/routers/__init__.py`, `api/src/app/api/routers/consent.py` and `invoices.py` (the new `error_responses` signature), `api/src/app/db/rate_limit.py`, `api/openapi.json`
- Test: `api/tests/api/test_feedback.py` (`db`), `api/tests/api/test_errors.py`

**Migration (forward-only):**
- `alter table public.parse_feedback add column pinned_at timestamptz`;
- `alter table public.invoices drop column pinned_for_feedback`;
- three functions, each `language sql stable security invoker set search_path = ''`. This is the single definition of the 60-day rule and of "held":

```sql
create function public.feedback_pin_cap() returns interval language sql immutable
  security invoker set search_path = '' as $$ select interval '60 days' $$;
-- Earliest pinned_at among the invoice's open feedback still inside the cap; null if none.
create function public.active_pin_started_at(p_invoice_id uuid, p_user_id uuid, p_now timestamptz)
returns timestamptz ... as $$
  select min(f.pinned_at) from public.parse_feedback f
  where f.invoice_id = p_invoice_id and f.user_id = p_user_id and f.status = 'open'
    and f.pinned_at > p_now - public.feedback_pin_cap() $$;
-- Until when the invoice's PDF is held; null when it is not held at p_now.
create function public.pdf_held_until(p_invoice_id uuid, p_user_id uuid, p_now timestamptz)
returns timestamptz ... as $$
  select h.until from (
    select greatest(i.pdf_expires_at,
                    public.active_pin_started_at(i.id, i.user_id, p_now) + public.feedback_pin_cap())
      as until
    from public.invoices i
    where i.id = p_invoice_id and i.user_id = p_user_id
      and i.storage_path is not null and i.pdf_deleted_at is null) h
  where h.until > p_now $$;
```
- `grant execute` on all three to `fsa_api` and `authenticated` only. They are invoker functions under RLS, so a client learns nothing it cannot already read. A comment in the migration says so.

**Interfaces:**
- Consumes: `lock_live_profile`, `read_committed_transaction`, `as_user`, `enforce_rate_limit`, `require_consent`, `subject_hash`.
- Produces:
  - `app.db.errors`: `class NotFound(Exception)` and `class InvoiceProcessing(Exception)`.
  - `app.db.feedback`:
    - `class PdfNotAvailable(Exception)`;
    - `@dataclass(frozen=True) class FeedbackRecord: feedback_id: UUID; pinned_at: datetime | None`;
    - `record_feedback(conn, *, user_id: UUID, invoice_id: UUID, field_path: str | None, note: str | None, pin_pdf: bool, now: datetime) -> FeedbackRecord`. It runs in its own RC transaction and does:
      1. `lock_live_profile`;
      2. `select status, public.pdf_held_until(id, user_id, %(now)s) from invoices where id and user_id for no key update`. No row raises `NotFound`;
      3. with `pin_pdf`, unless the status is `parsed` or `needs_review` and the held date is not null, raises `PdfNotAvailable` (nothing is written);
      4. `pinned_at = coalesce(public.active_pin_started_at(...), now)`;
      5. inserts the row.
  - `app.api.models.PlainText = Annotated[str, AfterValidator(...)]`: a value holding `"\x00"` or any character of category `Cs` fails validation (422).
  - `app.api.errors`:
    - `ApiErrorCode.PDF_NOT_AVAILABLE = "pdf_not_available"`, `REAUTH_REQUIRED = "reauth_required"` and `INVOICE_PROCESSING = "invoice_processing"`, each with a `SAFE_MESSAGES` entry;
    - `ERROR_STATUS: Mapping[ApiErrorCode, HTTPStatus]`;
    - `error_responses(*codes: ApiErrorCode) -> dict[int | str, dict[str, Any]]`. It groups codes by status, and one status's description names every code it carries. It replaces the status-keyed version; the existing routes pass codes.
  - `BUCKETS["feedback"] = RateLimit(30, timedelta(hours=1))`.
  - `POST /v1/feedback`:
    - body `FeedbackIn{invoice_id: UUID, field_path: PlainText | None (max_length=200), note: PlainText | None (max_length=2000), pin_pdf: StrictBool = False}`;
    - answer 201 `FeedbackOut{feedback_id: UUID, status: Literal["open"], pinned_at: datetime | None}`;
    - errors: 404 `not_found`, 409 `pdf_not_available`.

- [ ] **Step 1: Write the failing tests.**
  - pgTAP `007`:
    - `hasnt_column('public','invoices','pinned_for_feedback')`;
    - `has_column` and `col_type_is` for `parse_feedback.pinned_at timestamptz`, which is nullable;
    - `pdf_held_until` returns:
      - `pdf_expires_at` for a held PDF;
      - `pinned_at + 60 days` for an expired PDF with an open pin 10 days old;
      - null when that pin is resolved, or when it is 61 days old;
      - null when `pdf_deleted_at` is set, when `storage_path` is null, or for another user's id;
    - `function_privs_are` for all three functions: `fsa_api` and `authenticated` may execute; `anon` and `public` may not.
  - `test_feedback.py` (`db`):
    - `test_feedback_without_pin_is_201_open`:
      ```python
      assert r.status_code == 201 and r.json()["status"] == "open" and r.json()["pinned_at"] is None
      ```
    - `test_pin_on_a_held_pdf_sets_pinned_at`: `pinned_at == clock()`.
    - `test_repin_keeps_the_earliest_pinned_at`: advance the clock 5 days; the second pin returns the first `pinned_at`.
    - `test_pin_refused_when_pdf_not_held`, parametrized over `failed`, `expired` (clock past `pdf_expires_at`) and `deleted` (`pdf_deleted_at` set as superuser):
      ```python
      assert r.status_code == 409 and r.json()["error"]["code"] == "pdf_not_available"
      assert feedback_rows(user) == []
      ```
    - `test_feedback_on_another_users_invoice_is_404`: B's invoice → 404, and B's rows are unchanged.
    - `test_feedback_text_with_nul_or_surrogate_is_422`: a note `"a\u0000b"`, and a note sent as raw JSON `"\ud800"` → 422, and no row exists.
    - `test_note_over_2000_chars_is_422`.
    - `test_feedback_requires_consent`.
    - `test_feedback_rate_limited_after_30` (fake the window through the `rate_limits` row, as M2b did).
  - `test_errors.py`: `test_error_responses_groups_codes_by_status`. `error_responses(UPLOAD_IN_PROGRESS, PDF_NOT_AVAILABLE)[409]["description"]` names both codes.
- [ ] **Step 2: Run** `npm run db:reset && npm run db:test` and `cd api && uv run pytest tests/api/test_feedback.py tests/api/test_errors.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** the files above. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** the same commands. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): add feedback with 60-day PDF pins and one held-PDF predicate`.

### Task 3: `GET /v1/invoices/{id}/pdf`

**Files:**
- Create: `api/src/app/db/pdfs.py`
- Modify: `api/src/app/crypto/keys.py`, `api/src/app/api/routers/invoices.py`, `api/src/app/db/rate_limit.py`, `api/openapi.json`
- Test: `api/tests/api/test_pdf_view.py` (`db`), `api/tests/crypto/test_keys.py`

**Interfaces:**
- Consumes: `public.pdf_held_until` (Task 2), `InvoiceStore.get`, `open_sealed`, `invoice_aad(InvoiceBlob.PDF, ...)`, `NotFound`.
- Produces:
  - `app.db.pdfs.held_pdf_path(conn, caller: Caller, invoice_id: UUID, now: datetime) -> str | None`. It runs under `as_user`: `select storage_path from invoices where id and user_id and public.pdf_held_until(id, user_id, now) is not null`.
  - `app.crypto.keys.get_user_key(conn, settings, user_id) -> UserKey | None`. `get_or_create_user_key` now calls it, with no second select.
  - `BUCKETS["pdf"] = RateLimit(60, timedelta(hours=1))`.
  - `PDF_VIEWED_EVENT = "pdf_viewed"`.
  - `GET /v1/invoices/{invoice_id}/pdf` answers 200 `application/pdf` with the bytes and the headers from Global Constraints. It answers 404 `not_found` for every "no PDF" case, and 500 `internal_error` when `DecryptError` is raised (only the error class is logged).
  - A Storage `NoSuchKey` is a 404, logged with operation and status only.

- [ ] **Step 1: Write the failing tests** (`db`).
  - `test_owner_gets_the_original_pdf`:
    ```python
    assert r.content == PARSED_PDF
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["content-disposition"] == 'attachment; filename="invoice.pdf"'
    ```
    One `pdf_viewed` event exists with a non-null subject hash.
  - `test_no_pdf_is_404`, parametrized over failed, expired (clock + 31 days), `pdf_deleted_at` set, and another user's invoice. Each answers 404 `not_found`, and the bodies are identical apart from `request_id`.
  - `test_pinned_pdf_is_served_after_expiry`: pin, then clock + 31 days → 200.
  - `test_held_pdf_with_missing_blob_is_404`: delete the blob with the store → 404 `not_found`.
  - `test_blob_that_fails_to_open_is_500`: overwrite the object with other sealed bytes (delete, then put a blob sealed with a random key) → 500 `internal_error`.
  - `test_pdf_requires_consent`.
  - `test_pdf_rate_limited_after_60`.
  - `test_keys.py`: `test_get_user_key_never_creates_one` (`db`): returns None, and `user_keys` stays empty.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_pdf_view.py tests/crypto/test_keys.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** it. The route is `def` (threadpool). It reads with `held_pdf_path`, then the key, then the blob, then opens it. It returns a `Response` and never puts the bytes in a model. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): serve the owner's original PDF while it is held`.

### Task 4: Corrections: `orders.corrected_at`, `PATCH /v1/orders/{id}`, and ingest keeps corrections

**Files:**
- Create: `supabase/migrations/<ts>_order_corrected_at.sql` (`alter table public.orders add column corrected_at timestamptz`, plus a column comment), `supabase/tests/008_order_corrected_at_test.sql`
- Create: `api/src/app/db/order_children.py` (this task moves only `recompute_order_totals` and its SQL out of `ingest.py`), `api/src/app/db/orders.py`, `api/src/app/db/corrections.py`, `api/src/app/api/routers/orders.py`
- Modify: `api/src/app/db/ingest.py`, `api/src/app/db/rate_limit.py`, `api/src/app/api/routers/__init__.py`, `api/openapi.json`
- Test: `api/tests/db/test_corrections.py` (`db`), `api/tests/api/test_orders_patch.py` (`db`), `api/tests/db/test_ingest.py`

**Interfaces:**
- Consumes: `lock_live_profile`, `as_user`, `NotFound`, `PlainText`.
- Produces:
  - `app.db.order_children.recompute_order_totals(conn, order_id: UUID, user_id: UUID) -> None`. This is the existing aggregate, unchanged; ingest calls it.
  - `app.db.corrections`:
    - `ORDER_FIELDS = ("ordered_at", "merchant_name_raw")`;
    - `ITEM_FIELDS = ("raw_name", "variant_raw", "quantity", "unit_price", "line_total", "is_veg")`;
    - `CHARGE_FIELDS = ("kind", "amount")`;
    - `@dataclass(frozen=True) class LineChange: line_id: UUID; fields: Mapping[str, object]`;
    - `@dataclass(frozen=True) class OrderChanges: order: Mapping[str, object]; items: Sequence[LineChange]; charges: Sequence[LineChange]`;
    - `class InvalidCorrection(Exception)`;
    - `correct_order(conn, *, user_id: UUID, order_id: UUID, changes: OrderChanges, now: datetime) -> int`. It returns the number of fields changed, and runs in its own RC transaction:
      1. `lock_live_profile`;
      2. `select ... from orders where id and user_id for no key update` (none raises `NotFound`);
      3. read the order's items and charges; an ID not among them raises `NotFound`;
      4. per field with a new value that differs: `update ... set <col>` (the column comes from the whitelist through `psycopg.sql.Identifier`), and insert `order_corrections(field_path, old_value, new_value, at = now)`;
      5. if anything changed: set `corrected_at = now` and call `recompute_order_totals`.
    - `field_path` is `ordered_at`, `merchant_name_raw`, `items.<id>.<field>` or `charges.<id>.<field>`.
    - Values are stored as JSON: integers stay integers, `quantity` becomes a decimal string, and `ordered_at` an ISO 8601 string.
    - A `CheckViolation` (`23514`) or `NumericValueOutOfRange` (`22003`) rolls back and raises `InvalidCorrection`.
    - It never touches `merchant_name_reports` or `merchants`.
  - `app.db.orders`:
    - `OrderView`, `ItemView` and `ChargeView` (frozen dataclasses with the columns `OrderOut` lists);
    - `read_order(conn, caller: Caller, order_id: UUID) -> OrderView | None`, read under `as_user`.
  - `BUCKETS["correction"] = RateLimit(60, timedelta(hours=1))`.
  - `PATCH /v1/orders/{order_id}`:
    - body `OrderPatch{ordered_at: AwareDatetime | None, merchant_name_raw: PlainText | None (1..200), items: list[ItemPatch] = [], charges: list[ChargePatch] = []}`;
    - `ItemPatch{id: UUID, raw_name: PlainText (1..500), variant_raw: PlainText | None (≤200), quantity: Decimal (gt=0, max_digits=12, decimal_places=3, allow_inf_nan=False), unit_price: StrictInt (0..MAX_AMOUNT_PAISE), line_total: StrictInt (0..MAX_AMOUNT_PAISE), is_veg: StrictBool | None}`;
    - `ChargePatch{id: UUID, kind: ChargeKind, amount: StrictInt (-MAX_AMOUNT_PAISE..MAX_AMOUNT_PAISE)}`;
    - `MAX_AMOUNT_PAISE = 1_000_000_000` (₹1 crore; builder call, a bound for bigint sums);
    - every field except `id` is optional, and only the fields present in the JSON change (`model_fields_set`). An explicit null is accepted only for `variant_raw`, `is_veg` and `merchant_name_raw`;
    - a corrected `ordered_at` leaves `ordered_at_precision` as it is (builder call: the field list in M2 design 7.9 is closed);
    - a duplicate line ID in one list is a 422;
    - answers 200 `OrderOut` (the order, its `items` and `charges`, and `corrected_at`), read after commit with `read_order`.
  - **Ingest:**
    - `_find_or_create_order` also reads `corrected_at`;
    - for a corrected order, `_place` returns `_Placement(order_id, reasons)`: no adopt, and no conflict check (spec 7.11).

- [ ] **Step 1: Write the failing tests.**
  - pgTAP `008`: `has_column`, `col_type_is(... 'timestamp with time zone')`, `col_is_null` and `col_hasnt_default` for `orders.corrected_at`.
  - `test_corrections.py`:
    - `test_each_changed_field_writes_one_audit_row`: change `items.<id>.quantity` from 1 to 2 and `charges.<id>.amount`:
      ```python
      assert [(r.field_path, r.old_value, r.new_value) for r in rows] == [
          (f"charges.{cid}.amount", old_amount, new_amount),
          (f"items.{iid}.quantity", "1", "2"),
      ]
      ```
      (sorted by `field_path`).
    - `test_totals_are_recomputed_from_the_children`: `grand_total == sum(line_totals of counted kinds) + sum(charges)`.
    - `test_no_op_patch_writes_nothing`: returns 0; no row; `corrected_at` stays null.
    - `test_correction_never_writes_merchant_name_reports`: the reports and `merchants.name_raw` are equal before and after a `merchant_name_raw` change.
    - `test_line_of_another_order_is_not_found` (`NotFound`, and nothing changed).
    - `test_correction_refused_by_a_table_check_is_422_and_writes_nothing`, parametrized over:
      - a discount amount `+100`;
      - a tax charge re-kinded to `delivery`;
      - a discount of `-MAX_AMOUNT_PAISE` that pushes `grand_total` below 0;
      - `line_total = MAX_AMOUNT_PAISE` on 10 items, so the sum stays inside bigint and the order checks decide.

      Each raises `InvalidCorrection`, leaves no `order_corrections` row, and leaves the order row unchanged.
  - `test_ingest.py`: `test_a_corrected_order_keeps_its_children_and_status`. Correct an order whose source is merchant-only, then ingest a combined invoice of the same order:
    ```python
    assert children_sources(stack, order_id) == {str(first_id)}
    assert second.status == "parsed"
    assert invoice_state(stack, second_id)["order_id"] == str(order_id)
    ```
  - `test_orders_patch.py` (`db`):
    - `test_patch_answers_the_corrected_order` (200, the new values, `corrected_at` set);
    - `test_patch_another_users_order_is_404`;
    - `test_unknown_key_is_422`;
    - `test_correction_text_with_nul_or_surrogate_is_422`;
    - `test_amount_above_max_is_422`;
    - `test_float_amount_is_422` (`unit_price: 10.5`);
    - `test_patch_requires_consent`;
    - `test_correction_waits_for_an_upload_of_the_same_order`: an upload stalls at ingest fault point `order` while holding the profile lock, and the PATCH runs in a thread. `wait_until_blocked_on_a_lock`, then release the upload. The PATCH then answers 200 if its line IDs still exist, or 404 if the upload replaced the children. Either way the order's totals equal its child sums.
- [ ] **Step 2: Run** `npm run db:reset && npm run db:test` and `uv run pytest tests/db/test_corrections.py tests/db/test_ingest.py tests/api/test_orders_patch.py -q`. Expected: FAIL.
- [ ] **Step 3: Implement** it. The router maps `InvalidCorrection` to 422 `validation_error` and `NotFound` to 404. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** the same commands. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): let users correct their orders, audited per field`.

### Task 5: `DELETE /v1/orders/{id}`

**Files:**
- Create: `api/src/app/db/item_deletion.py`
- Modify: `api/src/app/storage/store.py` (it gains `delete_blobs_best_effort`), `api/src/app/api/upload.py` (it uses that in place of `_delete_blob`), `api/src/app/api/routers/orders.py`, `api/src/app/db/rate_limit.py`, `api/openapi.json`
- Test: `api/tests/api/test_orders_delete.py` (`db`), `api/tests/storage/test_store.py`

**Interfaces:**
- Produces:
  - `app.storage.delete_blobs_best_effort(store: InvoiceStore, paths: Iterable[str]) -> None`. It deletes each path, and a `StorageError` is logged with operation, status and code only. It is exported from `app.storage`.
  - `app.db.item_deletion`:
    - `ORDER_DELETED_EVENT = "order_deleted"`;
    - `delete_order(conn, *, user_id: UUID, order_id: UUID, subject: str, request_id: str) -> list[str]`. It returns the storage paths of the order's invoices (non-null only). It runs in one RC transaction:
      1. `lock_live_profile`;
      2. `select id from orders where id and user_id for no key update` (none raises `NotFound`);
      3. collect `invoices.storage_path` for the order;
      4. `delete from orders` (invoices, snapshots, feedback and children go by cascade);
      5. record the security event on `conn`.
  - `BUCKETS["item_delete"] = RateLimit(60, timedelta(hours=1))`.
  - `DELETE /v1/orders/{order_id}` answers 204, or 404 `not_found`. After commit it calls `delete_blobs_best_effort`.

- [ ] **Step 1: Write the failing tests** (`db`).
  - `test_delete_order_removes_order_invoices_children_snapshots_and_blobs`: after 204, every one of those tables has 0 rows for the order, `stored_blobs(stack, user) == []`, and one `order_deleted` event exists.
  - `test_delete_another_users_order_is_404_and_changes_nothing`.
  - `test_blob_delete_failure_still_answers_204`: a fault hook makes `InvoiceStore.delete` raise `StorageError("delete", 503)`. The answer is 204, and the log holds `invoice blob delete failed` with `"status": 503` and no path.
  - `test_upload_after_delete_creates_a_new_order`: the same bytes uploaded again → 201 with a new `order_id`.
  - `test_delete_order_requires_consent`.
  - `test_store.py`: `test_delete_blobs_best_effort_deletes_each_and_survives_a_failure`.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_orders_delete.py tests/storage -q`. Expected: FAIL.
- [ ] **Step 3: Implement** it. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** `uv run pytest tests/api/test_orders_delete.py tests/storage tests/api/test_upload.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): let users delete one order with its invoices and PDFs`.

### Task 6: The rebuild helper and `DELETE /v1/invoices/{id}`

**Files:**
- Create: `api/src/app/db/rebuild.py`, `api/src/app/api/invoice_deletion.py`, `api/tests/order_support.py` (helpers moved from `tests/db/test_ingest.py`, plus `seed_order`)
- Modify: `api/src/app/db/order_children.py` (move `_rank`, `_order_facts`, `_order_params`, `_replace_children` (split into `delete_children` and `write_children`) and `_TAKE_SOURCE_FIELDS` out of `ingest.py`), `api/src/app/db/ingest.py`, `api/src/app/db/item_deletion.py`, `api/src/app/api/upload.py` (`inject_fault("stored_result")` before `_stored_result`), `api/src/app/api/routers/invoices.py`, `api/openapi.json`
- Test: `api/tests/db/test_rebuild.py` (`db`), `api/tests/api/test_invoice_delete.py` (`db`)

**Interfaces:**
- Consumes: `NotFound`, `InvoiceProcessing`, `get_user_key`, `RequestContext` (its `admission` and `parse_limiter`), `parse_pdf_sandboxed`, `delete_blobs_best_effort`, `public.pdf_held_until` (in `rebuild_candidates`' SQL), `recompute_order_totals`.
- Produces:
  - `app.db.order_children`:
    - `type SourceRank = tuple[bool, bool]`;
    - `source_rank(doc_kind: str, status: str) -> SourceRank`;
    - `adoption_fields(user_id: UUID, invoice: ParsedInvoice, merchant_id: UUID | None) -> dict[str, object] | None` (None when the order ID, date or grand total is missing);
    - `delete_children(conn, order_id: UUID, user_id: UUID) -> None`;
    - `write_children(conn, *, order_id: UUID, user_id: UUID, invoice_id: UUID, invoice: ParsedInvoice) -> None`;
    - `take_source_fields(conn, adopt: Mapping[str, object], *, keep_known_merchant: bool) -> None`. One SQL statement; ingest passes `True`, and a rebuild passes `False`, which also sets `corrected_at = null`;
    - `recompute_order_totals` (Task 4).

    Ingest calls these; its tests stay green unchanged.
  - `app.db.rebuild`:
    - `@dataclass(frozen=True) class OrderState: order_id: UUID; external_order_id: str; invoices: frozenset[tuple[UUID, str, datetime]]` (id, status, `uploaded_at`);
    - `@dataclass(frozen=True) class Candidate: invoice_id: UUID; has_snapshot: bool; pdf_path: str | None` (`pdf_path` only when held);
    - `read_order_state(conn, user_id: UUID, order_id: UUID) -> OrderState | None`;
    - `rebuild_candidates(conn, user_id: UUID, state: OrderState, excluding: UUID, now: datetime) -> list[Candidate]`. These are the order's `parsed` and `needs_review` invoices other than `excluding` that have a snapshot or a held PDF. They are ordered best first by `source_rank`, with ties broken by earliest `created_at`, then `id`;
    - `replay_snapshot(conn, user_id: UUID, invoice_id: UUID, key: UserKey) -> ParsedInvoice | None`. It decrypts with `InvoiceBlob.SNAPSHOT`, runs `ExtractedDocument.from_json` and then `parse_document(doc, default_registry())`. It returns None for a failed outcome;
    - `rebuild_order(conn, *, user_id: UUID, state: OrderState, source_id: UUID, invoice: ParsedInvoice) -> None`. The caller holds the profile and order locks. It deletes the children, upserts the merchant, writes the children, calls `take_source_fields(keep_known_merchant=False)` and recomputes the totals. M2c-2 `reparse` reuses it.
  - `app.db.item_deletion`:
    - `INVOICE_DELETED_EVENT = "invoice_deleted"`;
    - `@dataclass(frozen=True) class InvoiceDeletionPlan: invoice_id: UUID; storage_path: str | None; state: OrderState | None; is_source: bool`;
    - `plan_invoice_deletion(conn, user_id: UUID, invoice_id: UUID) -> InvoiceDeletionPlan`. It reads without locks. No row raises `NotFound`, and `processing` raises `InvoiceProcessing`;
    - `class OrderChanged(Exception)`;
    - `@dataclass(frozen=True) class InvoiceDeletionResult: blob_paths: list[str]; order_deleted: bool`;
    - `delete_invoice(conn, *, plan: InvoiceDeletionPlan, source: tuple[UUID, ParsedInvoice] | None, user_id: UUID, subject: str, request_id: str) -> InvoiceDeletionResult`. It runs in one RC transaction:
      1. `lock_live_profile`, then lock the order;
      2. `read_order_state` must equal `plan.state`, otherwise it raises `OrderChanged`;
      3. if the invoice is the source: `delete_children`, delete the invoice, then either `rebuild_order(source)` or, when `source` is None, delete the order;
      4. if it is not the source: delete the invoice;
      5. record the events (`invoice_deleted`, plus `order_deleted` when the order went).
  - `app.api.invoice_deletion`:
    - `async def delete_invoice_flow(context: RequestContext, caller: Caller, invoice_id: UUID) -> None`. Per attempt (at most 2):
      1. plan;
      2. if it is the source, walk `rebuild_candidates` and use the first that yields an invoice with the order's `external_order_id`. A snapshot is replayed (threadpool). A held PDF is opened, then parsed through `anyio.to_thread.run_sync(parse_pdf_sandboxed, pdf, limiter=context.parse_limiter)` inside `context.admission` (full: 429 `rate_limited`). No connection is held during the parse;
      3. `inject_fault("before_apply")`, then `delete_invoice`;
      4. on `OrderChanged`, retry once, and on the second time answer 409 `invoice_processing`;
      5. after commit, `delete_blobs_best_effort`.
    - `inject_fault(point: str) -> None`: a hook that does nothing.
  - `DELETE /v1/invoices/{invoice_id}` (async route) answers 204, 404 `not_found`, 409 `invoice_processing`, or 429. It uses the bucket `item_delete`.

- [ ] **Step 1: Write the failing tests.** Seed with `seed_order(...)`: it ingests fixture outcomes (`COMBINED`, `MERCHANT_ONLY` from `test_ingest`) for one order ID, and puts each sealed fixture PDF at its path.
  - `test_rebuild.py`:
    - `test_candidates_rank_combined_then_parsed_then_earliest`;
    - `test_candidates_skip_invoices_with_neither_snapshot_nor_held_pdf`;
    - `test_replay_snapshot_gives_the_ingested_invoice` (`== outcome.invoice`, compared without `confidence`);
    - `test_rebuild_order_clears_corrected_at_and_takes_every_field`: a corrected `merchant_name_raw` becomes the source's.
  - `test_invoice_delete.py`:
    - `test_delete_non_source_keeps_order_and_children`.
    - `test_delete_source_rebuilds_from_next_snapshot`: the children's source is the remaining invoice, `completeness == "merchant_only"`, the totals equal the child sums, and one `invoice_deleted` event exists.
    - `test_delete_source_rebuilds_from_held_pdf_without_snapshot`: delete the remaining invoice's snapshot as superuser first; the same assertions hold.
    - `test_delete_source_without_rebuildable_invoice_deletes_order`: no snapshot, and the clock is 31 days ahead. The order is gone, and both `invoice_deleted` and `order_deleted` exist.
    - `test_delete_source_of_corrected_order_rebuilds_and_keeps_audit`: `corrected_at` is null, and the `order_corrections` rows remain.
    - `test_processing_invoice_is_409_invoice_processing`.
    - `test_order_changed_before_apply_retries_once_then_409`, parametrized over 1 and 2 changes. A `before_apply` hook ingests one more invoice of the order: with 1 change → 204, with 2 → 409 `invoice_processing`.
    - `test_duplicate_upload_racing_invoice_delete_answers_409`: an upload fault hook at `stored_result` deletes the row as superuser. The duplicate upload answers 409 `upload_in_progress`, never 500.
    - `test_delete_another_users_invoice_is_404`.
    - `test_removed_invoice_blob_is_deleted_after_commit`.
- [ ] **Step 2: Run** `uv run pytest tests/db/test_rebuild.py tests/api/test_invoice_delete.py tests/db/test_ingest.py -q`. Expected: FAIL (the ingest tests still pass).
- [ ] **Step 3: Implement** it. Keep the router thin. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** the same command plus `tests/api/test_upload.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): delete one invoice and rebuild its order from the next source`.

### Task 7: `GET /v1/me/export`

**Files:**
- Create: `api/src/app/db/export.py`, `api/src/app/identity/auth_admin.py`, `api/src/app/api/routers/me.py`
- Modify: `api/src/app/identity/subject.py` (`subject_hashes`; `subject_hash` and `subject_hashes` share one private HMAC helper), `api/src/app/storage/store.py` (it uses `SERVICE_HTTP_TIMEOUT`), `api/src/app/api/state.py` (`auth_admin_of`, and `RequestContext.auth_admin`), `api/src/app/api/app.py` (the lifespan opens the Auth admin client), `api/src/app/db/rate_limit.py`, `api/openapi.json`
- Test: `api/tests/db/test_export.py` (`db`), `api/tests/api/test_export.py` (`db`), `api/tests/identity/test_auth_admin.py` (`db`), `api/tests/identity/test_subject.py`

**Interfaces:**
- Produces:
  - `app.identity`:
    - `subject_hashes(settings: Settings, email: str) -> frozenset[str]`, one hash per key in `consent_hmac_keys`;
    - `AuthAdminClient(base_url: str, service_role_key: SecretStr, http: httpx.Client)` with `.user_email(user_id: UUID) -> str | None` (None on 404);
    - `AuthAdminError(operation: str, status_code: int | None)`, whose message never carries the URL, key or body;
    - `open_auth_admin(settings: Settings) -> ContextManager[AuthAdminClient]`.
  - `app.db.export`:
    - `@dataclass(frozen=True) class Rows: omit: frozenset[str] = frozenset()`;
    - `@dataclass(frozen=True) class Excluded: reason: str`;
    - `EXPORT_REGISTRY: Mapping[str, Rows | Excluded]`:

      | Table | Rule |
      |---|---|
      | `profiles` | `Rows()` (keyed by `id`) |
      | `consent_events`, `orders`, `order_items`, `order_charges`, `invoices`, `parse_feedback`, `order_corrections`, `events`, `merchant_name_reports` | `Rows()` |
      | `user_keys` | `Excluded("wrapped key material")` |
      | `rate_limits` | `Excluded("operational counters, no personal data")` |
      | `invoice_snapshots` | `Excluded("sealed ciphertext; each snapshot is exported decrypted as its invoice's snapshot")` |

    - `user_tables(conn) -> frozenset[str]`: from `pg_catalog`, every ordinary table in `public` with a `user_id` column, plus `profiles`;
    - `build_export(conn, caller: Caller, settings: Settings, *, email: str, now: datetime) -> dict[str, object]`, which returns:
      ```
      {"schema_version": 1, "exported_at", "account": {"email"},
       "tables": {name: [row, ...]},  # each Rows table
       "merchants": [...], "consent_audit": [...], "pdfs": [...]}
      ```
      - Each `Rows` table is read in one `as_user` transaction as `to_jsonb(t) - omit`, ordered by `created_at, id`. Every row of `invoices` gains `"snapshot": <document JSON> | null`.
      - `merchants` holds the rows the user's orders reference.
      - `consent_audit` holds the rows matching `subject_hashes`, read as `fsa_api`, minus `subject_hash` and `hmac_key_id`.
      - `pdfs` holds `[{"invoice_id", "pdf_expires_at", "pdf_deleted_at", "held_until"}]` for every invoice with a `storage_path`, with `held_until` from `public.pdf_held_until`.
      - Snapshots are read as `fsa_api` with `user_id`, and opened with the user's key and `InvoiceBlob.SNAPSHOT`.
  - `BUCKETS["export"] = RateLimit(5, timedelta(days=1))`.
  - `EXPORT_REQUESTED_EVENT = "export_requested"`.
  - `GET /v1/me/export` answers 200 `ExportOut` (pydantic, `extra="forbid"`; `tables: dict[str, list[dict[str, Any]]]`, with a comment explaining the `Any`: rows are JSON objects whose columns the catalog decides), with the two headers from Global Constraints. When `user_email` returns None it answers 401 `unauthorized`.

- [ ] **Step 1: Write the failing tests.**
  - `test_export.py` (db layer):
    - `test_registry_covers_every_user_table`:
      ```python
      assert set(EXPORT_REGISTRY) == user_tables(api_conn)
      ```
      The failure message names the missing table.
    - `test_registry_reasons_are_written`: every `Excluded.reason` is non-empty.
    - `test_snapshot_is_decrypted_under_its_invoice`: it equals `outcome.snapshot.to_json()` parsed.
    - `test_consent_audit_found_under_an_old_hmac_key`: consent under kid `old`, then the active kid becomes `new` with `old` kept; the row is exported, without `subject_hash` and `hmac_key_id`.
    - `test_other_users_rows_never_appear`: B's order ID, invoice ID and merchant name are absent from `json.dumps(export)`.
  - `test_export.py` (API layer):
    - `test_export_answers_with_headers_and_event`:
      ```python
      assert r.headers["content-disposition"] == 'attachment; filename="food-spend-export.json"'
      assert r.headers["cache-control"] == "no-store"
      ```
      Also `body["schema_version"] == 1` and `body["account"]["email"] == user.email`, and one `export_requested` event exists.
    - `test_money_is_integer_paise`: every total in `tables["orders"]` is an `int`.
    - `test_pdfs_listed_with_held_until`: `held_until == pdf_expires_at` for an unpinned PDF.
    - `test_export_requires_consent`.
    - `test_export_rate_limited_after_5_per_day`.
  - `test_auth_admin.py`:
    - `test_user_email_of_existing_and_missing_user`;
    - `test_auth_admin_error_hides_key_and_url`.
  - `test_subject.py`: `test_subject_hashes_cover_every_key`, whose result contains `subject_hash(settings, email)[1]`.
- [ ] **Step 2: Run** `uv run pytest tests/db/test_export.py tests/api/test_export.py tests/identity -q`. Expected: FAIL.
- [ ] **Step 3: Implement** it. Table names in SQL come only from `EXPORT_REGISTRY`, through `sql.Identifier`. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): export everything the account holds, driven by the catalog`.

### Task 8: `DELETE /v1/me`

**Files:**
- Create: `api/src/app/db/deletion.py`
- Modify: `api/src/app/db/profiles.py` (`lock_profile`), `api/src/app/identity/auth_admin.py` (`delete_user`), `api/src/app/storage/store.py` (`delete_user_prefix`), `api/src/app/api/auth.py`, `api/src/app/api/dependencies.py` (`charge_rate_limit`), `api/src/app/api/routers/me.py`, `api/src/app/db/rate_limit.py`, `api/tests/db_harness.py` (`AuthAdmin.delete_user` calls `AuthAdminClient.delete_user`), `api/openapi.json`
- Test: `api/tests/api/test_me_delete.py` (`db`), `api/tests/api/test_auth_claims.py`, `api/tests/db/test_profiles.py`, `api/tests/storage/test_store.py`, `api/tests/identity/test_auth_admin.py`

**Interfaces:**
- Produces:
  - `app.db.profiles`: `type ProfileState = Literal["live", "tombstoned", "missing"]` and `lock_profile(conn, user_id) -> ProfileState`. `lock_live_profile` raises `Tombstoned` unless the state is `"live"`.
  - `AuthAdminClient.delete_user(user_id: UUID) -> None`, where 404 counts as done.
  - `InvoiceStore.delete_user_prefix(user_id: UUID) -> int`. It lists every object under `{user_id}/` at every level, in pages of 1000, through the Storage list endpoint (check its shape on the local stack). It deletes the objects in batches through the bulk-delete endpoint, and refuses any name that does not start with `f"{user_id}/"`. It returns the count deleted, and is idempotent.
  - `app.api.auth`:
    - `RECENT_SIGN_IN = timedelta(minutes=5)`;
    - `check_recent_sign_in(claims: Mapping[str, object], now: datetime) -> None`. It raises `ApiError(REAUTH_REQUIRED, 403)` when:
      - `amr` is not a non-empty list of objects carrying a numeric (non-bool) `timestamp`;
      - the newest timestamp is older than `now - RECENT_SIGN_IN`;
      - or it is more than `IAT_FUTURE_SKEW` ahead.
    - `deletion_caller` (dependency) → `Caller`. It verifies the token through the same private function `current_caller` now calls, without the tombstone check, then runs `check_recent_sign_in`.
  - `app.api.dependencies.charge_rate_limit(conn, user_id: UUID, bucket: str) -> None`, which raises 429 with `Retry-After`. `enforce_rate_limit` calls it.
  - `BUCKETS["delete"] = RateLimit(3, timedelta(hours=1))`.
  - `app.db.deletion`:
    - `ACCOUNT_DELETED_EVENT = "account_deleted"`;
    - `DELETION_STEPS: Final = ("tombstone", "audit", "shred", "storage", "auth_user")`;
    - `@dataclass(frozen=True) class DeletionServices: pool: Pool; store: InvoiceStore; auth_admin: AuthAdminClient; settings: Settings`;
    - `delete_account(services, *, user_id: UUID, email: str, now: datetime, request_id: str, fault: Callable[[str], None] = lambda _: None) -> None`. Each step takes a short connection of its own, and `fault(step)` is called after each step:
      1. **tombstone:** one RC transaction runs `lock_profile`. A live profile is updated with `tombstoned_at = now`. A missing one gets an inserted profile (`id`, `tombstoned_at = now`, `on conflict (id) do update set tombstoned_at = coalesce(...)`). When this transaction set the tombstone, it also writes the `account_deleted` event with the active subject hash. That is the "once" rule: the event is tied to the tombstone that starts the deletion, so a retry never writes a second one.
      2. **audit:** `update consent_audit set account_deleted_at = %(now)s where subject_hash = any(%(hashes)s) and account_deleted_at is null`, where `hashes = subject_hashes(settings, email)`.
      3. **shred:** `delete from user_keys where user_id = %s`.
      4. **storage:** `store.delete_user_prefix(user_id)`.
      5. **auth_user:** `auth_admin.delete_user(user_id)`.
  - `DELETE /v1/me` (a sync route) answers 204, 403 `reauth_required` or 429. Its dependencies are `deletion_caller` and the app version only. On its own pooled connection it runs `charge_rate_limit(conn, user_id, "delete")`. A `ForeignKeyViolation` (`23503`) there means the auth user is already gone, so it answers 204 with nothing else done. Otherwise it calls `delete_account(..., fault=inject_fault)`, where `app.api.routers.me.inject_fault` is a hook that does nothing.

- [ ] **Step 1: Write the failing tests.**
  - `test_auth_claims.py` (pure; built claim dicts):
    - `test_recent_sign_in_accepts_amr_within_5_minutes` (the newest of two entries decides);
    - `test_recent_sign_in_refusals`, parametrized over:
      - `amr` 301 s old;
      - a fresh `iat` with `amr` 301 s old (the refresh case);
      - no `amr`;
      - `amr: []`;
      - `amr: "x"`;
      - a `timestamp` of `true`;
      - a `timestamp` 61 s in the future.

      Each case raises `ApiError` with `.code is ApiErrorCode.REAUTH_REQUIRED and .status == 403`.
  - `test_profiles.py`: `test_lock_profile_states` (live, tombstoned, missing).
  - `test_store.py`: `test_delete_user_prefix_removes_every_attempt`. Two invoices × two attempts return 4 and the prefix is empty; another user's object survives; a second call returns 0.
  - `test_auth_admin.py`: `test_delete_user_twice_is_ok`.
  - `test_me_delete.py`:
    - `test_delete_me_removes_everything`: after an upload, feedback and a correction, the answer is 204, and:
      - the auth user is gone (`user_email` is None);
      - the prefix is empty;
      - `user_keys` has 0 rows;
      - the `consent_audit` rows have `account_deleted_at` set;
      - exactly one `account_deleted` event exists.
    - `test_stale_sign_in_is_403_reauth_required`: the clock is 6 minutes ahead; nothing changes.
    - `test_tombstoned_profile_can_resume_deletion`: set `tombstoned_at` as superuser → 204.
    - `test_repeat_after_completion_answers_204_without_writes`: the second call writes no `rate_limits` row and no event.
    - `test_user_who_never_consented_can_delete` (Review Focus 2).
    - `test_delete_without_current_consent_is_allowed`: bump the notice version → 204.
    - `test_two_deletes_at_once_both_answer_204_with_one_event`: 2 threads (Review Focus 1).
    - `test_delete_me_rate_limited_after_3`.
    - `test_deletion_against_an_in_flight_upload`, parametrized over `UPLOAD_FAULT_POINTS`. The upload stalls at the point on a `threading.Event` (in a thread), and `DELETE /v1/me` runs. For the ingest points, `wait_until_blocked_on_a_lock` comes first, then the upload is released. After both finish:
      - the delete answers 204;
      - the upload answers 201 (its ingest committed before the tombstone) or 401 `unauthorized` (it found the tombstone or the missing profile), never 500;
      - the auth user is gone, the prefix is empty, and `user_keys` has 0 rows (spec 7.11: "no DEK" is guaranteed after step 5).
- [ ] **Step 2: Run** `uv run pytest tests/api/test_me_delete.py tests/api/test_auth_claims.py tests/db/test_profiles.py tests/storage tests/identity -q`. Expected: FAIL.
- [ ] **Step 3: Implement** it. Regenerate `api/openapi.json`.
- [ ] **Step 4: Run** the tests plus `tests/api/test_auth.py tests/api/test_upload.py`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(api): delete the account in retry-safe steps after a recent sign-in`.

### Task 9: Catalog-driven data-rights tests, IDOR sweep and log privacy

**Files:**
- Create: `api/tests/api/test_data_rights.py` (`db`)
- Modify: `api/tests/api/test_log_privacy.py`
- Test: those two files (product code changes only if a test finds a bug, each fix in its own commit)

**Interfaces:**
- Consumes: `EXPORT_REGISTRY`, `user_tables`, `DELETION_STEPS`, `app.api.routers.me.inject_fault`, and `seed_order` plus the upload helpers.
- Produces: `populate_every_table(client, stack, user) -> None` (test helper). It writes one or more rows to every registry table through the API, plus `events` inserted as superuser (no endpoint writes them yet), so the catalog tests mean something.

- [ ] **Step 1: Write the tests.**
  - `test_export_holds_every_rows_table`. After `populate_every_table`:
    - every `Rows` table has ≥ 1 row in `tables`;
    - no `Excluded` table name is a key;
    - no row has a `ciphertext`, `wrapped_dek` or `dek_id` key;
    - every `invoices` row whose `snapshot_status == "stored"` has a non-null `snapshot`;
    - none of B's IDs appear.
  - `test_delete_me_leaves_nothing_for_any_registry_table`, parametrized over `runs` = 1 and 2 (the second answers 204 too). Afterwards:
    - `select count(*) from public.<t> where <user_id or id> = %s` is 0 for every table in `EXPORT_REGISTRY` (as superuser);
    - the prefix is empty;
    - the auth user is gone;
    - every `consent_audit` row of the user has `account_deleted_at`;
    - one `account_deleted` event exists.
  - `test_delete_me_fault_after_each_step_then_retry_finishes`, parametrized over `DELETION_STEPS`. The first call (hook raises `InjectedFault` at the step) answers 500; the retry answers 204; the same assertions as above then hold.
  - `test_user_a_cannot_touch_user_bs_data`. A's token is used on B's IDs:
    - `GET /v1/invoices/{b}/pdf`;
    - `DELETE /v1/invoices/{b}`;
    - `DELETE /v1/orders/{b}`;
    - `PATCH /v1/orders/{b}`;
    - `POST /v1/feedback` naming B's invoice;
    - A's `PATCH` naming B's item ID on A's own order.

    Every answer is 404 `not_found`, and a superuser snapshot of B's rows and blobs is equal before and after.
  - `test_log_privacy.py`: extend the capture with:
    - an export;
    - a PDF view;
    - a feedback with the note `"Ravi Kumar ring the bell"`;
    - a PATCH setting `raw_name` to `"Secret Corrected Dish"`;
    - deleting an invoice, deleting an order, and `DELETE /v1/me`.

    Add these to `forbidden_texts`: both new strings, the first 32 bytes of the PDF after its header (as latin-1 text), and the export's `account.email`. Assert the statuses, then `not leaks`.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_data_rights.py tests/api/test_log_privacy.py -q`. Expected: PASS. Fix any failure in product code in its own `fix(...)` commit, with the test that found it.
- [ ] **Step 3: Commit** `test(api): pin data rights over the whole catalog, IDOR and log privacy`.

### Task 10: M2b re-review Minors m1 and m2

**Files:**
- Modify: `api/src/app/api/upload.py`
- Test: `api/tests/api/test_upload.py` (`db`)

**Interfaces:**
- Produces:
  - **m1:** `_CLAIM_AGAIN`'s failed branch becomes `(status = 'failed' and error_code = %(retryable)s and uploaded_at < %(now)s)`.
  - **m2:** in the failed-outcome branch of `_record_outcome`, `mark_failed` runs inside `read_committed_transaction` after `lock_live_profile`. `Tombstoned` then follows the existing path (recovery, then 401).

- [ ] **Step 1: Write the failing tests.**
  - `test_a_retry_at_the_same_instant_never_shares_a_claim`. Freeze the clock. Upload with fault `after_put`, which gives 500 and a `failed`/`pdf_unprocessable` row. Upload the same bytes again at the same instant:
    ```python
    assert r.status_code == 200 and r.json()["duplicate"] is True
    assert invoice_state(stack, invoice_id)["uploaded_at"] == first_claim
    ```
    Then advance by 1 µs; a retry → 201.
  - `test_tombstone_found_by_a_failed_parse_answers_401`. Wrap `flow.parse_pdf_sandboxed` (fault injection) so that it sets `tombstoned_at` as superuser and returns the real outcome of the `too_many_pages` fixture:
    ```python
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    ```
    The row is `failed` with `pdf_unprocessable`.
- [ ] **Step 2: Run** `uv run pytest tests/api/test_upload.py -q -k "same_instant or failed_parse"`. Expected: FAIL.
- [ ] **Step 3: Implement** both changes.
- [ ] **Step 4: Run** `uv run pytest tests/api/test_upload.py -q`. Expected: PASS.
- [ ] **Step 5: Commit** `fix(api): never share a claim at one instant, and lock the profile on failed parses`.

### Task 11: Docs, backlog, full gate and review

**Files:**
- Modify: `docs/security/threat-model.md`:
  - assets: the export and the decrypted PDF in transit;
  - actors and controls: IDOR on every new route (each pinned by `test_user_a_cannot_touch_user_bs_data`), a stolen token used to delete (`amr` recent sign-in), deletion crash safety, `pdf_viewed` auditing;
  - residual risks:
    - a changed email misses old `consent_audit` rows (spec 7.11);
    - a blob put after the prefix delete waits for `sweep-orphans`;
    - a DEK re-created after step 3 lives until step 5;
    - the clients can call `pdf_held_until` (RLS-bound).
- Modify: `docs/M2-backlog.md` (spec section 8). Close: M6 settings layering, T8R pin time, T9R retry-safe audit, "Invoice delete vs duplicate", "Order corrections", "`DELETE /v1/me` vs in-flight uploads", and the m1 and m2 Minors. Add the M2c-2 rows:
  - `finish-deletions` repeats steps 2-5 for profiles tombstoned more than 1 hour ago;
  - `purge-pdfs` uses `public.pdf_held_until`;
  - `reparse` reuses `app.db.rebuild` and skips orders with `corrected_at`;
  - `sweep-orphans` also covers blobs that `DELETE /v1/orders` and `DELETE /v1/invoices` could not delete.
- Modify: `docs/PROGRESS.md` (an M2c-1 entry with test counts, per-package coverage, and the pgTAP count), and `CLAUDE.md`:
  - status: M2c-1 done, next M2c-2;
  - structure: `app/config`, `app/identity`, the new `app/db` modules, pgTAP `007` and `008`;
  - the coverage floor line now includes `app.config` and `app.identity`.

- [ ] **Step 1:** Write the docs.
- [ ] **Step 2: Run** `bash scripts/check`. Expected: `All checks passed.`
- [ ] **Step 3: Commit** `docs: record M2c-1 data rights and the M2c-2 hand-offs`.
- [ ] **Step 4:** The controller runs `/security-review` on the branch and fixes each finding in its own commit with a test. It then runs the final whole-branch review. Push and open the PR only when the owner asks.
