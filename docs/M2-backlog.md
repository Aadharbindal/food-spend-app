# M2 backlog: items carried over from the M1 final review

The M1 final review (branch `feat/m1-parser`) sorted every open finding into (a) fix now,
(b) carry to M2, (c) drop. This file lists every (b) item: where it lives and what to do.
Line numbers are as of the M1 final fix wave.

**BLOCKING** items must be done before the first snapshot is persisted to the database.

## Blocking for snapshot persistence

| ID | Where | Recommendation |
|---|---|---|
| I2 (persistence) **BLOCKING** | `api/src/app/parsers/pipeline.py:80` (`parse_document`), `api/src/app/parsers/base.py:29` (`ParserResult`) | M1 already stores no snapshot when a table line is unplaced or redaction is unverified. When persisting: write an `invoice_snapshots` row only when `ParseOutcome.snapshot` is set; never derive one elsewhere (e.g. from the PDF in the API). Teach the re-parse job that such an invoice can only be re-parsed while its PDF is retained (30 days), and surface that to the user. Add a DB-level test that a flagged invoice with an unplaced line has no snapshot row. The multi-page gap (ruling R26) is closed: a second merchant or platform table header now flags the invoice and keeps no snapshot (`_Parts.extra_tables`). |
| P1 (privacy, PR #1 review) | `api/src/app/parsers/zomato/tables.py` (wrapped item names), `api/src/app/tools/cli.py` (export) | A customer instruction printed in the table, aligned like a wrapped item-name line and not matched by an instruction pattern, is read as part of the item name: it is placed, so the snapshot is kept, and `fsa-parse` exports it. Decide before persisting item text: e.g. flag wrapped name lines that the menu-normalisation step cannot match, or keep the snapshot only after the item name is confirmed. Related: the parked low-priority notes from the same review (POSIX worker deadline if the caller is killed; label-helper golden written non-atomically). |
| m4 **BLOCKING** | `api/src/app/parsers/document.py:52` (`to_json` / `from_json`) | Freeze the snapshot JSON format before it is stored: write it down (fields, word coordinates, rounding), add a `schema_version` written with every snapshot (spec 7.4, `invoice_snapshots.schema_version`), and a test that loads a committed v1 snapshot fixture, so a later change to `ExtractedDocument` cannot silently break re-parsing of stored snapshots. |

## Repository, CI and security tooling

| ID | Where | Recommendation |
|---|---|---|
| T1 | `CLAUDE.md:7` (owner's name and university) | Owner decides before the repository is ever made public: keep, or move the personal details to an untracked local note. |
| T1 | `scripts/check:33` (`gitleaks detect`) | Move to `gitleaks git` (the current subcommand; `detect` is deprecated) and keep the CI job in step. |
| T1 | `scripts/verify-pushed-signatures` (no test) | Add a test (bats or a small Python harness feeding git ref lines on stdin) for signed, unsigned and new-branch pushes. |

## Parsing and models

| ID | Where | Recommendation |
|---|---|---|
| T5 | `api/src/app/parsers/validation.py:52`, `api/src/app/parsers/models.py:106` | `unit_price * quantity == line_total` is exact. Quick-commerce prints fractional quantities (0.5 kg) with rounded line totals; before SP5 decide the per-platform rounding rule (and unit handling) instead of loosening the check globally. |
| T6 | `api/src/app/parsers/worker.py:40` (`MAX_EXTRACTED_CHARS`) | Document in the constant's docstring what it bounds (characters of extracted text), why 2,000,000, and that exceeding it gives `pdf_unprocessable`. |
| T6 | `api/src/app/parsers/sandbox.py:110` (worker command) | Harden the child start: run with `-I` (isolated mode) or otherwise make sure neither `PYTHONPATH` nor the current working directory can put a planted module on the worker's import path; set an explicit `cwd`. |
| T6 | `api/tests/parsers/test_sandbox.py:157` | The rogue-grandchild test can pass vacuously if the rogue script fails before spawning; have the script prove the grandchild started (e.g. write its PID to a temp file) and assert it is gone. |
| T9R | `api/src/app/parsers/redaction.py:322` (`_opens_block`) | It prefix-matches, so "Delivery Addressing Pvt" under a restaurant name counts as a block start. Match block starts with `_starts_with_label` semantics (whole label followed by `:` or the line end). |
| T9R | `api/src/app/parsers/words.py:23` (`_WORD_CATEGORIES`) | Treat ZWJ (U+200D) and ZWNJ (U+200C) as word characters, so Devanagari words written with them are not split into shorter tokens. |
| T4R | `api/src/app/parsers/labelled.py` (block starts) | Whole-label block starts mean a start label followed by text with no colon ("Delivery Address Flat 4") does not open a block. Header and footer allow-lists still drop such a line, but inside the TABLE region it would be kept. Revisit with SP2/SP5 layouts: if any invoice prints a start label without a colon, add that layout's exact form as a label. |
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
| T8R key id | `user_keys`, `invoice_snapshots`, Storage blobs (M2b) | The AAD `invoice_id\|user_id\|key_id` needs a DEK id: a master kid would break every AAD on rewrap. Decide in M2b with a forward migration (e.g. `user_keys.dek_id` plus a per-blob key id, or a versioned envelope header inside `ciphertext`). |
| T8R pin time | `parse_feedback` (M2c) | The 60-day feedback-pin cap (M2 design 7.9) needs a pin timestamp; add a nullable column in a forward migration with `POST /v1/feedback` pinning. |
| T9R retry-safe audit | `consent_audit` writers (M2c: `DELETE /v1/me`, consent withdrawal) | The append-only trigger refuses any change to a set `account_deleted_at` or `withdrawn_at`, so a retried write raises 23001. Every writer must add `and account_deleted_at is null` (likewise `and withdrawn_at is null`) to its `UPDATE`; a retry then updates 0 rows. Pin this in the M2c integration test (run the delete flow twice). |
| T9R audit purge | `consent_audit` 3-year retention (M2c) | The trigger refuses every DELETE, so the "3 years after the last event" purge (foundation 7.7) is impossible today. In a forward migration, `create or replace` the trigger function to allow DELETE only when `current_user` is the table owner (reached through a SECURITY DEFINER purge function owned by postgres and granted to the jobs role only) and `greatest(granted_at, withdrawn_at, account_deleted_at) < now() - interval '3 years'`. Never gate it on a GUC: fsa_api could set one. |
| m9 | `samples/invoices/` (gitignored) | Grow the real sample set beyond 5 invoices from one city and one month: other cities, an unregistered restaurant, discounts, packaging, pay-on-delivery, multi-page tables, and Swiggy for SP2. Every new layout gets a hand-written golden and is added to `KNOWN_FINGERPRINTS` deliberately. |

## Spec leftovers (`docs/superpowers/specs/2026-12-06-foundation-zomato-parser-design.md`)

| ID | Where | Recommendation |
|---|---|---|
| Spec D2 | section 9, D2 wording | The D2 text still describes the older snapshot scope; add a pointer to A5 (snapshot = redacted document, none when redaction is unverified or a table line is unplaced). |
| Spec 7.4 | `invoices.doc_kind` column | Still lists `platform_fee_invoice`; the platform page is parsed inside `combined` and a standalone platform-only PDF is refused. Remove the value or document it as refused-only. |
| Spec / pipeline | "no snapshot implies needs_review" | State it as a parser obligation (a parser that returns no snapshot must also flag `needs_review`), or enforce it in the pipeline in `parse_document`. |
