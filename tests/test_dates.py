""" Tests for reading dates: formats, day/month order, local time. """

from datetime import datetime, timedelta, timezone
from unittest import expectedFailure
import pytest
from glyco_mcp.readers.csv_reader import LOCAL, CsvFormatError, read_csv
from glyco_mcp.readers.dates import (
    AmbiguousDateOrderError,
    DateOrder,
    detect_date_order,
    needs_date_order,
    parse_datetime,
)

DF, MF = DateOrder.DAY_FIRST, DateOrder.MONTH_FIRST

# Détecting day/month order from the whole file
def test_day_over_12_means_day_first():
    assert detect_date_order(["01/11/2026 07:00", "25/11/2026 07:00"]) is DF

def test_second_part_over_12_means_month_first():
    assert detect_date_order(["11/01/2026 07:00", "11/25/2026 07:00"]) is MF

def test_iso_dates_are_year_first():
    assert detect_date_order(["2026-11-01 07:00", "2026/11/25 07:00"]) is DateOrder.YEAR_FIRST

def test_cannot_tell_returns_none():
    """ All days are 12 or less: 03/04 could be March 4 or April 3. """
    assert detect_date_order(["03/04/2026 07:00", "05/06/2026 07:00"]) is None

def test_contradicting_dates_raise():
    with pytest.raises(AmbiguousDateOrderError, match="contradict"):
        detect_date_order(["25/11/2026 07:00", "11/25/2026 07:00"])


def test_needs_date_order():
    assert needs_date_order(["03/04/2026 07:00"])
    assert not needs_date_order(["2026-04/03 07:00", "2026-04-03T07:00:00-05:00"])


# Parsing one date and time
@pytest.mark.parametrize(
    ("raw", "order", "expected"),
    [
        ("01/11/2026 07:15", DF, datetime(2026, 11, 1, 7, 15)),
        ("01/11/2026 07:15", MF, datetime(2026, 1, 11, 7, 15)),
        ("01.11.2026 07:15:30", DF, datetime(2026, 11, 1, 7, 15, 30)),
        ("01-11-26 07:15", DF, datetime(2026, 11, 1, 7, 15)),  # 2-digit year
        ("2026/11/01 07:15", None, datetime(2026, 11, 1, 7, 15)),  # year first
        ("2026-11-01 07:15", None, datetime(2026, 11, 1, 7, 15)),  # ISO
        ("11/25/2026 7:15 PM", MF, datetime(2026, 11, 25, 19, 15)),
        ("11/25/2026 12:05 AM", MF, datetime(2026, 11, 25, 0, 5)),  # midnight
        ("11/25/2026 12:30 PM", MF, datetime(2026, 11, 25, 12, 30)),  # noon
        ("11/25/2026 7:15 p.m.", MF, datetime(2026, 11, 25, 19, 15)),
    ],
)
def test_parse_formats(raw, order, expected):
    assert parse_datetime(raw, order) == expected

def test_iso_with_time_zone():
    ts = parse_datetime("2026-11-01T07:15:00-05:00")
    assert ts.utcoffset() == timedelta(hours=-5)


def test_iso_with_z_means_utc():
    assert parse_datetime("2026-11-01T12:15:00Z").utcoffset() == timedelta(0)


def test_ambiguous_date_without_order_is_refused():
    with pytest.raises(AmbiguousDateOrderError):
        parse_datetime("01/11/2026 07:15", None)


@pytest.mark.parametrize(
    "raw",
    ["", "hier soir", "01/11/2026", "2026-13-01 07:15", "32/11/2026 07:15", "11/25/2026 13:00 PM"],
)
def test_bad_dates_are_refused(raw):
    with pytest.raises(ValueError):
        parse_datetime(raw, DF)


# Whole files
def write(tmp_path, content):
    path = tmp_path / "export.csv"
    path.write_text(content, encoding="utf-8")
    return path

def test_french_file_day_first_detected(tmp_path):
    path = write(tmp_path, "Date;Heure;Glycémie\n01/11/2026;07:15;6,2\n25/11/2026;07:15;6,8\n",)
    result = read_csv(path, default_tz=timezone.utc)
    assert result.ok, result.errors
    assert result.date_order is DF
    assert result.readings[0].timestamp.month == 11

def test_ambiguous_file_is_refused(tmp_path):
    path = write(tmp_path, "Date;Heure;Glycémie\n01/11/2026;07:15;6,2\n03/11/2026;07:15;6,8\n")
    with pytest.raises(CsvFormatError, match="ambiguous"):
        read_csv(path, default_tz=timezone.utc)

def test_ambiguous_file_read_with_explicit_order(tmp_path):
    path = write(tmp_path, "Date;Heure;Glycémie\n01/11/2026;07:15;6,2\n03/11/2026;07:15;6,8\n")
    day_first = read_csv(path, default_tz=timezone.utc, date_order=DF)
    month_first = read_csv(path, default_tz=timezone.utc, date_order=MF)
    assert day_first.readings[0].timestamp.month == 11
    assert month_first.readings[0].timestamp.month == 1

def test_contradicting_file_is_refused(tmp_path):
    path = write(tmp_path, "Date;Heure;Glycémie\n25/11/2026;07:15;6,2\n11/26/2026;07:15;6,8\n")
    with pytest.raises(CsvFormatError, match="contradict"):
        read_csv(path, default_tz=timezone.utc)

def test_date_without_time_is_rejected(tmp_path):
    path = write(tmp_path, "Date;Glycémie\n2026-11-01;6,2\n")
    result = read_csv(path, default_tz=timezone.utc)
    assert not result.readings
    assert "no time of day" in result.errors[0].message



# Local time
def test_local_time_keeps_the_clock_time(tmp_path):
    """07:15 on the meter stays 07:15, with this computer's offset for that date."""
    path = write(tmp_path, "Timestamp,Glucose\n2026-11-01 07:15,6.2\n2026-07-01 07:15,6.4\n")
    result = read_csv(path, default_tz=LOCAL)
    assert result.ok, result.errors
    for r in result.readings:
        assert r.timestamp.tzinfo is not None
        assert (r.timestamp.hour, r.timestamp.minute) == (7, 15)
    assert result.local_time_assumed == 2

def test_times_with_zone_are_not_counted_as_local(tmp_path):
    path = write(tmp_path, "Timestamp,Glucose\n2026-11-01T07:15:00-05:00,6.2\n")
    result = read_csv(path, default_tz=LOCAL)
    assert result.local_time_assumed == 0
    assert result.readings[0].timestamp.utcoffset() == timedelta(hours=-5)
