"""Where each line of a Zomato invoice sits, and whether the allow-lists keep it.

Written independently of ``app.parsers.redaction`` (from the label configuration only), so the
synthetic snapshot tests and the real-sample PII test check redaction instead of re-running it.
"""

import re
from enum import Enum

from app.parsers.document import Page
from app.parsers.zomato import labels

_TABLE_HEADERS = (labels.MERCHANT_TABLE_HEADER, labels.PLATFORM_TABLE_HEADER)
_STUBS = (*labels.CUSTOMER_BLOCK_START, *labels.CUSTOMER_BLOCK_END)


class Region(Enum):
    HEADER = "header"
    TABLE = "table"
    FOOTER = "footer"


def regions(page: Page) -> list[Region]:
    """Header above the table header, table down to its totals row (both totals labels start
    with "Total"), footer below."""
    found: list[Region] = []
    region = Region.HEADER
    for line in page.lines:
        if region is Region.HEADER and line.text in _TABLE_HEADERS:
            region = Region.TABLE
        found.append(region)
        if region is Region.TABLE and line.text.startswith(labels.PLATFORM_TOTAL_LABEL):
            region = Region.FOOTER
    return found


def allow_listed(text: str, region: Region) -> bool:
    """Whether a line outside the tables is one the allow-lists keep as printed (or a stub)."""
    if region is Region.FOOTER:
        return any(pattern.fullmatch(text) for pattern in labels.FOOTER_LINE_PATTERNS)
    if text in _STUBS or any(p.fullmatch(text) for p in labels.HEADER_LINE_PATTERNS):
        return True
    for field in labels.HEADER_FIELDS:
        match = re.fullmatch(re.escape(field.label) + r"\.?\s*:\s*(?P<value>.*)", text)
        if match is not None:
            return field.value.fullmatch(match["value"]) is not None
    return False
