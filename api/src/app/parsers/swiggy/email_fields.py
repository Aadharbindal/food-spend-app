"""Puts a printed "order delivered" email into one field per line.

The mail program prints the email over as many pages as it needs and breaks it anywhere, so
``arrange`` gives one page of a fixed size: the fields above the bill as ``Label: value`` lines, the
savings, then the bill's own lines down to what was paid. Some of it is only said by where it stands
(the restaurant is the first step of the "order journey", the user the second), and the order's time
has no year: the one of the email is used.

Left out because nothing needs it: the payment method, the distance to the restaurant, and all
that is outside these parts. Nothing else is judged here; redaction then decides line by line. An
email that does not have all the parts, or has them twice (a printed thread), stays as it is and is
no order email. Arranging an arranged one changes nothing.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from app.parsers.browser import without_version
from app.parsers.document import ExtractedDocument, Line, Page
from app.parsers.field_lines import line_with_text
from app.parsers.money import format_paise, parse_money
from app.parsers.swiggy import email_labels as labels

__all__ = ["arrange"]

# An email has no page size of its own: the paper's would make each printer a new layout.
_PAGE_WIDTH, _PAGE_HEIGHT = 595.0, 841.0


def arrange(doc: ExtractedDocument) -> ExtractedDocument:
    arranged = _arranged_lines(_one_page(doc.pages))
    if arranged is None:
        return doc
    page = Page(number=1, width=_PAGE_WIDTH, height=_PAGE_HEIGHT, lines=tuple(arranged))
    return replace(doc, pages=(page,), producer=without_version(doc.producer))


def _one_page(pages: Sequence[Page]) -> list[Line]:
    """All lines, each page's below those of the page before, without the browser's own."""
    lines: list[Line] = []
    above = 0.0
    for page in pages:
        lines += [
            _lowered(line, above)
            for line in page.lines
            if not any(pattern.fullmatch(line.text) for pattern in labels.BROWSER_LINES)
        ]
        above += page.height
    return lines


def _lowered(line: Line, by: float) -> Line:
    words = [replace(w, top=w.top + by, bottom=w.bottom + by) for w in line.words]
    return line_with_text(line.text, words)


def _arranged_lines(lines: Sequence[Line]) -> list[Line] | None:
    journey_at = _only(lines, re.compile(labels.JOURNEY_HEADER))
    order_id_at = _only(lines, labels.ORDER_ID_LINE)
    bill_at = _only(lines, re.compile(labels.TABLE_HEADER))
    if journey_at is None or order_id_at is None or bill_at is None:
        return None
    if not journey_at < order_id_at < bill_at:
        return None
    top, journey = lines[:journey_at], _journey(lines[journey_at + 1 : order_id_at])
    app = next((m["app"] for ln in top if (m := labels.SUBJECT.fullmatch(ln.text))), None)
    bill = _bill(lines[bill_at:])
    if app is None or journey is None or bill is None:
        return None
    ordered_at = _with_year(journey.restaurant_time.text, top)
    fields = (
        _field(top[0], labels.APP_LABEL, app.capitalize()),
        _field(journey.customer, labels.CUSTOMER_NAME_LABEL, journey.customer.text),
        *(_field(ln, labels.DELIVERY_ADDRESS_LABEL, ln.text) for ln in journey.address),
        _field(journey.restaurant[0], labels.RESTAURANT_NAME_LABEL, journey.restaurant_name),
        *_city_field(journey),
        lines[order_id_at],
        _field(journey.restaurant_time, labels.ORDER_TIME_LABEL, ordered_at),
    )
    savings = [line for line in top if labels.SAVING_LINE.fullmatch(line.text)]
    return [*fields, *savings, *bill]


def _only(lines: Sequence[Line], pattern: re.Pattern[str]) -> int | None:
    """Where the one line that is ``pattern`` is; None without one or with several."""
    found = [i for i, line in enumerate(lines) if pattern.fullmatch(line.text)]
    return found[0] if len(found) == 1 else None


def _field(line: Line, label: str, value: str) -> Line:
    """``label: value`` where ``line`` was."""
    first = line.words[0]
    words = (replace(first, text=f"{label}:"), *([replace(first, text=value)] if value else []))
    return line_with_text(f"{label}: {value}".rstrip(), words)


# --- The order journey ----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Journey:
    """Two steps, each a name, an address and a time: the restaurant, then the user."""

    restaurant: Sequence[Line]
    restaurant_time: Line
    customer: Line
    address: Sequence[Line]

    @property
    def restaurant_name(self) -> str:
        """The first of two lines. With any other number it is unclear which lines are the name."""
        return self.restaurant[0].text if len(self.restaurant) == 2 else ""


def _journey(lines: Sequence[Line]) -> _Journey | None:
    times = [i for i, line in enumerate(lines) if labels.STEP_TIME.fullmatch(line.text)]
    if len(times) != 2:
        return None
    restaurant, person = lines[: times[0]], lines[times[0] + 1 : times[1]]
    if not restaurant or not person:
        return None
    return _Journey(restaurant, lines[times[0]], person[0], person[1:])


def _city_field(journey: _Journey) -> list[Line]:
    """The city the restaurant's address ends in, if the delivery address ends in the same one:
    the end may also be a road, and a long address is cut short."""
    if len(journey.restaurant) != 2 or not journey.address:
        return []
    ends = [
        line.text.rpartition(",")[2].strip()
        for line in (journey.restaurant[1], journey.address[-1])
    ]
    if not ends[0] or ends[0].casefold() != ends[1].casefold():
        return []
    return [_field(journey.restaurant[1], labels.RESTAURANT_CITY_LABEL, ends[0].title())]


def _with_year(printed: str, top: Sequence[Line]) -> str:
    """ "Oct 17, 11:35 PM" as "17 Oct 2026, 11:35 PM", in the latest year in which it is not after
    the email; "" when the email's date cannot be read."""
    sent = next((m["sent"] for ln in top if (m := labels.SENDER.fullmatch(ln.text))), "")
    on = labels.SENT_ON.search(sent)
    if on is None:
        return ""
    day, month = on["day"] or on["us_day"], on["month"] or on["us_month"]
    sent_year = int(on["year"] or on["us_year"])
    date, _, time = printed.partition(", ")
    order_month, _, order_day = date.partition(" ")
    for year in range(sent_year, sent_year - 5, -1):  # 29 February is there every fourth year
        try:
            # The email's clock may be in another time zone: a day later is not after it.
            latest = datetime.strptime(f"{day} {month} {sent_year}", "%d %b %Y") + timedelta(days=1)  # noqa: DTZ007
            ordered = datetime.strptime(f"{order_day} {order_month} {year}", "%d %b %Y")  # noqa: DTZ007
        except ValueError:
            continue
        if ordered <= latest:
            return f"{order_day} {order_month} {year}, {time.zfill(8)}"
    return ""


# --- The bill -------------------------------------------------------------------------------------


def _bill(lines: Sequence[Line]) -> list[Line] | None:
    """The bill from its header to one line with all that was paid (it can be split over two ways
    of paying); None when it does not say."""
    paid_at = [i for i, line in enumerate(lines) if labels.PAID_LINE.fullmatch(line.text)]
    if not paid_at:
        return None
    first = paid_at[0]
    if paid_at != list(range(first, first + len(paid_at))):
        return None
    amounts = [m["amount"] for i in paid_at if (m := labels.PAID_LINE.fullmatch(lines[i].text))]
    total = format_paise(sum(map(parse_money, amounts)))
    paid = lines[first]
    word = replace(paid.words[0], text=labels.TOTAL_LABEL)
    amount = replace(paid.words[-1], text=f"₹{total}")
    return [
        *(_without_distance(line) for line in lines[:first]),
        line_with_text(f"{word.text} {amount.text}", (word, amount)),
    ]


def _without_distance(line: Line) -> Line:
    """The line without "| 3.4 kms": the three words are taken out of its words too."""
    found = labels.DISTANCE.search(line.text)
    if found is None:
        return line
    at = next(i for i, word in enumerate(line.words) if word.text == "|")
    words = (*line.words[:at], *line.words[at + 3 :])
    return line_with_text(" ".join(word.text for word in words), words)
