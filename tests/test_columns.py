""" Tests for column recognition. """

from datetime import timedelta, timezone
import pytest
from glyco_mcp.models import MealContext
from glyco_mcp.readers.columns import (
    ColumnError,
    detect_columns,
    normalize,
    unit_in_header,
)
from glyco_mcp.readers.csv_reader import read_csv

EST = timezone(timedelta(hours=-5))

# Normalize a column name
@pytest.mark.parametrize(
    ("header", "expected"),
    [
        ("Glycémie (mmol/L)", "glycemie"),
        ("  Blood Glucose  ", "blood glucose"),
        ("blood_glucose", "blood glucose"),
        ("Date/Heure", "date heure"),
        ("Étiquette repas", "etiquette repas"),
        ("Glucose [mg/dL]", "glucose"),
    ],
)
def test_normalize(header, expected):
    assert normalize(header) == expected

# Unit written in a column name
@pytest.mark.parametrize(
    ("header", "unit"),
    [
        ("Glucose (mg/dL)", "mg/dL"),
        ("Glycémie (mmol/L)", "mmol/L"),
        ("BG mg/dl", "mg/dL"),
        ("Blood Glucose", None),
    ],
)
def test_unit_in_header(header, unit):
    assert unit_in_header(header) == unit


# Detecting columns
def test_standard_columns_still_work():
    cols = detect_columns(["timestamp", "value", "unit", "context", "note"])
    assert (cols.timestamp, cols.value, cols.unit) == ("timestamp", "value", "unit")

def test_french_export_with_separate_date_and_time():
    cols = detect_columns(["Date", "Heure", "Glycémie (mmol/L)", "Étiquette repas"])
    assert cols.date == "Date"
    assert cols.time == "Heure"
    assert cols.timestamp is None
    assert cols.value == "Glycémie (mmol/L)"
    assert cols.header_unit == "mmol/L"
    assert cols.context == "Étiquette repas"


def test_english_export():
    cols = detect_columns(["Date and Time", "Blood Glucose (mg/dL)", "Meal Tag", "Comments"])
    assert cols.timestamp == "Date and Time"
    assert cols.header_unit == "mg/dL"
    assert cols.note == "Comments"


def test_combined_timestamp_wins_over_separate_columns():
    cols = detect_columns(["Timestamp", "Date", "Time", "BG"])
    assert cols.timestamp == "Timestamp"
    assert cols.date is None and cols.time is None

def test_unrelated_columns_are_ignored():
    cols = detect_columns(["Timestamp", "Glucose", "Insulin", "Carbs", "Serial number"])
    assert cols.value == "Glucose"


def test_missing_glucose_column():
    with pytest.raises(ColumnError, match="No glucose column"):
        detect_columns(["Date", "Insulin"])

def test_error_lists_the_columns_found():
     with pytest.raises(ColumnError, match="Date, Insulin"):
        detect_columns(["Date", "Insuline"])

def test_missing_date_column():
    with pytest.raises(ColumnError, match="No date column"):
        detect_columns(["Glucose", "Notes"])


# Reading whole files
def write(tmp_path, content):
    path = tmp_path / "export.csv"
    path.write_text(content, encoding="utf-8")
    return path

def test_read_french_export(tmp_path):
    path = write(
        tmp_path,
        "Date;Heure;Glycémie (mmol/L);Étiquette repas\n"
        "2026-11-01;07:15;6,2;À jeun\n"
        "2026-11-01;18:30;8,4;Avant repas\n",
    )
    result = read_csv(path, default_tz=EST)
    assert result.ok, result.errors
    assert [r.value_mmol for r in result.readings] == [6.2, 8.4]
    assert result.readings[0].context is MealContext.FASTING
    assert result.readings[1].timestamp.hour == 18


def test_unit_from_header_is_applied(tmp_path):
    path = write(
        tmp_path,
        "Timestamp,Blood Glucose (mg/dL)\n2026-11-01T07:15:00-05:00,180\n",
    )
    assert read_csv(path).readings[0].value_mmol == pytest.approx(10.0)


def test_unit_column_wins_over_header(tmp_path):
    path = write(
        tmp_path,
        "Timestamp,Glucose (mg/dL),Unit\n2026-11-01T07:15:00-05:00,6.2,mmol/L\n",
    )
    assert read_csv(path).readings[0].value_mmol == pytest.approx(6.2)


def test_rows_with_glucose_are_counted_not_rejected(tmp_path):
    path = write(
        tmp_path,
        "Timestamp,Glucose,Insulin\n"
        "2026-11-01T07:15:00-05:00,6.2,\n"
        "2026-11-01T07:20:00-05:00,,4\n"  # insulin only
        "2026-11-01T12:00:00-05:00,,6\n",  # insulin only
    )
    result = read_csv(path)
    assert len(result.readings) == 1
    assert result.ok
    assert result.skipped_without_value == 2


@pytest.mark.parametrize(
    "tag",
    ["Before Meal", "pre-meal", "Avant le repas", "avant repas"],
)
def test_more_meal_tags(tmp_path, tag):
    path = write(
        tmp_path,
        f"Timestamp,Glucose,Meal\n2026-11-01T07:15:00-05:00,6.2,{tag}\n",
    )
    result = read_csv(path)
    assert result.ok, result.errors
    assert result.readings[0].context is MealContext.BEFORE_MEAL

