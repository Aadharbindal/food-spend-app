"""Sandbox child process: opens one untrusted PDF or order email and prints a JSON ``ParseOutcome``.

Only ``app.parsers.sandbox`` starts this, as
``python -m app.parsers.worker --kind pdf|email --max-pages N --max-memory-mb M``
with the file on stdin.

Security intent:
- The memory cap is applied to this process *before* the PDF is read (``RLIMIT_AS`` on
  POSIX, a Job Object with a per-process memory limit on Windows). If the cap cannot be
  applied the worker crashes instead of parsing without it (fail closed).
- On Windows the same Job Object forbids starting child processes. On POSIX the parent
  starts the worker in its own session and kills the whole process group instead.
- Decompression bombs hit that memory cap; the parent's wall-clock timeout bounds CPU.
  ``MAX_EXTRACTED_CHARS`` additionally bounds how much text can come back.
- On Linux, also before the PDF is read, a system-call filter refuses sockets, programs and
  child processes, and other workers are kept from reading this one (``isolation``). The parent
  gives this process an allow-listed environment without secrets (see ``sandbox``).
- stdout carries only the JSON outcome. Expected rejections become error codes; anything
  unexpected is an uncaught exception, i.e. a non-zero exit the parent maps to
  ``pdf_unprocessable``. PDF text is never printed on any error path.
"""

from __future__ import annotations

import argparse
import io
import sys
from collections.abc import Sequence

import pdfplumber
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfplumber.utils.exceptions import PdfminerException

from app.parsers.document import ExtractedDocument, load_document
from app.parsers.isolation import block_network_and_programs, hide_process_memory
from app.parsers.mail import MailFormatError, read_mail
from app.parsers.models import FileKind
from app.parsers.pipeline import ErrorCode, ParseOutcome, parse_document
from app.parsers.registry import default_registry

__all__ = ["MAX_EXTRACTED_CHARS", "limit_memory", "main", "outcome_for_mail", "outcome_for_pdf"]

# Bounds the characters of text extracted across all pages of one PDF. 2,000,000 is about 400
# dense pages, far above a 10-page invoice, while keeping the JSON on stdout (words carry
# geometry) to tens of megabytes at most. A PDF that exceeds it yields ``pdf_unprocessable``.
MAX_EXTRACTED_CHARS = 2_000_000

_BYTES_PER_MB = 1024 * 1024


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    limit_memory(args.max_memory_mb * _BYTES_PER_MB)
    hide_process_memory()
    block_network_and_programs()
    content = sys.stdin.buffer.read()
    if args.kind is FileKind.EMAIL:
        outcome = outcome_for_mail(content)
    else:
        outcome = outcome_for_pdf(content, args.max_pages)
    # Bytes, not text: the output must not depend on the child's console encoding.
    sys.stdout.buffer.write(outcome.model_dump_json().encode("utf-8"))
    sys.stdout.flush()
    return 0


def outcome_for_pdf(
    pdf_bytes: bytes, max_pages: int, max_chars: int = MAX_EXTRACTED_CHARS
) -> ParseOutcome:
    """Reject PDFs we cannot or will not read, then extract and parse the rest."""
    rejection = _check_structure(pdf_bytes, max_pages)
    if rejection is not None:
        return ParseOutcome.failed(rejection)
    return _outcome_for(load_document(pdf_bytes), max_chars)


def outcome_for_mail(mail: bytes, max_chars: int = MAX_EXTRACTED_CHARS) -> ParseOutcome:
    """Parse the page of an order email; one that has no page is no invoice."""
    try:
        doc = read_mail(mail)
    except MailFormatError:
        return ParseOutcome.failed(ErrorCode.NOT_SUPPORTED_INVOICE)
    return _outcome_for(doc, max_chars)


def _outcome_for(doc: ExtractedDocument, max_chars: int) -> ParseOutcome:
    text = doc.text
    if not text:
        return ParseOutcome.failed(ErrorCode.IMAGE_PDF_UNSUPPORTED)
    if len(text) > max_chars:
        return ParseOutcome.failed(ErrorCode.PDF_UNPROCESSABLE)
    return parse_document(doc, default_registry())


def _check_structure(pdf_bytes: bytes, max_pages: int) -> ErrorCode | None:
    """Password and page-count checks, done before any page content is decoded.

    A PDF that opens with the empty password (owner-password-only encryption) is readable
    and is not rejected; only one that needs a password to open is.
    """
    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            page_count = len(pdf.pages)
    except PdfminerException as error:
        # pdfplumber wraps every pdfminer error; the original is the exception context.
        if isinstance(error.__context__, PDFPasswordIncorrect):
            return ErrorCode.PASSWORD_PROTECTED_PDF
        raise
    return ErrorCode.TOO_MANY_PAGES if page_count > max_pages else None


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="app.parsers.worker")
    parser.add_argument("--kind", type=FileKind, required=True)
    parser.add_argument("--max-pages", type=int, required=True)
    parser.add_argument("--max-memory-mb", type=int, required=True)
    return parser.parse_args(argv)


# Each OS branch below is excluded from coverage on the other OS only; see the
# "skip-on-" patterns in pyproject.toml. Both are unit-tested with fakes on their own OS
# and exercised for real by the flate-bomb test.
if sys.platform == "win32":  # pragma: skip-on-posix
    import ctypes
    from ctypes import wintypes

    JOB_OBJECT_LIMIT_ACTIVE_PROCESS = 0x8
    JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x100
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
    # Memory cap; the worker may not start any process (it is the job's only one); and
    # when the worker dies its job handle closes, which kills anything left in the job.
    WORKER_JOB_LIMIT_FLAGS = (
        JOB_OBJECT_LIMIT_PROCESS_MEMORY
        | JOB_OBJECT_LIMIT_ACTIVE_PROCESS
        | JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    )
    _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS = 9

    class _BasicLimitInformation(ctypes.Structure):
        """JOBOBJECT_BASIC_LIMIT_INFORMATION (winnt.h)."""

        _fields_ = (
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        )

    class _IoCounters(ctypes.Structure):
        """IO_COUNTERS (winnt.h)."""

        _fields_ = tuple(
            (name, ctypes.c_uint64)
            for name in (
                "ReadOperationCount",
                "WriteOperationCount",
                "OtherOperationCount",
                "ReadTransferCount",
                "WriteTransferCount",
                "OtherTransferCount",
            )
        )

    class _ExtendedLimitInformation(ctypes.Structure):
        """JOBOBJECT_EXTENDED_LIMIT_INFORMATION (winnt.h)."""

        _fields_ = (
            ("BasicLimitInformation", _BasicLimitInformation),
            ("IoInfo", _IoCounters),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        )

    def _kernel32() -> ctypes.WinDLL:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.SetInformationJobObject.argtypes = (
            wintypes.HANDLE,
            ctypes.c_int,
            ctypes.c_void_p,
            wintypes.DWORD,
        )
        kernel32.SetInformationJobObject.restype = wintypes.BOOL
        kernel32.GetCurrentProcess.restype = wintypes.HANDLE
        kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        kernel32.AssignProcessToJobObject.restype = wintypes.BOOL
        return kernel32

    def _succeeded(result: object) -> None:
        if not result:
            raise ctypes.WinError(ctypes.get_last_error())

    def limit_memory(max_bytes: int) -> None:
        """Put this process in a new Job Object that caps memory and forbids child processes.

        Allocations beyond the cap fail, which surfaces as ``MemoryError`` (or a crash):
        either way the worker exits non-zero. With an active-process limit of one, any
        attempt to spawn a process fails, so nothing can outlive the parent's timeout kill
        while holding the stdout pipe open. A process cannot leave its job; the job handle
        is deliberately left open until the process exits (closing it kills the job).
        """
        kernel32 = _kernel32()
        job = kernel32.CreateJobObjectW(None, None)
        _succeeded(job)
        limits = _ExtendedLimitInformation()
        limits.BasicLimitInformation.LimitFlags = WORKER_JOB_LIMIT_FLAGS
        limits.BasicLimitInformation.ActiveProcessLimit = 1
        limits.ProcessMemoryLimit = max_bytes
        _succeeded(
            kernel32.SetInformationJobObject(
                job,
                _JOB_OBJECT_EXTENDED_LIMIT_INFORMATION_CLASS,
                ctypes.byref(limits),
                ctypes.sizeof(limits),
            )
        )
        _succeeded(kernel32.AssignProcessToJobObject(job, kernel32.GetCurrentProcess()))

else:  # pragma: skip-on-Windows_NT
    import resource

    def limit_memory(max_bytes: int) -> None:
        """Cap this process's address space; allocations beyond it raise ``MemoryError``.

        Soft and hard limits are both lowered, so the PDF code cannot raise them again.
        """
        resource.setrlimit(resource.RLIMIT_AS, (max_bytes, max_bytes))


if __name__ == "__main__":
    sys.exit(main())
