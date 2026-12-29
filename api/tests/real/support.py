"""What the real-sample tests share (``samples/invoices`` is gitignored real user data).

Failures from these tests must never print a real value: they name sample numbers, field names,
field paths and exception types only.
"""

from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app.parsers.models import Merchant, ParsedCharge
from app.tools.expected import ExpectedInvoice
from app.tools.pdf_files import find_pdfs
from app.tools.scorecard import DEFAULT_FOLDER

# The same folder and discovery rule as the scorecard and the CLI.
SAMPLES = find_pdfs(DEFAULT_FOLDER) if DEFAULT_FOLDER.is_dir() else []

type SampleCheck = Callable[[Path], list[str]]


def differing_fields(actual: dict[str, object], expected: dict[str, object]) -> list[str]:
    """Names of the golden's fields whose value differs (never the values themselves)."""
    return sorted(key for key in expected if actual.get(key) != expected[key])


def describe_failure(error: ValueError | KeyError) -> str:
    """An error as text that holds no input value: a pydantic ``ValidationError`` (a
    ``ValueError``) becomes the paths of its invalid fields, anything else its type name. Their
    own messages quote the values (dish names, prices, ids), so they are never used."""
    if isinstance(error, ValidationError):
        paths = sorted({".".join(map(str, problem["loc"])) for problem in error.errors()})
        return f"invalid: {paths}"
    return f"failed: {type(error).__name__}"


def sample_problems(check: SampleCheck, pdf: Path) -> list[str]:
    """Runs ``check`` on one sample. Loading its golden, parsing and reading back can all raise
    errors that quote real values; those become one value-free line instead."""
    try:
        return check(pdf)
    except (ValueError, KeyError) as error:
        return [describe_failure(error)]


def unkeyed_merchant(name_raw: str, city: str | None) -> Merchant:
    """A merchant printed with neither GSTIN nor FSSAI. It gets no shared merchant row, so only
    its name and city are stored, on the order."""
    return Merchant(name_raw=name_raw, gstin=None, fssai=None, city=city, state=None)


def stored_merchant(order: dict[str, Any], merchant_row: dict[str, Any] | None) -> Merchant | None:
    """The merchant as the database holds it: the name and the city from the order
    (``merchants.name_raw`` stays empty until two users report it, ``merchants.city`` always),
    the identifiers from the shared row if there is one."""
    name_raw = order["merchant_name_raw"]
    if name_raw is None:
        return None
    if merchant_row is None:
        return unkeyed_merchant(name_raw, order["merchant_city"])
    identifiers = {name: merchant_row[name] for name in ("gstin", "fssai", "state")}
    return Merchant(name_raw=name_raw, city=order["merchant_city"], **identifiers)


def charge_order(charge: ParsedCharge) -> str:
    """Charges have no line number: stored and golden ones are compared in this fixed order."""
    return charge.model_dump_json()


def storable_golden(golden: ExpectedInvoice) -> ExpectedInvoice:
    """The golden in the form the database can return it: charges in ``charge_order``, and an
    unkeyed merchant reduced to its name and city."""
    merchant = golden.merchant
    if merchant is not None and merchant.gstin is None and merchant.fssai is None:
        merchant = unkeyed_merchant(merchant.name_raw, merchant.city)
    charges = sorted(golden.charges, key=charge_order)
    return golden.model_copy(update={"charges": charges, "merchant": merchant})
