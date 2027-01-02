"""`fsa-jobs reparse` (spec 6.8): orders with an invoice an older parser read are re-parsed with
the current one (snapshot replayed, else held PDF parsed in the sandbox) and rebuilt, unless the
user corrected them or the new parse ranks worse or names another order.

Orders are seeded the way uploads leave them (`seed_order`). An invoice is made "old" by
setting its `parser_version` as superuser. Most runs pass `--order`, so the counts are this
test's own; a run over every order asserts only on this test's rows.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from tests.db_harness import Stack, TestUser, admin_rows, connect_as_api, tombstone
from tests.fake_clock import FakeClock, frozen_now
from tests.jobs.support import CliRun, RunCli, job_run_count
from tests.order_support import (
    COMBINED,
    COMBINED_NEEDS_REVIEW,
    COMBINED_OTHER_TOTALS,
    MERCHANT_ONLY,
    OLD_PARSER_VERSION,
    TOING_BILLS,
    TOING_DELIVERY,
    TOING_EMAIL,
    SeededOrder,
    charges_of,
    child_sums,
    children_sources,
    drop_snapshot,
    fixture_outcome,
    invoice_state,
    items_of,
    make_old,
    new_order_id,
    order_row,
    order_totals,
    random_user_key,
    reseal_snapshot,
    seed_order,
    snapshot_of_seed_order,
)
from tests.upload_support import Uploader

from app.config import Settings
from app.db.rebuild import replay_snapshot
from app.jobs import reparse as reparse_module
from app.parsers.document import ExtractedDocument
from app.parsers.pipeline import ErrorCode, ParseOutcome
from app.parsers.registry import current_parser_versions
from app.parsers.sandbox import SandboxLimits
from app.storage import InvoiceStore

pytestmark = pytest.mark.db

COMMAND = "reparse"
FLAGGED_SUMMARY = "zomato_summary_unknown_charge"
# What a re-parse may change on an invoice row.
PARSE_COLUMNS = ("status", "parser_version", "snapshot_status", "review_reasons", "order_id")

type Seeded = Callable[..., SeededOrder]


@pytest.fixture
def seeded(stack: Stack, stack_settings: Settings, store: InvoiceStore) -> Seeded:
    """`seeded(user, names=...)`: the user's order from those fixtures (default: a combined
    source and a merchant-only invoice), every snapshot printing the order's own ID."""

    def make(user: TestUser, names: tuple[str, ...] = (COMBINED, MERCHANT_ONLY)) -> SeededOrder:
        order = seed_order(stack, stack_settings, store, user, names)
        for name, invoice_id in zip(names, order.invoice_ids, strict=True):
            plaintext = snapshot_of_seed_order(name)
            reseal_snapshot(stack, user, invoice_id, order.key, plaintext)
        return order

    return make


def parse_state(stack: Stack, invoice_id: uuid.UUID) -> dict[str, Any]:
    row = invoice_state(stack, invoice_id)
    return {column: row[column] for column in PARSE_COLUMNS}


def order_snapshot(stack: Stack, order: SeededOrder) -> object:
    """Everything a re-parse could change about the order: its row, children and invoices."""
    return (
        order_row(stack, order.order_id),
        items_of(stack, order.order_id),
        [invoice_state(stack, invoice_id) for invoice_id in order.invoice_ids],
        snapshots_of(stack, order),
    )


def snapshots_of(stack: Stack, order: SeededOrder) -> list[tuple[Any, ...]]:
    return admin_rows(
        stack,
        "select invoice_id, ciphertext from public.invoice_snapshots"
        " where invoice_id = any(%s) order by invoice_id",
        (order.invoice_ids,),
    )


def expire_pdf(stack: Stack, invoice_id: uuid.UUID) -> None:
    admin_rows(
        stack,
        "update public.invoices set pdf_expires_at = uploaded_at - interval '1 day'"
        " where id = %s returning id",
        (invoice_id,),
    )


def run_for(run_cli: RunCli, order: SeededOrder, *args: str) -> CliRun:
    return run_cli(COMMAND, "--order", str(order.order_id), *args)


def test_reparse_brings_an_old_order_to_the_current_parser(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (COMBINED, MERCHANT_ONLY, COMBINED_NEEDS_REVIEW))
    combined, merchant_only, needs_review = order.invoice_ids
    make_old(stack, *order.invoice_ids)
    # The old parse left the order without its charges: the rebuild writes them again.
    admin_rows(
        stack,
        "delete from public.order_charges where order_id = %s returning id",
        (order.order_id,),
    )
    events = job_run_count(stack)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["outcome"]) == (0, "ok")
    assert result.summary["counts"] == {"reparsed": 1}
    for invoice_id in order.invoice_ids:
        assert parse_state(stack, invoice_id)["parser_version"] in current_parser_versions()
        assert parse_state(stack, invoice_id)["order_id"] == str(order.order_id)
    assert children_sources(stack, order.order_id) == {str(combined)}
    assert order_totals(stack, order.order_id) == child_sums(stack, order.order_id)
    assert order_row(stack, order.order_id)["completeness"] == "complete"
    # The peer is checked against the new source, which prints another merchant.
    assert parse_state(stack, merchant_only)["review_reasons"] == ["conflicting_invoice"]
    # The needs-review invoice keeps its own reason, and is not checked against the source.
    assert parse_state(stack, needs_review)["status"] == "needs_review"
    assert "conflicting_invoice" not in parse_state(stack, needs_review)["review_reasons"]
    assert job_run_count(stack) == events + 1


def test_reparse_gives_an_order_the_total_of_its_flagged_summary(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    """Before `zomato-summary-1.1.0` a summary that needs review never replaced the invoice, so
    what only the summary has was not in the order's total."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (COMBINED, FLAGGED_SUMMARY))
    combined, summary = order.invoice_ids
    for table in ("order_items", "order_charges"):
        admin_rows(
            stack,
            f"update public.{table} set source_invoice_id = %s where order_id = %s returning id",  # noqa: S608 - constants
            (combined, order.order_id),
        )
    make_old(stack, *order.invoice_ids)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"reparsed": 1})
    assert children_sources(stack, order.order_id) == {str(summary)}
    paid = fixture_outcome(FLAGGED_SUMMARY).invoice
    assert paid is not None
    assert order_row(stack, order.order_id)["grand_total"] == paid.grand_total
    assert parse_state(stack, summary)["review_reasons"] == ["unknown_charge_label"]


def test_reparse_never_touches_a_corrected_order(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    now = frozen_now(clock)
    user = uploader()
    order = seeded(user)
    make_old(stack, *order.invoice_ids)
    admin_rows(
        stack,
        "update public.orders set corrected_at = %s where id = %s returning id",
        (now, order.order_id),
    )
    before = order_snapshot(stack, order)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"skipped_corrected": 1})
    assert order_snapshot(stack, order) == before


def test_reparse_skips_an_order_the_new_parse_ranks_worse(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    combined, _ = order.invoice_ids
    # The "new parser" reads the combined invoice as a merchant-only one: a regression.
    reseal_snapshot(stack, user, combined, order.key, snapshot_of_seed_order(MERCHANT_ONLY))
    make_old(stack, *order.invoice_ids)
    before = order_snapshot(stack, order)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"skipped_worse": 1})
    assert order_snapshot(stack, order) == before


def test_reparse_never_moves_an_invoice_to_another_order(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    """Review Focus 4: the stored order ID no longer matches what the invoices print, so no new
    parse fits the order. Nothing moves, and nothing is rewritten."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    make_old(stack, *order.invoice_ids)
    admin_rows(
        stack,
        "update public.orders set external_order_id = %s where id = %s returning id",
        (new_order_id(), order.order_id),
    )
    before = order_snapshot(stack, order)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"no_fit": 1})
    assert order_snapshot(stack, order) == before


def test_reparse_from_a_held_pdf_stores_a_new_snapshot(
    stack: Stack,
    stack_settings: Settings,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    seeded: Seeded,
) -> None:
    """The invoice has no snapshot, so its held PDF is parsed in the real sandbox; the new
    snapshot is stored and replays to the current parser's invoice."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (MERCHANT_ONLY,))
    [invoice_id] = order.invoice_ids
    drop_snapshot(stack, invoice_id)
    make_old(stack, invoice_id)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"reparsed": 1})
    assert parse_state(stack, invoice_id)["snapshot_status"] == "stored"
    assert len(snapshots_of(stack, order)) == 1
    with connect_as_api(stack) as conn:
        replayed = replay_snapshot(conn, user.id, invoice_id, order.key)
    assert replayed is not None
    assert replayed.parser_version in current_parser_versions()
    assert children_sources(stack, order.order_id) == {str(invoice_id)}


def snapshot_without_city(name: str) -> bytes:
    """The fixture's snapshot as redaction made it before it kept the restaurant's city."""
    document = ExtractedDocument.from_json(snapshot_of_seed_order(name).decode())
    pages = tuple(
        replace(
            page,
            lines=tuple(line for line in page.lines if "Restaurant Address" not in line.text),
        )
        for page in document.pages
    )
    return replace(document, pages=pages).to_json().encode()


@pytest.mark.parametrize(
    ("held", "city"),
    [pytest.param(True, "Jaipur", id="held"), pytest.param(False, None, id="gone")],
)
def test_reparse_takes_the_city_an_old_snapshot_lacks_from_the_held_pdf(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    seeded: Seeded,
    held: bool,
    city: str | None,
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (MERCHANT_ONLY,))
    [invoice_id] = order.invoice_ids
    reseal_snapshot(stack, user, invoice_id, order.key, snapshot_without_city(MERCHANT_ONLY))
    if not held:
        expire_pdf(stack, invoice_id)
    make_old(stack, invoice_id)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"reparsed": 1})
    assert order_row(stack, order.order_id)["merchant_city"] == city


def test_reparse_counts_an_invoice_without_snapshot_or_pdf_as_no_source(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    drop_snapshot(stack, merchant_only)
    expire_pdf(stack, merchant_only)
    make_old(stack, *order.invoice_ids)

    first = run_for(run_cli, order)

    assert (first.exit_code, first.summary["counts"]) == (0, {"no_source": 1, "reparsed": 1})
    assert parse_state(stack, merchant_only)["parser_version"] == OLD_PARSER_VERSION
    assert parse_state(stack, combined)["parser_version"] != OLD_PARSER_VERSION
    before = order_snapshot(stack, order)

    # It stays a candidate: each later run reports it and writes nothing.
    second = run_for(run_cli, order)

    assert second.exit_code == 0
    assert second.summary["counts"] == {"no_source": 1, "skipped_no_source": 1}
    assert order_snapshot(stack, order) == before


def test_reparse_is_idempotent(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    make_old(stack, *order.invoice_ids)
    assert run_for(run_cli, order).summary["counts"] == {"reparsed": 1}
    after_first = order_snapshot(stack, order)
    events = job_run_count(stack)

    second = run_for(run_cli, order)

    assert (second.exit_code, second.summary["counts"]) == (0, {})
    assert order_snapshot(stack, order) == after_first
    assert job_run_count(stack) == events


def test_reparse_dry_run_changes_nothing(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    make_old(stack, *order.invoice_ids)
    before = order_snapshot(stack, order)
    events = job_run_count(stack)

    result = run_for(run_cli, order, "--dry-run")

    assert (result.exit_code, result.summary["counts"]) == (0, {"would_reparse": 1})
    assert order_snapshot(stack, order) == before
    assert job_run_count(stack) == events


def test_reparse_counts_an_old_invoice_without_order_as_no_order(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    """A run over every order: only this test's rows are asserted on."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    make_old(stack, combined)
    # An old parsed invoice of no order (an upload whose parse created none).
    admin_rows(
        stack,
        "update public.invoices set order_id = null where id = %s returning id",
        (merchant_only,),
    )
    make_old(stack, merchant_only)

    result = run_cli(COMMAND)

    assert result.exit_code == 0
    assert result.summary["counts"]["no_order"] >= 1
    assert result.summary["counts"]["reparsed"] >= 1
    assert parse_state(stack, merchant_only)["parser_version"] == OLD_PARSER_VERSION
    assert parse_state(stack, merchant_only)["order_id"] is None
    assert parse_state(stack, combined)["parser_version"] != OLD_PARSER_VERSION


def test_reparse_counts_a_snapshot_that_does_not_open_as_failed(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    """F16(e): a re-parse that fails leaves the order untouched and makes the run exit 1."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    # Sealed under a key the user does not hold: it does not open.
    reseal_snapshot(stack, user, combined, random_user_key(), snapshot_of_seed_order(COMBINED))
    # One invoice cannot be re-parsed at all: it is reported although the order fails.
    drop_snapshot(stack, merchant_only)
    expire_pdf(stack, merchant_only)
    make_old(stack, *order.invoice_ids)
    before = order_snapshot(stack, order)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["outcome"]) == (1, "partial")
    assert result.summary["counts"] == {"failed": 1, "no_source": 1}
    assert order_snapshot(stack, order) == before


def test_reparse_of_a_pdf_that_does_not_parse_is_failed(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    seeded: Seeded,
    jobs_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (MERCHANT_ONLY,))
    [invoice_id] = order.invoice_ids
    drop_snapshot(stack, invoice_id)
    make_old(stack, invoice_id)
    given: list[SandboxLimits] = []

    def fails(_pdf: bytes, limits: SandboxLimits) -> ParseOutcome:
        given.append(limits)
        return ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)

    monkeypatch.setattr(reparse_module, "parse_pdf_sandboxed", fails)
    monkeypatch.setattr(jobs_settings, "parse_timeout_seconds", 45)
    before = order_snapshot(stack, order)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (1, {"failed": 1})
    assert order_snapshot(stack, order) == before
    assert given == [SandboxLimits(timeout_s=45)]


@pytest.mark.parametrize(
    ("change", "counts", "exit_code"),
    [
        ("reclaim", {"failed": 1}, 1),
        ("tombstone", {"skipped_tombstoned": 1}, 0),
        ("delete", {"already_gone": 1}, 0),
        ("correct", {"skipped_corrected": 1}, 0),
    ],
)
def test_reparse_rechecks_the_order_under_its_locks(
    stack: Stack,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    seeded: Seeded,
    monkeypatch: pytest.MonkeyPatch,
    change: str,
    counts: dict[str, int],
    exit_code: int,
) -> None:
    """Between the parses and the apply: an invoice of the order uploaded again (the order
    changed: left for the next run), the account's deletion started, the order deleted, or the
    user corrected it (which does not change the order's invoices: only the re-check of
    `corrected_at` under the lock stops the re-parse)."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user)
    combined, merchant_only = order.invoice_ids
    make_old(stack, *order.invoice_ids)
    items_before = items_of(stack, order.order_id)

    def fault(point: str) -> None:
        assert point in reparse_module.REPARSE_FAULT_POINTS
        if change == "reclaim":
            admin_rows(
                stack,
                "update public.invoices set uploaded_at = uploaded_at + interval '1 second'"
                " where id = %s returning id",
                (merchant_only,),
            )
        elif change == "tombstone":
            tombstone(stack, user)
        elif change == "correct":
            admin_rows(
                stack,
                "update public.orders set corrected_at = now() where id = %s returning id",
                (order.order_id,),
            )
        else:
            admin_rows(
                stack, "delete from public.orders where id = %s returning id", (order.order_id,)
            )

    monkeypatch.setattr(reparse_module, "inject_fault", fault)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (exit_code, counts)
    if change != "delete":
        assert parse_state(stack, combined)["parser_version"] == OLD_PARSER_VERSION
        assert items_of(stack, order.order_id) == items_before


# --- the source choice: ingest's rule ------------------------------------------------------


def test_an_equal_peer_never_takes_over_a_source_that_cannot_be_reparsed(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    """The source has neither a snapshot nor a held PDF; the peer ingest refused (flagged
    `conflicting_invoice`) re-parses to a rank equal to the source's. It does not take over:
    the children and totals stay, and the peer is checked against the source again."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (COMBINED, COMBINED_OTHER_TOTALS))
    combined, peer = order.invoice_ids
    assert parse_state(stack, peer)["review_reasons"] == ["conflicting_invoice"]
    drop_snapshot(stack, combined)
    expire_pdf(stack, combined)
    make_old(stack, *order.invoice_ids)
    order_before = order_row(stack, order.order_id)
    children_before = (items_of(stack, order.order_id), charges_of(stack, order.order_id))

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"no_source": 1, "reparsed": 1})
    assert order_row(stack, order.order_id) == order_before
    assert (items_of(stack, order.order_id), charges_of(stack, order.order_id)) == children_before
    assert children_sources(stack, order.order_id) == {str(combined)}
    assert parse_state(stack, peer)["parser_version"] != OLD_PARSER_VERSION
    assert parse_state(stack, peer)["review_reasons"] == ["conflicting_invoice"]
    assert parse_state(stack, combined)["parser_version"] == OLD_PARSER_VERSION


def test_a_strictly_better_new_parse_takes_over_the_source(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    """The source is a combined invoice that needs review; the merchant-only peer re-parses as
    a parsed combined invoice (the new parser reads more), which ranks strictly better."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (COMBINED_NEEDS_REVIEW, MERCHANT_ONLY))
    needs_review, merchant_only = order.invoice_ids
    assert children_sources(stack, order.order_id) == {str(needs_review)}
    reseal_snapshot(stack, user, merchant_only, order.key, snapshot_of_seed_order(COMBINED))
    make_old(stack, *order.invoice_ids)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"reparsed": 1})
    assert children_sources(stack, order.order_id) == {str(merchant_only)}
    assert order_totals(stack, order.order_id) == child_sums(stack, order.order_id)
    assert parse_state(stack, merchant_only)["status"] == "parsed"
    assert parse_state(stack, needs_review)["status"] == "needs_review"


def test_equal_new_ranks_keep_the_orders_earlier_ranking(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    """Two merchant-only invoices both re-parse as parsed combined ones, strictly better than
    the source: the first of them in the order's earlier ranking (here the earlier upload)
    becomes the source."""
    frozen_now(clock)
    user = uploader()
    order = seeded(user, (COMBINED_NEEDS_REVIEW, MERCHANT_ONLY, MERCHANT_ONLY))
    _, first, second = order.invoice_ids
    for invoice_id in (first, second):
        reseal_snapshot(stack, user, invoice_id, order.key, snapshot_of_seed_order(COMBINED))
    make_old(stack, *order.invoice_ids)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"reparsed": 1})
    assert children_sources(stack, order.order_id) == {str(first)}
    # The other one is checked against it, and prints the same: no conflict.
    assert parse_state(stack, second)["status"] == "parsed"


def test_reparse_dry_run_reports_what_it_can_tell_without_parsing(
    stack: Stack, uploader: Uploader, clock: FakeClock, run_cli: RunCli, seeded: Seeded
) -> None:
    now = frozen_now(clock)
    user = uploader()
    corrected = seeded(user)
    make_old(stack, *corrected.invoice_ids)
    admin_rows(
        stack,
        "update public.orders set corrected_at = %s where id = %s returning id",
        (now, corrected.order_id),
    )
    # Another user: every seeded order of one user is the same order (one printed order ID).
    sourceless = seeded(uploader(), (MERCHANT_ONLY,))
    [invoice_id] = sourceless.invoice_ids
    drop_snapshot(stack, invoice_id)
    expire_pdf(stack, invoice_id)
    make_old(stack, invoice_id)
    before = (order_snapshot(stack, corrected), order_snapshot(stack, sourceless))

    first = run_for(run_cli, corrected, "--dry-run")
    second = run_for(run_cli, sourceless, "--dry-run")

    assert (first.exit_code, first.summary["counts"]) == (0, {"skipped_corrected": 1})
    assert second.exit_code == 0
    assert second.summary["counts"] == {"no_source": 1, "skipped_no_source": 1}
    assert (order_snapshot(stack, corrected), order_snapshot(stack, sourceless)) == before


def test_reparse_rebuilds_every_part_of_an_order(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
) -> None:
    frozen_now(clock)
    user = uploader()
    order = seed_order(stack, stack_settings, store, user, TOING_BILLS)
    make_old(stack, *order.invoice_ids)
    before = order_row(stack, order.order_id)
    # The old parse left the order without its charges: the rebuild writes them again.
    admin_rows(
        stack,
        "delete from public.order_charges where order_id = %s returning id",
        (order.order_id,),
    )

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"reparsed": 1})
    assert order_row(stack, order.order_id) == before
    assert order_totals(stack, order.order_id) == child_sums(stack, order.order_id)
    assert children_sources(stack, order.order_id) == {str(i) for i in order.invoice_ids}


def test_reparse_never_turns_a_bill_into_another_part(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
) -> None:
    """The "new parser" reads the fee bill as a second delivery bill: nothing is written."""
    frozen_now(clock)
    user = uploader()
    order = seed_order(stack, stack_settings, store, user, TOING_BILLS)
    snapshot = fixture_outcome(TOING_DELIVERY).snapshot
    assert snapshot is not None
    reseal_snapshot(stack, user, order.invoice_ids[2], order.key, snapshot.to_json().encode())
    make_old(stack, *order.invoice_ids)
    before = order_snapshot(stack, order)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"no_fit": 1})
    assert order_snapshot(stack, order) == before


@pytest.mark.parametrize("lost", [False, True])
def test_reparse_never_adds_the_bills_to_their_email(
    stack: Stack,
    stack_settings: Settings,
    store: InvoiceStore,
    uploader: Uploader,
    clock: FakeClock,
    run_cli: RunCli,
    *,
    lost: bool,
) -> None:
    """``lost``: the email itself cannot be read again, so only the bills are."""
    frozen_now(clock)
    user = uploader()
    order = seed_order(stack, stack_settings, store, user, (*TOING_BILLS, TOING_EMAIL))
    email = order.invoice_ids[-1]
    make_old(stack, *(order.invoice_ids[:-1] if lost else order.invoice_ids))
    before = order_row(stack, order.order_id)

    result = run_for(run_cli, order)

    assert (result.exit_code, result.summary["counts"]) == (0, {"reparsed": 1})
    assert order_row(stack, order.order_id) == before
    assert children_sources(stack, order.order_id) == {str(email)}
