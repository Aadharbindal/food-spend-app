# M2 backlog: items carried over from the M1 final review

The M1 final review (branch `feat/m1-parser`) sorted every open finding into (a) fix now,
(b) carry to M2, (c) drop. This file lists every (b) item: where it lives and what to do.
Line numbers are as of the M1 final fix wave.

**BLOCKING** items must be done before the first snapshot is persisted to the database.

## Blocking for snapshot persistence

| ID | Where | Recommendation |
|---|---|---|
| I2 (persistence) **BLOCKING** | `api/src/app/parsers/pipeline.py:80` (`parse_document`), `api/src/app/parsers/base.py:29` (`ParserResult`) | M1 already stores no snapshot when a table line is unplaced or redaction is unverified. When persisting: write an `invoice_snapshots` row only when `ParseOutcome.snapshot` is set; never derive one elsewhere (e.g. from the PDF in the API). Teach the re-parse job that such an invoice can only be re-parsed while its PDF is retained (30 days), and surface that to the user. Add a DB-level test that a flagged invoice with an unplaced line has no snapshot row. **Multi-page gap (ruling R26):** the M1 check holds within a single table page only. For repeated or concatenated invoices (e.g. two downloads merged into one PDF, or a merchant page repeated as a continuation page) a table on another page is ignored while `all_table_lines_placed` stays True, so the snapshot is kept with an unplaced note line in it. Fix: `redaction_verified` must require that the redacted document has exactly one merchant table header, plus exactly one platform header for COMBINED; otherwise no snapshot. Add the probe cases as tests (probe `p10_i2_pages.py`, kept in the session scratchpad, builds them from synthetic fixtures only: a merchant page repeated with an extra note line in the repeated table, the same note on page 1 as a control, and two synthetic invoices concatenated with a note in the second). Not live in M1 because no snapshot leaves the process. |
| m4 **BLOCKING** | `api/src/app/parsers/document.py:52` (`to_json` / `from_json`) | Freeze the snapshot JSON format before it is stored: write it down (fields, word coordinates, rounding), add a `schema_version` written with every snapshot (spec 7.4, `invoice_snapshots.schema_version`), and a test that loads a committed v1 snapshot fixture, so a later change to `ExtractedDocument` cannot silently break re-parsing of stored snapshots. |

## Repository, CI and security tooling

| ID | Where | Recommendation |
|---|---|---|
| T1 | `CLAUDE.md:7` (owner's name and university) | Owner decides before the repository is ever made public: keep, or move the personal details to an untracked local note. |
| T1 | `scripts/check:33` (`gitleaks detect`) | Move to `gitleaks git` (the current subcommand; `detect` is deprecated) and keep the CI job in step. |
| T1 | `scripts/verify-pushed-signatures` (no test) | Add a test (bats or a small Python harness feeding git ref lines on stdin) for signed, unsigned and new-branch pushes. |
| I4 | `.github/workflows/ci.yml:11` and `:35` | Push the branch to the private GitHub repository and confirm both CI jobs pass on Linux; check whether `gitleaks-action` needs `pull-requests: read` on pull requests and grant only that. |

## Parsing and models

| ID | Where | Recommendation |
|---|---|---|
| T2 | `api/src/app/parsers/money.py:44` (`_RUPEES`) | Digit grouping is loose: `12,34` and `1,234,56` parse. Accept only Indian (`1,23,456`) or Western (`1,234,567`) grouping, each applied consistently, and add rejection tests. |
| T5 | `api/src/app/parsers/validation.py:52`, `api/src/app/parsers/models.py:106` | `unit_price * quantity == line_total` is exact. Quick-commerce prints fractional quantities (0.5 kg) with rounded line totals; before SP5 decide the per-platform rounding rule (and unit handling) instead of loosening the check globally. |
| T6 | `api/src/app/parsers/worker.py:40` (`MAX_EXTRACTED_CHARS`) | Document in the constant's docstring what it bounds (characters of extracted text), why 2,000,000, and that exceeding it gives `pdf_unprocessable`. |
| T6 | `api/src/app/parsers/sandbox.py:110` (worker command) | Harden the child start: run with `-I` (isolated mode) or otherwise make sure neither `PYTHONPATH` nor the current working directory can put a planted module on the worker's import path; set an explicit `cwd`. |
| T6 | `api/tests/parsers/test_sandbox.py:157` | The rogue-grandchild test can pass vacuously if the rogue script fails before spawning; have the script prove the grandchild started (e.g. write its PID to a temp file) and assert it is gone. |
| T7 | `api/src/app/tools/cli.py:78`, `api/src/app/tools/scorecard.py:132`, `api/src/app/tools/label_helper.py:34` | `scorecard.py` and `label_helper.py` read a whole PDF with `read_bytes()` before the sandbox size check (`cli.py` already checks the size first). Add one shared `read_pdf(path)` (next to `find_pdfs` in `app/tools/pdf_files.py`) that checks the size before reading and returns `file_too_large` for oversized files. |
| T9R | `api/src/app/parsers/redaction.py:322` (`_opens_block`) | It prefix-matches, so "Delivery Addressing Pvt" under a restaurant name counts as a block start. Match block starts with `_starts_with_label` semantics (whole label followed by `:` or the line end). |
| T9R | `api/src/app/parsers/words.py:23` (`_WORD_CATEGORIES`) | Treat ZWJ (U+200D) and ZWNJ (U+200C) as word characters, so Devanagari words written with them are not split into shorter tokens. |
| m1 | `api/src/app/parsers/redaction.py:255` and `api/src/app/parsers/zomato/invoice.py:99` / `:399` | "Label: value" parsing is written twice. Move one helper (label, optional `.`, colon, value) into a shared module and use it from both. |

## CLI and scorecard (Tasks 11 and 12)

| ID | Where | Recommendation |
|---|---|---|
| T11/12 M1 | `api/src/app/tools/scorecard.py:107` | A golden with no PDF beside it is never reported, and a folder of only goldens reports SKIPPED. Report orphan goldens as failures. |
| T11/12 M2 | `api/src/app/tools/cli.py:191` (`write_report`) | An unwritable `--out` parent crashes after the whole run. Check the parent folder exists and is writable before parsing. |
| T11/12 M3 | `api/src/app/tools/cli.py:65`-`69`, `api/src/app/tools/scorecard.py:124` | File stems are ambiguous across subfolders; report the path relative to the input folder instead. |
| T11/12 M5 | `api/src/app/tools/cli.py:203` (`_console_name`) vs `api/src/app/tools/scorecard.py` | The scorecard prints raw stems (cp1252 console encode risk on Windows). Reuse the CLI's `_console_name` (move it to a shared tools module). |
| T11/12 M6 | `api/tests/tools/test_cli.py:138`, `:149` and `api/tests/tools/test_scorecard.py` | Strengthen weak tests: assert exact summary lines instead of the substring "1 parsed"; drop the tautological type test and float use; test the rupee display helper with exact values. |
| T11/12 M7 | `api/src/app/tools/cli.py:226` | Replace the `assert` (removed under `python -O`) with an explicit check that raises. |

## Data

| ID | Where | Recommendation |
|---|---|---|
| m9 | `samples/invoices/` (gitignored) | Grow the real sample set beyond 5 invoices from one city and one month: other cities, an unregistered restaurant, discounts, packaging, pay-on-delivery, multi-page tables, and Swiggy for SP2. Every new layout gets a hand-written golden and is added to `KNOWN_FINGERPRINTS` deliberately. |

## Spec leftovers (`docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md`)

| ID | Where | Recommendation |
|---|---|---|
| Spec D2 | section 9, D2 wording | The D2 text still describes the older snapshot scope; add a pointer to A5 (snapshot = redacted document, none when redaction is unverified or a table line is unplaced). |
| Spec 7.4 | `invoices.doc_kind` column | Still lists `platform_fee_invoice`; the platform page is parsed inside `combined` and a standalone platform-only PDF is refused. Remove the value or document it as refused-only. |
| Spec / pipeline | "no snapshot implies needs_review" | State it as a parser obligation (a parser that returns no snapshot must also flag `needs_review`), or enforce it in the pipeline in `parse_document`. |
| T7 wording | T7 entry above | Correct: `cli.py` already checks the size first; only `scorecard.py` and `label_helper.py` read the whole PDF before checking. |
