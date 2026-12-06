"""Parse invoice timestamps as Asia/Kolkata (IST), recording how precise they were."""

from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import NamedTuple
from zoneinfo import ZoneInfo

__all__ = [
    "DEFAULT_DATETIME_FORMATS",
    "IST",
    "DatetimeFormat",
    "Precision",
    "parse_ist_datetime",
]

IST = ZoneInfo("Asia/Kolkata")


class Precision(StrEnum):
    """How much of the timestamp the invoice actually printed."""

    DATE = "date"
    MINUTE = "minute"


class DatetimeFormat(NamedTuple):
    """A ``strptime`` pattern plus the precision a successful match implies."""

    pattern: str
    precision: Precision


# Module default only. Each platform's labels module passes its own exact formats.
DEFAULT_DATETIME_FORMATS: Sequence[DatetimeFormat] = (
    DatetimeFormat("%d %b %Y, %I:%M %p", Precision.MINUTE),
    DatetimeFormat("%d/%m/%Y, %H:%M", Precision.MINUTE),
    DatetimeFormat("%d/%m/%Y", Precision.DATE),
)


def parse_ist_datetime(
    text: str, *, formats: Sequence[DatetimeFormat] = DEFAULT_DATETIME_FORMATS
) -> tuple[datetime, Precision]:
    """Parse ``text`` with the first matching format into an aware IST datetime.

    A date-only value becomes midnight IST with ``Precision.DATE``.
    Raises ``ValueError`` if no format matches.
    """
    cleaned = text.strip()
    for pattern, precision in formats:
        try:
            parsed = datetime.strptime(cleaned, pattern)  # noqa: DTZ007 - tz attached below
        except ValueError:
            continue
        return parsed.replace(tzinfo=IST), precision
    raise ValueError("no datetime format matches the given text")
