"""Size limits shared by the parser sandbox, the upload endpoint and invoice storage.

A module of its own (standard library only) so that importing the cap does not load the
parsers and pdfplumber.
"""

from __future__ import annotations

__all__ = ["MAX_PDF_BYTES", "PARSE_TIMEOUT_SECONDS"]

# The hard cap on one invoice PDF (global constraints: 5 MiB = 5,242,880 bytes). The sandbox
# refuses larger input, and the invoices bucket's limit is this plus the encryption overhead.
MAX_PDF_BYTES = 5 * 1024 * 1024
# The sandbox kills a parse that runs longer than this (foundation spec 7.3, step 6), unless the
# setting of the same name says otherwise. The API's parse queue is sized against that setting.
PARSE_TIMEOUT_SECONDS = 15
