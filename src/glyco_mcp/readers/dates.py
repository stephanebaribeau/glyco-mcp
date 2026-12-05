""" Read the dates and times fround in glucose exports. """

from __future__ import annotations
from calendar import month_abbr
import re
from collections.abc import Iterable
from datetime import datetime
from enum import Enum

class DateOrder(Enum):
    YEAR_FIRST = "year_first"
    DAY_FIRST = "day_first"
    MONTH_FIRST = "month_first"


class AmbiguousDateOrderError(ValueError):
    """ The file does not say whather dates are day/month or month/day. """


_DATE_TIME = re.compile(
    r"""^\s*
    (?P<a>\d{1,4})[/.-](?P<b>\d{1,2})[/.-](?P<c>\d{1,4})   # the date, 3 parts
    (?:[\sT,]+
       (?P<hour>\d{1,2}):(?P<minute>\d{2})(?::(?P<second>\d{2}))?
       \s*(?P<ampm>[AaPp]\.?[Mm]\.?)?
    )?
    \s*$""",
    re.VERBOSE,
)

def _date_parts(raw: str) -> tule[str, str, str] | None:
    match = _DATE_TIME.match(raw)
    return (match["a"], match["b"], match["c"]) if match else None


def detect_date_order(raw_values: Iterable[str]) -> DateOrder | None:
    """ Look at every date of a file to find the order of day and month. """
    day_first = month_first = year_first = False
    example_df = example_mf = ""
    for raw in raw_values:
        parts = _date_parts(raw)
        if parts is None:
            continue
        a,b, _= parts
        if len(a) == 4:
            year_first = True
        elif int(a) > 12:
            day_first, example_df = True, example_df or raw
        elif int(b) > 12:
            month_first, example_mf = True, example_mf or raw
    if day_first and month_first:
        raise AmbiguousDateOrderError(f"Dates contradict each other: {example_df!r} is day/month but " f"{example_mf!r} is month/day."
        )
    if day_first:
        return DateOrder.DAY_FIRST
    if month_first:
        return DateOrder.MONTH_FIRST
    if year_first:
        return DateOrder.YEAR_FIRST
    return None


def needs_date_order(raw_values: Iterable[str]) ->bool:
    """ True if some dates are written as xx/xx/xxxx (order matters). """
    for raw in raw_values:
        parts = _date_parts(raw)
        if parts and len(parts[0]) != 4:
            return True
    return False


def parse_datetime(raw: str, order: DateOrder | None = None) -> datetime:
    """ Parse one date and time. The result may have no time zone. """
    text = raw.strip()
    if not text:
        raise ValueError("empty date")

    # 1. ISO 8601: 2026-11-01T07:15:00-05:00, 2026-11-01 07:15, ...Z
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{1,2}:\d{2}", text):
        iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
        return datetime.fromisoformat(iso)

    match = _DATE_TIME.match(text)
    if not match:
        raise ValueError(f"unreadable date: {raw!r}")
    if match["hour"] is None:
        raise ValueError(f"no time of day in {raw!r}")

    a,b,c = match["a"], match["b"], match["c"]
    if len(a) == 4:
        year, month,day = a,b,c
    elif order is DateOrder.DAY_FIRST:
        day, month, year = a,b,c
    elif order is DateOrder.MONTH_FIRST:
        month, day, year = a, b,c
    else:
        raise AmbiguousDateOrderError(f"cannot tell day from month in {raw!r} (date order unknown)")

    year_n = int(year)
    if len(year) == 2:
        year_n += 2000

    hour = int(match["hour"])
    ampm = (match["ampm"] or "").replace(".", "").lower()
    if ampm:
        if not 1 <= hour <= 12:
            raise ValueError(f"invalid hour with AM/PM: {raw!r}")
        hour = hour %12 + (12 if ampm == "pm" else 0)

    return datetime(year_n, int(month), int(day), hour, int(match["minute"]), int(match["second"] or 0),)


