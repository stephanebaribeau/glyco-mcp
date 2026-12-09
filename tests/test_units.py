"""Tests for finding the unit when it is written nowhere."""

from datetime import timezone

import pytest

from glyco_mcp.readers.csv_reader import CsvFormatError, read_csv
from glyco_mcp.readers.units import (
    MGDL,
    MMOL,
    AmbiguousUnitError,
    infer_unit,
    normalize_unit,
)

# Inferring from values


def test_typical_mmol_values():
    assert infer_unit(["5.8", "7,2", "11.4", "3.6"]) == MMOL


def test_typical_mgdl_values():
    assert infer_unit(["104", "130", "205", "65"]) == MGDL


def test_hyper_in_overlap_zone_is_fine_if_others_are_clear():
    # 28.0 alone could be either, but 5.8 says mmol/L
    assert infer_unit(["5.8", "28.0"]) == MMOL


def test_hypo_in_overlap_zone_is_fine_if_others_are_clear():
    # 25 alone could be either, but 120 says mg/dL
    assert infer_unit(["120", "25"]) == MGDL


def test_lo_and_hi_say_nothing():
    assert infer_unit(["LO", "HI", "5.8"]) == MMOL
    assert infer_unit(["LO", "HI"]) is None


def test_mix_is_refused_with_examples():
    with pytest.raises(AmbiguousUnitError, match="5.8 and 62"):
        infer_unit(["5.8", "62", "7.1"])  # 62: a typo for 6.2?


def test_only_overlap_values_are_refused():
    with pytest.raises(AmbiguousUnitError, match="between 20 and 35"):
        infer_unit(["22", "31", "27"])


# Boundaries 


@pytest.mark.parametrize(
    ("value", "unit"),
    [("19.9", MMOL), ("35.1", MGDL)],
)
def test_boundaries_clear(value, unit):
    assert infer_unit([value]) == unit


@pytest.mark.parametrize("value", ["20", "35"])
def test_boundaries_ambiguous(value):
    with pytest.raises(AmbiguousUnitError):
        infer_unit([value])


# Normalizing a unit given by the person


@pytest.mark.parametrize(
    ("raw", "unit"),
    [("mmol/L", MMOL), ("MMOL", MMOL), ("mg/dl", MGDL), ("MGDL", MGDL)],
)
def test_normalize_unit(raw, unit):
    assert normalize_unit(raw) == unit


def test_normalize_unit_refuses_nonsense():
    with pytest.raises(ValueError):
        normalize_unit("kg")


# Whole files


def write(tmp_path, content):
    path = tmp_path / "export.csv"
    path.write_text(content, encoding="utf-8")
    return path


MGDL_FILE = "Timestamp,Blood Glucose\n2026-11-01 07:15,104\n2026-11-01 20:00,180\n"
AMBIGUOUS_FILE = "Timestamp,Glucose\n2026-11-01 07:15,22\n2026-11-01 20:00,30\n"


def test_mgdl_file_without_unit_is_converted(tmp_path):
    result = read_csv(write(tmp_path, MGDL_FILE), default_tz=timezone.utc)
    assert result.ok, result.errors
    assert result.readings[1].value_mmol == pytest.approx(10.0)
    assert (result.unit, result.unit_source) == (MGDL, "inferred")


def test_mmol_file_without_unit(tmp_path):
    path = write(tmp_path, "Timestamp,Glucose\n2026-11-01 07:15,5.8\n")
    result = read_csv(path, default_tz=timezone.utc)
    assert (result.unit, result.unit_source) == (MMOL, "inferred")


def test_ambiguous_file_is_refused(tmp_path):
    with pytest.raises(CsvFormatError, match="unknown unit"):
        read_csv(write(tmp_path, AMBIGUOUS_FILE), default_tz=timezone.utc)


def test_ambiguous_file_read_with_given_unit(tmp_path):
    path = write(tmp_path, AMBIGUOUS_FILE)
    as_mmol = read_csv(path, default_tz=timezone.utc, unit="mmol/L")
    as_mgdl = read_csv(path, default_tz=timezone.utc, unit="mg/dL")
    assert as_mmol.readings[0].value_mmol == pytest.approx(22.0)
    assert as_mgdl.readings[0].value_mmol == pytest.approx(22 / 18)
    assert as_mmol.unit_source == "given"


def test_unit_column_is_never_overridden_by_guess(tmp_path):
    path = write(
        tmp_path,
        "Timestamp,Glucose,Unit\n2026-11-01 07:15,104,mg/dL\n2026-11-01 08:00,5.8,mmol/L\n",
    )
    result = read_csv(path, default_tz=timezone.utc)
    assert result.ok, result.errors
    assert result.unit_source == "column"


def test_header_unit_is_reported(tmp_path):
    path = write(tmp_path, "Timestamp,Glucose (mg/dL)\n2026-11-01 07:15,104\n")
    result = read_csv(path, default_tz=timezone.utc)
    assert (result.unit, result.unit_source) == (MGDL, "header")


def test_bad_given_unit_is_refused(tmp_path):
    with pytest.raises(CsvFormatError, match="unknown unit"):
        read_csv(write(tmp_path, AMBIGUOUS_FILE), default_tz=timezone.utc, unit="kg")