"""Pre-fills golden-set files from the current parser so a human only has to correct them.

    uv run python -m app.tools.label_helper samples/invoices   # searches subfolders too

It never overwrites an existing ``*.expected.json``: those are hand-checked truth.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from app.parsers.pipeline import ErrorCode
from app.parsers.sandbox import parse_pdf_sandboxed
from app.tools.expected import comparable, expected_path
from app.tools.pdf_files import find_pdfs, read_pdf

__all__ = ["PrefillError", "main", "prefill"]


class PrefillError(Exception):
    """The PDF could not be parsed, so there is nothing to pre-fill from."""


def prefill(pdf_path: Path) -> Path:
    """Write ``<pdf>.expected.json`` from the parser's output and return its path.

    Raises ``FileExistsError`` if the file exists and ``PrefillError`` if it could not be read
    or parsed. The golden leaves out ``new_fingerprint``, as the comparison does (``comparable``).
    """
    target = expected_path(pdf_path)
    if target.exists():
        raise FileExistsError(target)
    data = read_pdf(pdf_path)
    if isinstance(data, ErrorCode):
        raise PrefillError(f"{data}")
    outcome = parse_pdf_sandboxed(data)
    if outcome.invoice is None:
        raise PrefillError(f"{outcome.error_code}")
    expected = comparable(outcome.invoice)
    # Mode "x" fails instead of overwriting, even if the file appeared since the check above.
    with target.open("x", encoding="utf-8") as handle:
        handle.write(expected.model_dump_json(indent=2) + "\n")
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pre-fill *.expected.json for each PDF.")
    parser.add_argument("folder", type=Path)
    folder: Path = parser.parse_args(argv).folder
    if not folder.is_dir():
        print(f"not a folder: {folder}", file=sys.stderr)
        return 2
    written = skipped = failed = 0
    for pdf_path in find_pdfs(folder):
        try:
            prefill(pdf_path)
            written += 1
        except FileExistsError:
            skipped += 1
        except PrefillError as error:
            failed += 1
            print(f"{pdf_path.name}: {error}", file=sys.stderr)
    print(f"written {written}, skipped {skipped}, failed {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
