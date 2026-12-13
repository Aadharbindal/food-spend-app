"""What the real-sample tests share (``samples/invoices`` is gitignored real user data)."""

from app.tools.pdf_files import find_pdfs
from app.tools.scorecard import DEFAULT_FOLDER

# The same folder and discovery rule as the scorecard and the CLI.
SAMPLES = find_pdfs(DEFAULT_FOLDER) if DEFAULT_FOLDER.is_dir() else []


def differing_fields(actual: dict[str, object], expected: dict[str, object]) -> list[str]:
    """Names of the golden's fields whose value differs (never the values themselves)."""
    return sorted(key for key in expected if actual.get(key) != expected[key])
