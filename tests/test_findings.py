""" Tests for the findings rules. """

from datetime import datetime, timedelta, timezone
from pathlib import Path
from glyco_mcp.analysis.findings import (FindingCode, Severity, detect_findings,)
from glyco_mcp.analysis.stats import summarize
from glyco_mcp.models import GlucoseReading, MealContext
from glyco_mcp.readers.csv_reader import read_csv
EST = timezone(timedelta(hours=-5))
FASTING, BEFORE, AFTER = (
    MealContext.FASTING,
    MealContext.BEFORE_MEAL,
    MealContext.AFTER_MEAL,
)

def reading(day, hour, value, context=MealContext.UNKNOWN):
    return GlucoseReading(datetime(2026,11,day,hour,tzinfo=EST), value, context=context)

def codes(readings):
    return [f.code for f in detect_findings(summarize(readings))]

def steady_days(days=10):
    """ Several good readings per day: should trigger nothing. """
    return [
        reading(d, h, v, c)
        for d in range(1, days + 1)
        for h, v, c in [(7, 6.0, FASTING), (13,7.5, AFTER), (19, 7.0, AFTER)]
    ]


# Nothing to report
def test_good_control_has_no_findings():
    assert codes(steady_days()) == []

# Lows
def test_single_very_low_reading_is_flagged():
    readings = steady_days() + [reading(5, 16, 2.6, BEFORE)]
    found = detect_findings(summarize(readings))
    very_low = [f for f in found if f.code is FindingCode.VERY_LOW_READINGS]
    assert very_low[0].values["count"] == 1
    assert very_low[0].severity is Severity.ATTENTION

def test_lows_above_target():
    # 30 good readings + 2 lows = 6.25% lows (> 4%)
    readings = steady_days() + [reading(3, 16, 3.5), reading(6, 16, 3.6)]
    assert FindingCode.LOWS_ABOVE_TARGET in codes(readings)


def test_lows_below_target_not_flagged():
    # 30 good readings + 1 low = 3.2% lows (<4%)
    readings = steady_days() + [reading(3, 16, 3.5)]
    assert FindingCode.LOWS_ABOVE_TARGET not in codes(readings)


def test_lows_cluster():
    readings = steady_days() + [reading(d, 16, 3.5, BEFORE)
                                for d in (2,4,5)]
    found = detect_findings(summarize(readings))
    cluster = next(f for f in found if f.code is FindingCode.LOWS_CLUSTER)
    assert cluster.values == {
        "count": 3,
        "total": 3,
        "context": "before_meal",
        "time_of_day": "afternoon",
    }


def test_lows_spread_out_are_not_a_cluster():
    # 4 lows in 4 different situations: no single cell holds half of them
    readings = steady_days() + [
        reading(2, 3, 3.5, FASTING),
        reading(3, 10, 3.5, BEFORE),
        reading(4,16,3.5,AFTER),
        reading(5,21,3.5,BEFORE),
    ]
    assert FindingCode.LOWS_CLUSTER not in codes(readings)


def test_too_few_lows_are_not_a_cluster():
    readings = steady_days() + [reading(d, 16, 3.5, BEFORE) for d in (2,4)]
    assert FindingCode.LOWS_CLUSTER not in codes(readings)


# Highs
def test_highs_above_target_and_cluster():
    # 30 good + 11 highs = 26.8% highs (> 25%), all after the evening meal
    readings = steady_days() + [reading(d, 20, 12.0, AFTER) for d in range(1, 12)]
    found = codes(readings)
    assert FindingCode.HIGHS_ABOVE_TARGET in found
    assert FindingCode.HIGHS_CLUSTER in found

def test_highs_exactly_at_target_not_flagged():
    # 30 good + 10 highs = exactly 25%. The rule is "more than 25%".
    readings = steady_days() + [reading(d, 20, 12.0, AFTER) for d in range(1, 11)]
    assert FindingCode.HIGHS_ABOVE_TARGET not in codes(readings)

def test_very_high_above_target():
    readings = steady_days() + [reading(d, 20, 15.0, AFTER) for d in (1, 2)]
    assert FindingCode.VERY_HIGH_ABOVE_TARGET in codes(readings)


# Overall
def test_in_range_below_target():
    readings = steady_days(2) + [reading(d, 20, 12.0) for d in (1,2,3)]
    assert FindingCode.IN_RANGE_BELOW_TARGET in codes(readings)


def test_high_variability():
    readings = [reading(d, 8, v) for d, v in [(1,4.0), (2, 12.0), (3, 4.5), (4, 13.0)]]
    assert FindingCode.HIGH_VARIABILITY in codes(readings)

def test_few_readings_is_info():
    readings = [reading(d, 8, 6.0) for d in (1,5,9)]
    found = detect_findings(summarize(readings))
    few = next(f for f in found if f.code is FindingCode.FEW_READINGS)
    assert few.severity is Severity.INFO


def test_out_of_meter_range_is_info():
    readings = steady_days() + [GlucoseReading.above_range(datetime(2026,11,3,21, tzinfo=EST))]
    found = detect_findings(summarize(readings))
    oor = next(f for f in found if f.code is FindingCode.OUT_OF_METER_RANGE)
    assert oor.severity is Severity.INFO
    assert oor.values["count"] == 1


def test_attention_items_come_before_info():
    readings = steady_days() + [reading(3,16,2.5,BEFORE), GlucoseReading.above_range(datetime(2026,11,3,21,tzinfo=EST)),]
    severities = [f.severity for f in detect_findings(summarize(readings))]
    assert severities == sorted(severities, key=lambda s: s is Severity.INFO)

def test_to_dict():
    readings = steady_days() + [reading(5,16,2.6, BEFORE)]
    d = detect_findings(summarize(readings))[0].to_dict()
    assert d == {"code": "very_low_readings", "severity": "attention", "count": 1, "threshold": 3.0 }


# The sample file : the rules must find the hidden patterns

def test_sample_file_findings(tmp_path):
    import csv
    import sys

    sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
    from generate_sample import generate

    rows = generate(days=30, seed=42)
    path = tmp_path / "sample.csv"
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames = list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    found = {f.code: f for f in detect_findings(summarize(read_csv(path).readings))}

    # Hidden pattern 1: all the lows, before a meal, in the afternoon
    lows = found[FindingCode.LOWS_CLUSTER].values
    assert (lows["context"], lows["time_of_day"]) == ("before_meal", "afternoon")
    assert lows["count"] == lows["total"]

    # Hidden pattern 2: most highs after the evening meal
    highs = found[FindingCode.HIGHS_CLUSTER].values
    assert (highs["context"], highs["time_of_day"]) == ("after_meal", "evening")

    #Hidden pattern 3: variability above target
    assert FindingCode.HIGH_VARIABILITY in found
