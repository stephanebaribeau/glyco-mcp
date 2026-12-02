""" Tests for the statistics module. """

import json
import statistics
from datetime import datetime, timedelta, timezone
import pytest

from glyco_mcp.analysis.stats import (
    Thresholds,
    TimeOfDay,
    Zone,
    classify,
    summarize,
)
from glyco_mcp.models import GlucoseReading, MealContext

EST = timezone(timedelta(hours=-5))

def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026,11,day,hour,minute,tzinfo=EST)

# Classify

@pytest.mark.parametrize(
    ("value", "zone"),
    [
        (2.9, Zone.VERY_LOW),
        (3.0, Zone.LOW),
        (3.9, Zone.LOW),
        (4.0, Zone.IN_RANGE),  # 4.0 is not below 4.0
        (10.0, Zone.IN_RANGE),  # 10.0 is not above 10.0
        (10.1, Zone.HIGH),
        (13.9, Zone.HIGH),
        (14.0, Zone.VERY_HIGH),
    ],
)

def test_classify_boundaries(value, zone):
    assert classify(value) is zone


def test_custom_thresholds():
    strict = Thresholds(very_low=3.0, low=4.0, high=7.8, very_high=13.9)
    assert classify(8.0, strict) is Zone.HIGH


def test_invalid_thresholds_rejected():
    with pytest.raises(ValueError):
        Thresholds(low=10.0, high=4.0)


# TimeOfDay

@pytest.mark.parametrize(
    ("hour", "expected"),
    [
        (0, TimeOfDay.NIGHT),
        (5, TimeOfDay.NIGHT),
        (6, TimeOfDay.MORNING),
        (11, TimeOfDay.MORNING),
        (12, TimeOfDay.AFTERNOON),
        (17, TimeOfDay.AFTERNOON),
        (18, TimeOfDay.EVENING),
        (23, TimeOfDay.EVENING),
    ],
)
def test_time_of_day(hour, expected):
    assert TimeOfDay.from_datetime(at(1, hour)) is expected

# Summarize

@pytest.fixture
def readings():
    """ Six readings over two days, one  in each interesting situations. """
    return [
        GlucoseReading(at(1, 7), 6.0, context=MealContext.FASTING),
        GlucoseReading(at(1, 14), 9.0, context=MealContext.AFTER_MEAL),
        GlucoseReading(at(1, 16), 3.5, context=MealContext.BEFORE_MEAL),
        GlucoseReading(at(1, 20), 12.0, context=MealContext.AFTER_MEAL),
        GlucoseReading(at(2, 7), 5.0, context=MealContext.FASTING),
        GlucoseReading.above_range(at(2, 21), context=MealContext.AFTER_MEAL),
    ]

def test_overview(readings):
    s = summarize(readings)
    values = [6.0, 9.0, 3.5, 12.0, 5.0, 33.3]
    assert s.count == 6
    assert s.days == 2
    assert s.readings_per_day == pytest.approx(3.0)
    assert s.mean == pytest.approx(sum(values) / 6)
    assert s.sd == pytest.approx(statistics.stdev(values))
    assert s.cv == pytest.approx(100 * statistics.stdev(values) / (sum(values) / 6))
    assert s.minimum == 3.5
    assert s.maximum == 33.3
    assert s.out_of_meter_range == 1


def test_zones(readings):
    s = summarize(readings)
    assert s.zones == {
        Zone.VERY_LOW: 0,
        Zone.LOW: 1,  # 3.5
        Zone.IN_RANGE: 3,  # 6.0, 9.0, 5.0
        Zone.HIGH: 1,  # 12.0
        Zone.VERY_HIGH: 1,  # HI
    }
    assert sum(s.zone_percentages().values()) == pytest.approx(100.0)
    assert s.zone_percentages()[Zone.IN_RANGE] == pytest.approx(50.0)


def test_by_context(readings):
    s = summarize(readings)
    fasting = s.by_context["fasting"]
    assert fasting.count == 2
    assert fasting.mean == pytest.approx(5.5)

    after = s.by_context["after_meal"]
    assert after.count == 3
    assert after.high_count == 2
    assert after.low_count == 0


def test_by_time_of_day(readings):
    s = summarize(readings)
    afternoon = s.by_time_of_day[TimeOfDay.AFTERNOON]
    assert afternoon.count == 2
    assert afternoon.low_count == 1
    evening = s.by_time_of_day[TimeOfDay.EVENING]
    assert evening.high_count == 2


def test_by_context_and_time(readings):
    s = summarize(readings)
    afternoon = s.by_context_and_time[("after_meal", TimeOfDay.AFTERNOON)]
    assert afternoon.count == 1
    assert afternoon.high_count == 0
    evening = s.by_context_and_time[("after_meal", TimeOfDay.EVENING)]
    assert evening.count == 2
    assert evening.high_count == 2


def test_cross_tab_adds_up(readings):
    s = summarize(readings)
    assert sum(g.count  for g in s.by_context_and_time.values()) == s.count


def test_order_does_not_matter(readings):
    assert summarize(readings) == summarize(list(reversed(readings)))


def test_single_reading_has_no_sd():
    s = summarize([GlucoseReading(at(1,7), 6.0)])
    assert s.sd is None
    assert s.cv is None
    assert s.days == 1


def test_empty_list_rejected():
    with pytest.raises(ValueError, match="empty"):
        summarize([])


def test_to_dict_is_json_serializable(readings):
    d = summarize(readings).to_dict()
    text = json.dumps(d)
    assert '"unit": "mmol/L"' in text
    assert d["zones"]["in_range"] == {"count": 3, "percent": 50.0}
    assert d["by_time_of_day"]["evening"]["high_count"] == 2
    cross = d["by_context_and_time_of_day"]
    assert cross["after_meal"]["evening"]["high_count"] == 2
    assert cross["after_meal"]["afternoon"]["count"] == 1
