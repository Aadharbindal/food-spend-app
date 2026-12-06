# M1: Zomato Parser + CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tested, sandboxed, platform-neutral invoice parser with a Zomato implementation and a `fsa-parse` CLI that turns a folder of Zomato invoice PDFs into JSON/CSV for concierge reports, plus the repo, quality gates and CI everything later builds on.

**Architecture:** A pure-Python package `app.parsers` inside `api/` (no web, no DB). PDFs are opened only inside a sandboxed child process that returns JSON. Parsers implement one protocol and are chosen by a registry from detector scores. Validation, fingerprinting and redaction are shared modules, so new platforms add only a parser module. The CLI and accuracy scorecard are thin tools over the same pipeline.

**Tech Stack:** Python 3.13 (uv), pdfplumber, pydantic v2, typer (CLI), reportlab (test fixtures), pytest + pytest-cov, ruff, pyright (strict); lefthook + commitlint (Node) for git hooks; GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md` (sections 7.1, 7.2 M1, 7.3 step 6, 7.5, 7.6 logging, 7.11). Executors read both documents.

## Global Constraints

- Python **3.13** pinned in `api/.python-version`; managed with `uv`. The machine default (3.9) must never be used.
- Money is integer **paise**, parsed via `Decimal` from printed strings, **never float**.
- Times parsed in `Asia/Kolkata`; values are timezone-aware; precision recorded as `date` or `minute`.
- Customer name, address, phone, customer GSTIN and special-instruction lines **never** enter `ParsedInvoice`, snapshots, logs or CLI output.
- Unknown layout, unknown charge label, arithmetic mismatch or missing field → `needs_review` with `review_reasons`. Never silently classify as `other`. Never guess.
- Sandbox limits: input ≤ **5 MB**, ≤ **10 pages**, child memory ≤ **512 MB**, wall time ≤ **15 s**, child env contains **no secrets** and gets no network use.
- Error codes (exact strings): `not_supported_invoice`, `unsupported_invoice_type`, `image_pdf_unsupported`, `pdf_unprocessable`, `password_protected_pdf`, `file_too_large`, `too_many_pages`.
- Accuracy release gate on real samples: order ID and grand total exact on **100%**; item-line fields **≥ 98%** field-level exact.
- Coverage floor: `app.parsers` **≥ 95% branch**.
- Logs: never PDF text, file names of real samples in CI logs, tokens or personal data.
- Code readable by an average developer: clear names, small functions, comments where intent is not obvious, **zero duplication**.
- Commits: Conventional Commits, **signed** (SSH), **no AI attribution lines** (owner's global rule).
- Real invoices live only in `samples/invoices/` (gitignored), never committed, never copied into `api/tests/`.
- **Snapshot = redacted document:** the extracted document with the customer block and instruction lines removed. The business header (order ID, date, merchant) is kept because re-parsing needs it. This narrows the spec's wording "item/charge table region only" (7.4) to what makes re-parsing possible, and still stores no personal data. Flagged to the owner.

## Review Focus

1. **Amounts printed with symbol/format variants** (`₹1,234.50`, `Rs. 12`, `-₹20.00`, `(20.00)`, `₹` rendered as a stray glyph by the PDF font) must parse to the right paise or fail loudly. Test in Task 2.
2. **Item names that wrap onto two lines** in the invoice table must come out as one item with the full name. Test in Task 9.
3. **Non-ASCII item names** (Hindi, accented, emoji) must be preserved byte-exact in `raw_name`. Test in Task 9.
4. **A CLI folder containing non-PDF, corrupt and duplicate files** must report each file's status and keep going. One bad file never aborts the run. Test in Task 12.
5. **The same PDF parsed directly vs. from its redacted snapshot** must give identical results (otherwise re-parsing after 30 days silently changes data). Test in Task 9.

---

## File Structure

```
.gitignore                          ignores samples/, .env*, caches, build output
package.json                        dev tools only: lefthook, @commitlint/cli, config-conventional
commitlint.config.cjs
lefthook.yml                        pre-commit, commit-msg, pre-push
scripts/check                       single check entrypoint (bash), used by CI and pre-push
.github/workflows/ci.yml            api job (M1); app/db jobs added in later milestones
.github/dependabot.yml              npm, uv, github-actions
api/
  .python-version                   3.13
  pyproject.toml                    deps, ruff, pyright, pytest, coverage, `fsa-parse` script
  src/app/__init__.py
  src/app/parsers/
    __init__.py
    money.py                        parse_money
    timeutil.py                     parse_ist_datetime, Precision
    models.py                       enums + pydantic models (ParsedInvoice …)
    document.py                     ExtractedDocument, Word, Line, Page, load_document
    redaction.py                    redact_document (customer block + instructions removed)
    fingerprint.py                  layout_fingerprint
    validation.py                   validate_arithmetic, compute_confidence
    base.py                         Detection, InvoiceParser protocol
    registry.py                     ParserRegistry, default_registry
    pipeline.py                     parse_document → ParseOutcome
    sandbox.py                      parse_pdf_sandboxed, SandboxLimits, SandboxResult
    worker.py                       child-process entry (`python -m app.parsers.worker`)
    zomato/
      __init__.py
      labels.py                     anchor labels + charge-label → ChargeKind map (from layout study)
      merchant_invoice.py           ZomatoMerchantInvoiceParser
      platform_fee_invoice.py       ZomatoPlatformFeeInvoiceParser (only if a real sample exists)
  src/app/tools/
    scorecard.py                    golden-set scoring
    label_helper.py                 pre-fill expected JSON
    cli.py                          `fsa-parse`
  tests/
    parsers/…                       one test module per parser module
    tools/…
    fixtures/synth/generate.py      deterministic reportlab invoice builder
    fixtures/synth/*.pdf, *.expected.json   committed synthetic fixtures + golden
    fixtures/hostile/               generated at test time (bomb, encrypted, image-only, 11 pages)
    real/test_real_samples.py       runs only when samples/invoices has files
docs/parsers/zomato-layout.md       layout study notes (no real personal data)
docs/PROGRESS.md                    progress log
CLAUDE.md                           updated stack + commands
```

---

### Task 0: Owner prerequisites (guided, no code)

The owner does these with step-by-step guidance from the implementer. Tasks 1–6 can start before item 2 is done; Task 7 cannot.

- [ ] **Step 1: Commit signing.** Check for `~/.ssh/id_ed25519.pub`; if absent the owner creates it (`ssh-keygen -t ed25519`). With the owner's go-ahead, set `git config --global gpg.format ssh`, `user.signingkey <path to .pub>`, `commit.gpgsign true`, `tag.gpgsign true`. The owner adds the key on GitHub as a **Signing key**.
  Verify: an empty test commit in a temp repo shows `Good "git" signature` with `git log --show-signature -1`.
- [ ] **Step 2: Samples.** The owner puts 5–10 real Zomato invoice PDFs in `samples/invoices/` and writes down how long downloading them took (recorded in `docs/PROGRESS.md` in Task 13).

---

### Task 1: Repository bootstrap and quality gates

**Files:**
- Create: `.gitignore`, `package.json`, `commitlint.config.cjs`, `lefthook.yml`, `scripts/check`, `.github/workflows/ci.yml`, `.github/dependabot.yml`, `api/.python-version`, `api/pyproject.toml`, `api/src/app/__init__.py`, `api/src/app/parsers/__init__.py`, `docs/PROGRESS.md`
- Modify: `CLAUDE.md` (stack table: Expo app instead of PWA/Next.js; add "Commands" and "Structure" sections; roadmap order from the spec section 1)
- Test: `api/tests/test_smoke.py`

**Interfaces:**
- Produces: `bash scripts/check` exits 0 only if every check passes. Later milestones add app/db sections to this one script. Nothing else may duplicate check logic.

- [ ] **Step 1:** `git init -b main`, then create the feature branch `feat/m1-parser`. `.gitignore` must contain at least `samples/`, `.env`, `.env.*` (but not `.env.example`), `.venv/`, `__pycache__/`, `.pytest_cache/`, `.ruff_cache/`, `.coverage`, `node_modules/`, `htmlcov/`.
- [ ] **Step 2: Write the failing smoke test** `api/tests/test_smoke.py`:

```python
def test_parsers_package_imports():
    import app.parsers  # noqa: F401
```

- [ ] **Step 3:** Run `cd api && uv run pytest -q`. Expected: FAIL (no project yet).
- [ ] **Step 4:** Create the uv project in `api/`:
  - `requires-python = ">=3.13,<3.14"`, src layout, package `app`
  - runtime deps: pdfplumber, pydantic, typer
  - dev deps: pytest, pytest-cov, ruff, pyright, reportlab, pypdf (for building hostile fixtures)
  - `[project.scripts] fsa-parse = "app.tools.cli:main"` (module comes in Task 12)
  - ruff: line length 100, rules `E,F,I,B,UP,SIM,S` (bandit), format enabled
  - pyright: `typeCheckingMode = "strict"` on `src`
  - coverage: `branch = true`, `fail_under` enforced per command in `scripts/check`
  Look up current versions at build time.
- [ ] **Step 5:** Run `cd api && uv sync && uv run pytest -q`. Expected: PASS (1 test).
- [ ] **Step 6:** Write `scripts/check` (bash, `set -euo pipefail`, prints a header per section, stops at first failure):
  1. `uv run ruff format --check .` and `uv run ruff check .`
  2. `uv run pyright`
  3. `uv run pytest --cov=app.parsers --cov-branch --cov-fail-under=95` (the floor activates once Task 2 adds code; before that, run without `--cov-fail-under`)
  4. `uv run python -m app.tools.scorecard --gate` (added in Task 11; skip the section until then)
  5. `gitleaks detect --no-banner` if gitleaks is installed; otherwise print `WARNING: gitleaks not installed` locally. CI always runs it.
- [ ] **Step 7:** Root `package.json` (private, dev deps only: lefthook, @commitlint/cli, @commitlint/config-conventional). `commitlint.config.cjs` extends config-conventional. `lefthook.yml`:
  - `pre-commit`: ruff format + ruff check on staged `api/**/*.py`
  - `commit-msg`: `npx commitlint --edit {1}`
  - `pre-push`: `bash scripts/check`, then verify every commit being pushed is signed (`git verify-commit` over the pushed range; fail with a clear message if not)
  Run `npm install && npx lefthook install`.
- [ ] **Step 8: Verify the hooks.** `git commit --allow-empty -m "bad message"` → rejected by commitlint. `git commit --allow-empty -m "chore: test hook"` → accepted and signed (`git log --show-signature -1`). Then drop that commit (`git reset --hard HEAD~1`).
- [ ] **Step 9:** CI `.github/workflows/ci.yml`: on push + pull_request; `concurrency: { group: ${{ github.ref }}, cancel-in-progress: true }`; job `api`: checkout, setup-uv with cache, `uv sync`, `bash scripts/check`; separate job `secrets`: gitleaks action. Pin every action to a commit SHA. `.github/dependabot.yml`: weekly for `npm` (/), `uv` (/api), `github-actions` (/).
- [ ] **Step 10:** Update `CLAUDE.md` (stack, commands: `cd api && uv sync`, `bash scripts/check`, `uv run fsa-parse <folder>`; structure; roadmap). Create `docs/PROGRESS.md` with a dated entry "M1 started".
- [ ] **Step 11:** Run `bash scripts/check`. Expected: all sections pass. Commit the spec and plan first (`docs: add sub-project 1 design and M1 plan`), then the bootstrap (`chore: bootstrap repo, api package and quality gates`).

---

### Task 2: Money and IST time utilities

**Files:**
- Create: `api/src/app/parsers/money.py`, `api/src/app/parsers/timeutil.py`
- Test: `api/tests/parsers/test_money.py`, `api/tests/parsers/test_timeutil.py`

**Interfaces:**
- Produces:
  - `class MoneyParseError(ValueError)`
  - `parse_money(text: str) -> int` returns paise. Accepts optional sign, `₹`/`Rs`/`Rs.`/`INR`, thousands commas, Indian grouping (`1,23,456.50`), parentheses for negatives, a lone unknown glyph before digits. Raises `MoneyParseError` on anything else.
  - `class Precision(StrEnum): DATE = "date"; MINUTE = "minute"`
  - `IST: ZoneInfo` (`Asia/Kolkata`)
  - `parse_ist_datetime(text: str) -> tuple[datetime, Precision]` handles the date formats found in the layout study; a date-only value becomes midnight IST with `Precision.DATE`. Raises `ValueError` if no format matches.

- [ ] **Step 1: Write failing tests**

```python
@pytest.mark.parametrize("text,paise", [
    ("₹1,234.50", 123450), ("Rs. 12", 1200), ("Rs12.5", 1250), ("INR 0.99", 99),
    ("-₹20.00", -2000), ("(20.00)", -2000), ("₹1,23,456.50", 12345650),
    ("` 45.00", 4500),   # font renders ₹ as a stray glyph
    ("0", 0),
])
def test_parse_money_valid(text, paise):
    assert parse_money(text) == paise

@pytest.mark.parametrize("text", ["", "abc", "12.345", "1.2.3", "₹", "--5"])
def test_parse_money_rejects(text):
    with pytest.raises(MoneyParseError):
        parse_money(text)

def test_parse_money_never_uses_float():
    assert parse_money("0.29") == 29   # float would give 28.999…

def test_parse_ist_datetime_minute():
    dt, p = parse_ist_datetime("05 Dec 2026, 09:41 PM")
    assert (dt.isoformat(), p) == ("2026-12-05T21:41:00+05:30", Precision.MINUTE)

def test_parse_ist_datetime_date_only():
    dt, p = parse_ist_datetime("05/12/2026")
    assert (dt.isoformat(), p) == ("2026-12-05T00:00:00+05:30", Precision.DATE)
```

(The datetime formats are placeholders until the Task 7 layout study. Task 7 replaces them with the exact formats seen on real invoices.)

- [ ] **Step 2:** `uv run pytest tests/parsers/test_money.py tests/parsers/test_timeutil.py -v`. Expected: FAIL (ImportError).
- [ ] **Step 3:** Implement both modules. `parse_money`: normalise with one regex into sign, digits and decimals, reject more than 2 decimals, then `int(Decimal(...) * 100)` with `ROUND_HALF_UP` only after validating ≤ 2 decimals.
- [ ] **Step 4:** Run the same command. Expected: PASS.
- [ ] **Step 5:** Commit `feat(parsers): add paise money and IST datetime parsing`.

---

### Task 3: Models, parser protocol and registry

**Files:**
- Create: `api/src/app/parsers/models.py`, `base.py`, `registry.py`
- Test: `api/tests/parsers/test_models.py`, `api/tests/parsers/test_registry.py`

**Interfaces:**
- Produces (`models.py`, all `StrEnum` values exactly as in spec 7.4):
  - `Platform`: `zomato` (others added later)
  - `DocKind`: `merchant_tax_invoice`, `platform_fee_invoice`, `combined`, `unknown`
  - `LineKind`: `item`, `addon`, `combo_component`
  - `ChargeKind`: `delivery`, `platform`, `packaging`, `small_cart`, `surge`, `tip`, `donation`, `discount`, `tax`, `round_off`, `other`
  - `TaxComponent`: `cgst`, `sgst`, `igst`, `cess`
  - `DiscountFunder`: `merchant`, `platform`, `unknown`
  - `ReviewReason`: `arithmetic_mismatch`, `unknown_charge_label`, `new_fingerprint`, `missing_field`
  - `Merchant(BaseModel)`: `name_raw: str`, `gstin: str | None`, `fssai: str | None`, `city: str | None`, `state: str | None`
  - `ParsedItem`: `line_no: int`, `line_kind: LineKind`, `parent_line_no: int | None`, `raw_name: str`, `variant_raw: str | None`, `is_veg: bool | None`, `quantity: Decimal`, `quantity_unit: str | None`, `unit_price: int`, `line_total: int`
  - `ParsedCharge`: `kind: ChargeKind`, `label_raw: str`, `amount: int`, `tax_component: TaxComponent | None`, `tax_rate_bp: int | None`, `taxed_charge_kind: ChargeKind | None`, `discount_funder: DiscountFunder | None`
  - `ParsedInvoice`: `platform`, `doc_kind`, `external_order_id: str`, `ordered_at: datetime`, `ordered_at_precision: Precision`, `merchant: Merchant | None`, `items: list[ParsedItem]`, `charges: list[ParsedCharge]`, `grand_total: int`, `currency: str = "INR"`, `layout_fingerprint: str`, `confidence: float`, `review_reasons: list[ReviewReason]`, `parser_version: str`. Model config `frozen=True, extra="forbid"`.
- Produces (`base.py`): `class UnsupportedDocKind(Exception)` (raised by `parse` for a recognised but unbuilt doc kind); `Detection(score: float, doc_kind: DocKind)` frozen dataclass; `InvoiceParser` Protocol with `platform: Platform`, `parser_version: str`, `known_fingerprints: frozenset[str]`, `detect(doc: ExtractedDocument) -> Detection`, `parse(doc: ExtractedDocument) -> ParsedInvoice`.
- Produces (`registry.py`): `DETECTION_THRESHOLD = 0.6`; `ParserRegistry.register(parser: InvoiceParser) -> None`; `ParserRegistry.select(doc) -> tuple[InvoiceParser, Detection] | None` (highest score ≥ threshold, ties broken by registration order); `default_registry() -> ParserRegistry`.
- Consumes: `ExtractedDocument` (Task 4). Use a `TYPE_CHECKING` import so Task 3 can land first.

- [ ] **Step 1: Write failing tests**
  - `test_parsed_invoice_rejects_extra_fields`: constructing with `customer_name="x"` raises `ValidationError` (extra=forbid protects the PII rule).
  - `test_parsed_invoice_round_trips_json`: `ParsedInvoice.model_validate_json(inv.model_dump_json()) == inv`.
  - `test_registry_picks_highest_score`: two fake parsers scoring 0.7 and 0.9 → the 0.9 one is selected.
  - `test_registry_returns_none_below_threshold`: scores 0.59 and 0.1 → `None`.
  - `test_registry_tie_uses_registration_order`.
- [ ] **Step 2:** Run `uv run pytest tests/parsers/test_models.py tests/parsers/test_registry.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement the three modules.
- [ ] **Step 4:** Run again. Expected: PASS. `uv run pyright` clean.
- [ ] **Step 5:** Commit `feat(parsers): add platform-neutral models, parser protocol and registry`.

---

### Task 4: Document extraction, redaction and fingerprint

**Files:**
- Create: `api/src/app/parsers/document.py`, `redaction.py`, `fingerprint.py`
- Test: `api/tests/parsers/test_document.py`, `test_redaction.py`, `test_fingerprint.py`
- Create: `api/tests/fixtures/synth/generate.py` (minimal builder `build_simple_pdf(lines: list[str]) -> bytes`, extended in Task 8)

**Interfaces:**
- Produces (`document.py`): frozen dataclasses `Word(text, x0, top, x1, bottom)`, `Line(text, words: tuple[Word, ...], top, bottom)`, `Page(number, width, height, lines: tuple[Line, ...])`, `ExtractedDocument(pages: tuple[Page, ...], producer: str | None)` with `text` property (lines joined by `\n`) and `to_json() / from_json(str)`. `load_document(pdf_bytes: bytes) -> ExtractedDocument` uses pdfplumber words grouped into lines by `top` within a 3 pt tolerance. Called **only** inside the sandbox worker (Task 6).
- Produces (`redaction.py`): frozen dataclass `RedactionLabels(block_start_labels: tuple[str, ...], block_end_labels: tuple[str, ...], line_drop_patterns: tuple[re.Pattern[str], ...])`; `redact_document(doc: ExtractedDocument, labels: RedactionLabels) -> ExtractedDocument` removes every line from a start label up to (not including) the next end label, plus any line matching a drop pattern. Platform parsers supply the labels (Zomato's in Task 7 `labels.py`).
- Produces (`fingerprint.py`): `layout_fingerprint(doc, anchors: Sequence[str]) -> str`: SHA-256 hex of the sorted set of anchors present, plus producer, plus page size rounded to whole points.

- [ ] **Step 1: Write failing tests**
  - `test_load_document_groups_words_into_lines`: build a PDF with lines `["Order ID: 123", "Total ₹ 450.00"]` → `doc.text == "Order ID: 123\nTotal ₹ 450.00"`.
  - `test_document_json_round_trip`.
  - `test_redact_removes_customer_block`: lines `["Order ID: 1", "Customer Details", "Ravi K", "Flat 4, MG Road", "9876543210", "Item Qty Price", "Paneer Tikka 1 250.00"]`, `RedactionLabels(("Customer Details",), ("Item Qty Price",), ())` → the result has no `Ravi`, `MG Road` or `9876543210`, and still has `Order ID: 1` and `Paneer Tikka`.
  - `test_redact_drops_instruction_lines`: pattern `^Special Instructions?:` removes `"Special instructions: call 98xxxxxx"`.
  - `test_fingerprint_stable_and_sensitive`: same doc → same hash; one anchor removed → different hash; reordered lines → same hash.
- [ ] **Step 2:** Run the three test modules. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `feat(parsers): add document extraction, redaction and layout fingerprint`.

---

### Task 5: Arithmetic validation and confidence

**Files:**
- Create: `api/src/app/parsers/validation.py`
- Test: `api/tests/parsers/test_validation.py`

**Interfaces:**
- Produces: `validate_arithmetic(items: Sequence[ParsedItem], charges: Sequence[ParsedCharge], grand_total: int) -> list[ReviewReason]`. Rule from spec 7.5: sum of `line_total` over `line_kind != combo_component` (combo components are informational) plus the sum of all charge amounts (discounts are already negative; taxes and round-off included) must equal `grand_total` **exactly**. Otherwise `[ReviewReason.ARITHMETIC_MISMATCH]`. Each item also checks `unit_price × quantity == line_total` (Decimal, exact) → mismatch reason (deduplicated).
- Produces: `compute_confidence(reasons: Sequence[ReviewReason]) -> float`: `1.0` with no reasons; subtract `0.4` for arithmetic_mismatch, `0.3` for new_fingerprint, `0.2` each for unknown_charge_label and missing_field; floor at `0.0`.

- [ ] **Step 1: Write failing tests**: balanced invoice → `[]`; off by 1 paisa → mismatch; discount negative balances; round-off charge balances; combo components excluded from the sum; `unit_price × qty ≠ line_total` → mismatch; confidence values `[] → 1.0`, `[mismatch] → 0.6`, all four reasons → `0.0` (floored at 0, since the deductions add up to 1.1).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `feat(parsers): add exact arithmetic validation and confidence scoring`.

---

### Task 6: Pipeline, sandbox worker and hostile-PDF limits

**Files:**
- Create: `api/src/app/parsers/pipeline.py`, `sandbox.py`, `worker.py`
- Test: `api/tests/parsers/test_pipeline.py`, `test_sandbox.py`
- Create: `api/tests/fixtures/hostile/build.py`: `flate_bomb() -> bytes`, `encrypted_pdf() -> bytes`, `image_only_pdf() -> bytes`, `pages(n: int) -> bytes`, `not_a_pdf() -> bytes`, `oversized(bytes_: int) -> bytes`

**Interfaces:**
- Produces (`pipeline.py`): `ParseOutcome` = pydantic model with `status: Literal["parsed", "needs_review", "failed"]`, `invoice: ParsedInvoice | None`, `snapshot: ExtractedDocument | None` (redacted document, Task 9 supplies labels), `error_code: str | None`. Function `parse_document(doc: ExtractedDocument, registry: ParserRegistry) -> ParseOutcome`: select a parser (none → `failed`, `not_supported_invoice`); call `parse`; add `new_fingerprint` if `invoice.layout_fingerprint not in parser.known_fingerprints`; status is `needs_review` iff there are reasons. The parser raises `UnsupportedDocKind` → `failed`, `unsupported_invoice_type`.
- Produces (`sandbox.py`): `SandboxLimits(max_bytes=5*1024*1024, max_pages=10, max_memory_mb=512, timeout_s=15)`; `SandboxResult = ParseOutcome`; `parse_pdf_sandboxed(pdf_bytes: bytes, limits: SandboxLimits = SandboxLimits()) -> ParseOutcome`.
  - Before spawning: size check → `file_too_large`; magic bytes `%PDF-` → else `not_supported_invoice`.
  - Spawn `sys.executable -m app.parsers.worker` with a **minimal env** (only `PATH`, `SYSTEMROOT` on Windows, `PYTHONPATH` if needed, never inherited secrets), bytes on stdin, JSON `ParseOutcome` on stdout, `timeout=limits.timeout_s`. Timeout, non-zero exit or bad JSON → `failed`, `pdf_unprocessable`.
  - Memory cap: Linux sets `RLIMIT_AS` inside the worker; Windows uses a job object or a polling watchdog (builder's choice, spec section 10). Either way, a breach → `pdf_unprocessable`.
- Produces (`worker.py`): reads stdin, opens with pdfplumber, page count > `max_pages` → `too_many_pages`; encrypted → `password_protected_pdf`; no extractable text on any page → `image_pdf_unsupported`; otherwise `load_document` → `parse_document(doc, default_registry())` → print JSON. Never prints PDF text on errors.

- [ ] **Step 1: Write failing tests** (`test_sandbox.py`):
  - `test_rejects_oversized_before_spawn`: 5 MB + 1 byte → `file_too_large` (assert the subprocess was not spawned, via monkeypatching `subprocess.run`).
  - `test_rejects_non_pdf` → `not_supported_invoice`.
  - `test_encrypted_pdf` → `password_protected_pdf`.
  - `test_image_only_pdf` → `image_pdf_unsupported`.
  - `test_eleven_pages` → `too_many_pages`.
  - `test_flate_bomb_is_contained` → `pdf_unprocessable` within `timeout_s + 5` seconds, and the parent process is still alive.
  - `test_worker_env_has_no_secrets`: set `INVOICE_MASTER_KEYS=secret` in the parent; a debug hook in the worker reports its env keys; assert the variable is absent.
  - `test_unknown_text_pdf` (plain text PDF, no parser matches) → `failed`, `not_supported_invoice`.
  - (`test_pipeline.py`) with a fake registered parser: reasons → `needs_review`; unknown fingerprint adds `new_fingerprint`; `UnsupportedDocKind` → `unsupported_invoice_type`.
- [ ] **Step 2:** Run `uv run pytest tests/parsers/test_sandbox.py tests/parsers/test_pipeline.py -v`. Expected: FAIL.
- [ ] **Step 3:** Implement the three modules and the hostile builders.
- [ ] **Step 4:** Run. Expected: PASS on Windows locally and on Linux in CI.
- [ ] **Step 5:** Commit `feat(parsers): sandbox PDF parsing in a limited child process`.

---

### Task 7: Zomato layout study, label map and golden set (needs real samples)

**Files:**
- Create: `docs/parsers/zomato-layout.md`, `api/src/app/parsers/zomato/__init__.py`, `api/src/app/parsers/zomato/labels.py`, `api/src/app/tools/label_helper.py`
- Modify: `api/tests/parsers/test_timeutil.py` (replace the placeholder formats with the real ones)
- Test: `api/tests/tools/test_label_helper.py`
- Local only (gitignored): `samples/invoices/<name>.expected.json`

**Interfaces:**
- Produces (`labels.py`): `MERCHANT_INVOICE_ANCHORS: tuple[str, ...]`, `PLATFORM_FEE_ANCHORS: tuple[str, ...]`, `CUSTOMER_BLOCK_START`, `CUSTOMER_BLOCK_END`, `INSTRUCTION_PATTERNS`, `CHARGE_LABELS: Mapping[str, tuple[ChargeKind, DiscountFunder | None]]` (normalised lower-case label → kind), `TAX_LABEL_PATTERN` (captures component and rate), `DATETIME_FORMATS`.
- Produces (`label_helper.py`): `prefill(pdf_path: Path) -> Path` writes `<pdf>.expected.json` (an `ExpectedInvoice` JSON with `schema_version: 1` and the `ParsedInvoice` fields minus `confidence`, `layout_fingerprint`, `parser_version`) from the current parser's output if the file does not exist. It never overwrites. CLI: `uv run python -m app.tools.label_helper samples/invoices`.

- [ ] **Step 1:** Run `load_document` (directly, local only) on every real sample. Record in `docs/parsers/zomato-layout.md`, **with no real names, addresses, phones or order IDs**: which doc kinds exist, anchor labels, table column headers, how item names wrap, how variants/add-ons appear, every charge and tax label seen, date formats, where the customer block starts and ends, instruction lines, page counts, PDF producer strings. Note whether a platform-fee invoice sample exists. This decides Task 10.
- [ ] **Step 2:** Fill `labels.py` from the study, and update the timeutil tests to the real formats. Run `uv run pytest tests/parsers/test_timeutil.py -v`. Expected: FAIL first if the formats changed, then implement so it passes.
- [ ] **Step 3:** Write the failing test `test_prefill_never_overwrites` (an existing expected file stays byte-identical) and `test_prefill_writes_schema_version`. Implement `label_helper`. Run. Expected: PASS.
- [ ] **Step 4:** The owner and implementer hand-check every `*.expected.json` against its PDF (amounts, item names, quantities). This golden set is the release gate.
- [ ] **Step 5:** Commit `docs(parsers): document Zomato invoice layout and charge label map` (do not commit real samples or expected JSON; `git status` must show nothing under `samples/`).

---

### Task 8: Deterministic synthetic Zomato fixtures

**Files:**
- Modify: `api/tests/fixtures/synth/generate.py`
- Create: `api/tests/fixtures/synth/build_all.py` (writes PDFs + golden JSON), committed outputs `api/tests/fixtures/synth/zomato_*.pdf` and `*.expected.json`
- Test: `api/tests/fixtures/test_synth_deterministic.py`

**Interfaces:**
- Produces: `SynthInvoice` dataclass (order id, datetime string, merchant fields, fake customer block, items with variants/add-ons/combos, charges, taxes, round-off, total, `wrap_item_names: bool`, `pages: int`); `build_zomato_merchant_invoice(spec: SynthInvoice) -> bytes` reproducing the layout documented in Task 7, with fixed reportlab metadata (creation date, producer, invariant doc ID) so the bytes are identical on every run.
- Fixture set (one file each): `zomato_basic` (2 items), `zomato_qty_variants` (Half/Full, qty 3), `zomato_addons_combo`, `zomato_coupon_discount`, `zomato_gold_zero_delivery`, `zomato_tip_donation`, `zomato_round_off`, `zomato_multipage` (2 pages), `zomato_wrapped_names`, `zomato_unicode_names` (Hindi + emoji item names), `zomato_missing_order_id`, `zomato_unknown_charge_label`. Every fake customer uses the name `Test Customer`, the phone `9000000000` and the address `1 Test Lane`, so the PII tests can search for them.

- [ ] **Step 1: Write failing test** `test_synth_build_is_deterministic`: building `zomato_basic` twice gives identical bytes, and it equals the committed file.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement the generator, run `uv run python -m tests.fixtures.synth.build_all`, and hand-write each `*.expected.json` from its `SynthInvoice` (the generator writes them from the spec, never from parser output).
- [ ] **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `test(parsers): add deterministic synthetic Zomato invoice fixtures`.

---

### Task 9: Zomato merchant tax-invoice parser

**Files:**
- Create: `api/src/app/parsers/zomato/merchant_invoice.py`
- Modify: `api/src/app/parsers/registry.py` (`default_registry` registers it), `api/src/app/parsers/pipeline.py` (fill `snapshot` with `redact_document` using the parser's labels)
- Test: `api/tests/parsers/zomato/test_merchant_invoice.py`, `api/tests/real/test_real_samples.py`

**Interfaces:**
- Consumes: `labels.py` (Task 7), `parse_money`, `parse_ist_datetime`, `validate_arithmetic`, `compute_confidence`, `layout_fingerprint`, `redact_document`.
- Produces: `ZomatoMerchantInvoiceParser` implementing `InvoiceParser`, with `platform = Platform.ZOMATO`, `parser_version = "zomato-merchant-1.0.0"`, `known_fingerprints` = the fingerprints of the real samples and synthetic fixtures (frozenset constant in the module, updated deliberately when a new layout is accepted). Also exposes `redaction_labels() -> RedactionLabels` (built from `labels.py`) for the pipeline; add `redaction_labels` to the `InvoiceParser` protocol in `base.py`. `detect` returns a score of 0–1 from the fraction of `MERCHANT_INVOICE_ANCHORS` present, with `DocKind.MERCHANT_TAX_INVOICE`. On a platform-fee document it returns `PLATFORM_FEE_INVOICE`, and `parse` raises `UnsupportedDocKind` if Task 10 is not built.

- [ ] **Step 1: Write failing tests**, parametrised over every synthetic fixture: `parse_pdf_sandboxed(pdf).model_dump()` matches `*.expected.json` field by field (status, items, charges, totals, merchant, ordered_at, precision). Plus these specific tests:
  - `test_wrapped_item_name_joined`: `zomato_wrapped_names` → one item with the full name (Review Focus 2).
  - `test_unicode_names_preserved`: `raw_name` is byte-exact for the Hindi/emoji names (Review Focus 3).
  - `test_no_customer_pii_anywhere`: for every fixture, the JSON of the `ParseOutcome` (including the snapshot) contains none of `Test Customer`, `9000000000`, `1 Test Lane`, or the instruction text.
  - `test_snapshot_reparse_identical`: `parse_document(outcome.snapshot)` gives the same `invoice` as the original (Review Focus 5).
  - `test_missing_order_id_needs_review` → `needs_review`, reasons include `missing_field`.
  - `test_unknown_charge_label_needs_review` → reasons include `unknown_charge_label`, and no charge has kind `other`.
  - `test_tax_components`: CGST/SGST lines carry `tax_component`, `tax_rate_bp` (e.g. 250 for 2.5%) and `taxed_charge_kind`.
  - `test_coupon_discount_funder`: the discount row is negative, with the funder taken from the label map.
  - `test_detect_scores`: merchant fixture ≥ 0.9; a plain non-Zomato PDF < 0.6.
  - `api/tests/real/test_real_samples.py`: if `samples/invoices` holds no PDFs, `pytest.skip("SKIPPED: no real samples")` with the reason shown loudly. Otherwise compare each sample with its expected JSON.
- [ ] **Step 2:** Run `uv run pytest tests/parsers/zomato tests/real -v`. Expected: FAIL.
- [ ] **Step 3:** Implement the parser in small functions: `_find_order_id`, `_find_ordered_at`, `_extract_merchant`, `_extract_item_rows` (column x-ranges from the header words; a continuation line with no amount columns is joined to the previous name), `_classify_item_line` (variant/add-on/combo markers from the layout study), `_extract_charges`, `_extract_taxes`, `_find_grand_total`. Map labels only through `CHARGE_LABELS`; an unmapped label gives `kind=other` **and** `unknown_charge_label`. Fill `review_reasons` from `validate_arithmetic` plus missing fields.
- [ ] **Step 4:** Run. Expected: PASS on synthetic fixtures and on every real sample. `uv run pytest --cov=app.parsers --cov-branch` shows ≥ 95%.
- [ ] **Step 5:** Commit `feat(parsers): parse Zomato merchant tax invoices`.

---

### Task 10: Zomato platform-fee invoice parser (only if a real sample exists)

**Decision gate:** if the Task 7 study found no real platform-fee invoice, skip this task, record "moved to SP2" in `docs/PROGRESS.md`, and confirm that `test_platform_fee_unsupported` passes (a synthetic document carrying only the platform anchors → `unsupported_invoice_type`).

**Files:**
- Create: `api/src/app/parsers/zomato/platform_fee_invoice.py`; synthetic `zomato_platform_fee*.pdf` fixtures + golden (extend Task 8's generator)
- Modify: `registry.py` (register), `merchant_invoice.py` (stop claiming platform-fee docs)
- Test: `api/tests/parsers/zomato/test_platform_fee_invoice.py`

**Interfaces:**
- Produces: `ZomatoPlatformFeeInvoiceParser`, `parser_version = "zomato-platform-1.0.0"`, `DocKind.PLATFORM_FEE_INVOICE`, `merchant=None`, with charges for platform/delivery fees and their 18% GST lines (`tax_rate_bp=1800`).

- [ ] **Step 1:** Write failing tests: field-by-field golden match; `merchant is None`; GST at 1800 bp; registry picks this parser (not the merchant one) for platform-fee PDFs.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement, reusing the shared helpers. Any helper used by both Zomato parsers moves to `zomato/common.py` (no duplication).
- [ ] **Step 4:** Run. Expected: PASS, coverage still ≥ 95%.
- [ ] **Step 5:** Commit `feat(parsers): parse Zomato platform-fee invoices`.

---

### Task 11: Accuracy scorecard and pre-push gate

**Files:**
- Create: `api/src/app/tools/scorecard.py`
- Modify: `scripts/check` (enable section 4)
- Test: `api/tests/tools/test_scorecard.py`

**Interfaces:**
- Produces: `FieldScore(total: int, exact: int)`; `FileScore(name, order_id_ok: bool, grand_total_ok: bool, item_fields: FieldScore, charge_precision: dict[ChargeKind, float], charge_recall: dict[ChargeKind, float], diffs: list[str])`; `score_file(expected: dict, actual: ParseOutcome) -> FileScore`; `score_folder(folder: Path) -> list[FileScore]`; `gate(scores) -> bool` true iff order ID and grand total are 100% and item-field exact matches are ≥ 98% overall. CLI `python -m app.tools.scorecard [--gate] [--folder samples/invoices]`: prints a per-file table and diffs. With `--gate` it exits 1 if the gate fails. An empty or missing folder prints `SKIPPED: no real samples in samples/invoices` and exits 0 (never a silent pass). The diffs show field paths and values only; file names are shortened to their stem.

- [ ] **Step 1: Write failing tests**: a perfect match passes the gate; a 1-paisa grand-total miss fails; 97/100 item fields fail and 98/100 pass; precision/recall are computed per kind; an empty folder → output contains `SKIPPED` and exit code 0.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement, then enable the section in `scripts/check`.
- [ ] **Step 4:** Run the tests, then `bash scripts/check`. Expected: PASS, with the gate green on the real samples.
- [ ] **Step 5:** Commit `feat(tools): add parser accuracy scorecard and pre-push gate`.

---

### Task 12: `fsa-parse` CLI for concierge reports

**Files:**
- Create: `api/src/app/tools/cli.py`
- Test: `api/tests/tools/test_cli.py`

**Interfaces:**
- Consumes: `parse_pdf_sandboxed`.
- Produces: `main()` (typer app). Command `fsa-parse FOLDER [--out PATH]`, where `--out` ending `.json` gives a list of `{file, sha256, status, error_code, invoice}` and `.csv` gives one row per item with the columns `file, order_id, ordered_at, merchant, line_no, line_kind, raw_name, variant, quantity, unit_price_rupees, line_total_rupees, status`, plus one row per charge with `charge_kind` and `amount_rupees`. Rupees are formatted from paise with 2 decimals (formatting only; storage stays in paise). Without `--out` it prints a summary table. It processes `*.pdf` files non-recursively and **deduplicates by SHA-256**: a second copy is reported as `duplicate_of=<first file>`. Non-PDF and corrupt files get their error code and the run continues. No network, no database. Exit code is 0 even if some files failed; 2 if the folder does not exist.

- [ ] **Step 1: Write failing tests** (typer `CliRunner`, synthetic fixtures copied into `tmp_path`):
  - `test_mixed_folder_continues` (Review Focus 4): a folder with `zomato_basic.pdf`, `notes.txt` renamed to `fake.pdf`, a corrupt truncated PDF and a duplicate copy of `zomato_basic.pdf` → 4 rows with statuses `parsed`, `failed/not_supported_invoice`, `failed/pdf_unprocessable`, `duplicate`; exit code 0.
  - `test_json_output_schema`: the output validates and the invoice JSON matches the golden file.
  - `test_csv_output_rupees`: an item with `line_total=25050` paise shows `250.50`.
  - `test_missing_folder_exit_2`.
  - `test_output_has_no_customer_pii`: the CSV/JSON text contains none of the fake PII strings.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run the tests, then run it for real: `uv run fsa-parse ../samples/invoices --out ../samples/report.csv` (local; `samples/` is gitignored) and open the CSV to check it.
- [ ] **Step 5:** Commit `feat(tools): add fsa-parse CLI for batch invoice reports`.

---

### Task 13: M1 completion

**Files:**
- Modify: `docs/PROGRESS.md`, `CLAUDE.md` (if commands changed)

- [ ] **Step 1:** Run `bash scripts/check`. Expected: every section passes: format, lint, pyright strict, tests with ≥ 95% branch coverage on `app.parsers`, scorecard gate green on real samples, gitleaks.
- [ ] **Step 2:** Confirm `git status --ignored` lists `samples/` as ignored and that `git log --show-signature` shows every commit on the branch as signed.
- [ ] **Step 3:** Update `docs/PROGRESS.md`: what M1 delivered, the scorecard numbers, the invoice download time from Task 0, whether the platform-fee parser shipped or moved to SP2, and known limitations (image PDFs unsupported).
- [ ] **Step 4:** Commit `docs: record M1 completion`.
- [ ] **Step 5:** Hand off to `superpowers:finishing-a-development-branch`. Pushing to GitHub needs the owner to create the private repo first, and the owner decides how to merge.
