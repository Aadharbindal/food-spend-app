"""Finding and reading the PDFs of a folder, the one way every tool does it."""

from pathlib import Path

from app.parsers.pipeline import ErrorCode
from app.parsers.sandbox import DEFAULT_LIMITS

__all__ = ["find_pdfs", "read_pdf", "relative_name"]


def find_pdfs(folder: Path) -> list[Path]:
    """Every ``.pdf`` file under ``folder`` (subfolders included), sorted for stable output.

    The extension is matched case-insensitively on every OS (``rglob`` alone is not).
    """
    return sorted(
        path for path in folder.rglob("*") if path.suffix.lower() == ".pdf" and path.is_file()
    )


def relative_name(pdf: Path, folder: Path) -> str:
    """The file's name for reports: POSIX path relative to ``folder``, without the ``.pdf``.

    A bare stem is ambiguous when two subfolders hold a file of the same name.
    """
    return pdf.relative_to(folder).with_suffix("").as_posix()


def read_pdf(path: Path, max_bytes: int = DEFAULT_LIMITS.max_bytes) -> bytes | ErrorCode:
    """The file's bytes, or the error code that the sandbox would report for it; never raises.

    At most ``max_bytes + 1`` bytes are read, so an oversized file is rejected without being
    loaded into this process (the sandbox's own size check only runs on bytes already read).
    """
    try:
        with path.open("rb") as handle:
            data = handle.read(max_bytes + 1)
    except OSError:
        return ErrorCode.PDF_UNPROCESSABLE
    return ErrorCode.FILE_TOO_LARGE if len(data) > max_bytes else data
