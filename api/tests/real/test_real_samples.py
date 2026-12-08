"""Accuracy against real invoices in ``samples/invoices`` (gitignored, real user data).

Each PDF (searched recursively, e.g. ``samples/invoices/zomato/``) needs a hand-checked golden
``<name>.expected.json`` next to it, written from the printed numbers and never from parser
output. Every sample must parse with status ``parsed`` (its layout fingerprint is known, so no
review reason at all), match its golden field by field, and keep a snapshot that re-parses to the
identical invoice. A snapshot skipped only for a wrapped item name is accepted (design 7.5).

The PDFs are never copied into ``tests/``, and neither their content nor their file names are
printed: test ids are sample numbers, and a mismatch names only the differing fields. With no
PDFs present (as on CI) the test skips loudly (``-rs`` in pyproject shows the reason every run).
"""

from pathlib import Path

import pytest
from tests.golden import load_expected
from tests.zomato_regions import Region, allow_listed, regions

from app.parsers.document import ExtractedDocument, Line, load_document
from app.parsers.pipeline import ParseOutcome, SnapshotStatus, parse_document
from app.parsers.redaction import redact_document
from app.parsers.registry import default_registry
from app.parsers.sandbox import parse_pdf_sandboxed
from app.parsers.words import significant_words
from app.parsers.zomato import labels
from app.tools.expected import ExpectedInvoice, expected_path
from app.tools.pdf_files import find_pdfs
from app.tools.scorecard import DEFAULT_FOLDER

# The same folder and discovery rule as the scorecard and the CLI.
SAMPLES = find_pdfs(DEFAULT_FOLDER) if DEFAULT_FOLDER.is_dir() else []


def differing_fields(actual: dict[str, object], expected: dict[str, object]) -> list[str]:
    return sorted(key for key in expected if actual.get(key) != expected[key])


def sample_failures(pdf: Path) -> list[str]:
    """What is wrong with one sample: field names and statuses only, never content."""
    if not expected_path(pdf).is_file():
        return ["no expected.json (write the golden from the printed PDF)"]
    outcome = parse_pdf_sandboxed(pdf.read_bytes())
    if outcome.invoice is None:
        return [f"error_code={outcome.error_code}"]
    failures = [] if outcome.status == "parsed" else [f"status={outcome.status}"]
    failures += snapshot_failures(outcome)
    actual = ExpectedInvoice.from_parsed(outcome.invoice).model_dump()
    return failures + differing_fields(actual, load_expected(pdf).model_dump())


def snapshot_failures(outcome: ParseOutcome) -> list[str]:
    """A real sample must keep its snapshot (unless a wrapped item name skips it), and
    re-parsing it must give the same invoice."""
    if outcome.snapshot is None:
        skipped_for_wrapped_name = outcome.snapshot_status is SnapshotStatus.SKIPPED_WRAPPED_NAME
        return [] if skipped_for_wrapped_name else ["no snapshot"]
    reparsed = parse_document(outcome.snapshot, default_registry())
    return [] if reparsed.invoice == outcome.invoice else ["snapshot re-parse differs"]


def test_real_samples_match_golden() -> None:
    if not SAMPLES:
        pytest.skip("SKIPPED: no real samples (samples/invoices holds no PDFs)")
    failures = {
        f"sample-{index}": problems
        for index, pdf in enumerate(SAMPLES, start=1)
        if (problems := sample_failures(pdf))
    }
    assert not failures, failures


# --- Personal data on real files (local only) -------------------------------------------------

# Words of the labels themselves; everything else on a customer line is the customer's.
_LABEL_WORDS = {"customer", "name", "details", "delivery", "address", "gstin", "unregistered"}
_LABEL_WORDS |= {"state", "and", "place", "of", "supply", "legal", "entity"}
_OWNER_LABEL = "legal entity name"
_NAME_LABEL = "restaurant name"
_ADDRESS_LABEL = "restaurant address"


def _is_personal(line: Line, region: Region, in_block: bool, after_owner: bool) -> bool:
    """A line that may hold personal data: inside a customer block, the owner's name line or
    one wrapped from it (no label of its own), or any line outside the tables that the
    allow-lists do not keep (found from the patterns, not by running redaction)."""
    text = line.text.strip()
    return (
        in_block
        or text.casefold().startswith(_OWNER_LABEL)
        or (after_owner and ":" not in text)
        or (region is not Region.TABLE and not allow_listed(text, region))
    )


def personal_tokens(doc: ExtractedDocument) -> set[str]:
    """Words printed only on lines that may hold personal data, in the UNREDACTED document.

    Derived at run time, never written down. Three independent sources (see ``_is_personal``):
    customer blocks (from a start label through the end label, whose value is the customer's
    state), the owner's name and its wrapped lines, and every line outside the tables that is
    not allow-listed. Words also printed on a kept line cannot prove a leak and are left out,
    except the restaurant name's: that line is where a customer name joined at normal word
    spacing would sit, so its words never excuse a token, unless they also appear in the
    restaurant's own address (a locality in both). Short numbers are left out too (a house
    number would match amounts and quantities); 6+ digits stay (PIN codes, phone numbers).
    """
    starts = tuple(s.casefold() for s in labels.CUSTOMER_BLOCK_START)
    ends = tuple(e.casefold() for e in labels.CUSTOMER_BLOCK_END)
    personal: set[str] = set()
    elsewhere: set[str] = set()
    name_words: set[str] = set()
    address_words: set[str] = set()
    in_block = after_owner = False
    for page in doc.pages:
        for line, region in zip(page.lines, regions(page), strict=True):
            text = line.text.strip().casefold()
            in_block = in_block or text.startswith(starts)
            closed_by = next((end for end in ends if in_block and text.startswith(end)), None)
            if closed_by is not None:
                # The closing line's label stays (as a stub); only its value is personal.
                elsewhere |= significant_words(closed_by)
                personal |= significant_words(text[len(closed_by) :])
                in_block = False
            elif _is_personal(line, region, in_block, after_owner):
                personal |= significant_words(text)
            elif text.startswith(_NAME_LABEL):
                elsewhere |= significant_words(_NAME_LABEL)
                name_words |= significant_words(text[len(_NAME_LABEL) :])
            else:
                elsewhere |= significant_words(text)
            if text.startswith(_ADDRESS_LABEL):
                address_words |= significant_words(text[len(_ADDRESS_LABEL) :])
            after_owner = text.startswith(_OWNER_LABEL) or (after_owner and ":" not in text)
    candidates = personal - elsewhere - (name_words & address_words) - _LABEL_WORDS
    return {token for token in candidates if not token.isdigit() or len(token) >= 6}


def outcome_texts(outcome: ParseOutcome) -> str:
    """Every text the outcome stores: the invoice's string fields and the snapshot's lines
    (word coordinates are left out: a house number would match them)."""
    texts: list[str] = [outcome.snapshot.text] if outcome.snapshot else []
    pending: list[object] = [outcome.invoice.model_dump(mode="json")] if outcome.invoice else []
    while pending:
        value = pending.pop()
        if isinstance(value, dict):
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, str):
            texts.append(value)
    return "\n".join(texts).casefold()


def test_real_samples_leak_no_customer_data() -> None:
    """No customer-block or owner word in the outcome (invoice and snapshot); the order ID is
    kept. Failures report counts only, never the words."""
    if not SAMPLES:
        pytest.skip("SKIPPED: no real samples (samples/invoices holds no PDFs)")
    failures: dict[str, str] = {}
    for index, pdf in enumerate(SAMPLES, start=1):
        outcome = parse_pdf_sandboxed(pdf.read_bytes())
        document = load_document(pdf.read_bytes())
        tokens = personal_tokens(document)
        # The merchant state is derived from the restaurant's own GSTIN code; it may name the
        # same state as the customer's place of supply without coming from it.
        merchant = outcome.invoice.merchant if outcome.invoice else None
        tokens -= significant_words(merchant.state or "") if merchant else set()
        # The redacted document is checked even when its snapshot was skipped.
        stored = (
            outcome_texts(outcome) + redact_document(document, labels.REDACTION_LABELS).to_json()
        )
        # Compared word by word with the same tokeniser, so a Devanagari word is matched whole.
        leaked = tokens & significant_words(stored)
        order_id = outcome.invoice.external_order_id if outcome.invoice else ""
        snapshot_text = outcome.snapshot.text if outcome.snapshot else ""
        # A skipped snapshot has no order ID to keep; its outcome is still checked for leaks.
        kept_order = outcome.snapshot is None or (bool(order_id) and order_id in snapshot_text)
        if not tokens or leaked or not kept_order:
            failures[f"sample-{index}"] = (
                f"tokens={len(tokens)} leaked={len(leaked)} order_id_kept={kept_order}"
            )
    assert not failures, failures
