"""Finding the PDFs of a folder, the one way every tool does it."""

from pathlib import Path

__all__ = ["find_pdfs"]


def find_pdfs(folder: Path) -> list[Path]:
    """Every ``.pdf`` file under ``folder`` (subfolders included), sorted for stable output.

    The extension is matched case-insensitively on every OS (``rglob`` alone is not).
    """
    return sorted(
        path for path in folder.rglob("*") if path.suffix.lower() == ".pdf" and path.is_file()
    )
