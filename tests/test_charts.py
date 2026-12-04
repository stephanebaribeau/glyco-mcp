""" Tests for the SVG charts. """
import re
from datetime import datetime, timedelta, timezone
from xml.etree import ElementTree
import pytest
from glyco_mcp.analysis.stats import summarize, Zone
from glyco_mcp.charts import (
    HEIGHT,
    TOP,
    ZONE_COLORS,
    _y,
    chart_by_hour,
    chart_over_time,
)
from glyco_mcp.models import GlucoseReading
from glyco_mcp.report import render_report

EST = timezone(timedelta(hours=-5))

def reading(day, hour, value):
    return GlucoseReading(datetime(2026,11,day,hour, tzinfo=EST), value)


@pytest.fixture
def readings():
    return [reading(1,7,6.0), reading(1,16,3.5), reading(2,20,12.0), reading(3,8,5.5)]

def count_dots(svg: str) -> int:
    return svg.count("class='dot'")


# Both charts
@pytest.mark.parametrize("chart", [chart_over_time, chart_by_hour])
def test_one_dot_per_reading(chart, readings):
    assert count_dots(chart(readings)) == len(readings)

@pytest.mark.parametrize("chart", [chart_over_time, chart_by_hour])
def test_svg_is_well_formed(chart, readings):
    ElementTree.fromstring(chart(readings))


@pytest.mark.parametrize("chart", [chart_over_time, chart_by_hour])
def test_dots_use_zone_colors(chart, readings):
    svg = chart(readings)
    assert ZONE_COLORS[Zone.LOW] in svg
    assert ZONE_COLORS[Zone.HIGH] in svg
    assert ZONE_COLORS[Zone.IN_RANGE] in svg

def test_value_above_axis_is_a_triangle_at_the_top():
    svg = chart_by_hour([GlucoseReading.above_range(datetime(2026,11,1,21, tzinfo=EST))])
    assert "<circle" not in svg
    assert "<path class='dot'" in svg


# Vertical scale
def test_y_scale():
    assert _y(20.0) == pytest.approx(TOP)
    assert _y(0.0) > _y(10.0) > _y(20.0)
    assert _y(33.3) == _y(20.0)
    assert _y(0.0) < HEIGHT


# Horizontal position
def test_by_hour_positions_follow_the_clock():
    svg = chart_by_hour([reading(1,6,6.0), reading(2,18,6.0)])
    xs = [float(x) for x in re.findall(r"<circle class='dot' cx='([\d.]+)'", svg)]
    assert xs[0] < xs[1]

def test_over_time_follows_the_calendar():
    svg = chart_over_time([reading(1,8,6.0), reading(5,8, 6.0)])
    xs = [float(x) for x in re.findall(r"<circle class='dot' cx='([\d.]+)'", svg)]
    assert xs[0] < xs[1]


def test_by_hour_overlays_days():
    """ the same time on two diffent days. """
    svg = chart_by_hour([reading(1, 8, 6.0), reading(5, 8, 9.0)])
    xs = re.findall(r"<circle class='dot' cx='([\d.]+)'", svg)
    assert xs[0] == xs[1]



# Labels in both languages
def test_date_labels_follow_language():
    data = [reading(1, 8, 6.0), reading(9, 8, 6.0)]
    assert ">1/11<" in chart_over_time(data, "fr")  # day/month
    assert ">11/1<" in chart_over_time(data, "en")  # month/day

def test_hour_labels_follow_language(readings):
    assert ">12 h<" in chart_by_hour(readings, "fr")
    assert ">12:00<" in chart_by_hour(readings, "en")


# In the report
def test_report_includes_charts_only_with_readings(readings):
    s = summarize(readings)
    assert "<svg" not in render_report(s, [], "en")
    html = render_report(s, [], "en", readings=readings)
    assert html.count("<svg") == 2
    assert "Readings by time of day" in html