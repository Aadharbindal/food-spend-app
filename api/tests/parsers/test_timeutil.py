import pytest

from app.parsers.timeutil import DatetimeFormat, Precision, parse_ist_datetime


def test_parse_ist_datetime_minute() -> None:
    dt, precision = parse_ist_datetime("05 Dec 2026, 09:41 PM")
    assert (dt.isoformat(), precision) == ("2026-12-05T21:41:00+05:30", Precision.MINUTE)


def test_parse_ist_datetime_date_only() -> None:
    dt, precision = parse_ist_datetime("05/12/2026")
    assert (dt.isoformat(), precision) == ("2026-12-05T00:00:00+05:30", Precision.DATE)


def test_parse_ist_datetime_strips_whitespace() -> None:
    dt, _ = parse_ist_datetime("  05/12/2026 ")
    assert dt.day == 5


def test_parse_ist_datetime_custom_formats() -> None:
    formats = (DatetimeFormat("%Y.%m.%d %H:%M", Precision.MINUTE),)
    dt, precision = parse_ist_datetime("2026.12.05 21:41", formats=formats)
    assert (dt.isoformat(), precision) == ("2026-12-05T21:41:00+05:30", Precision.MINUTE)


def test_parse_ist_datetime_custom_formats_replace_defaults() -> None:
    formats = (DatetimeFormat("%Y.%m.%d", Precision.DATE),)
    with pytest.raises(ValueError, match="no datetime format"):
        parse_ist_datetime("05/12/2026", formats=formats)


def test_parse_ist_datetime_rejects_unknown() -> None:
    with pytest.raises(ValueError, match="no datetime format"):
        parse_ist_datetime("yesterday")
