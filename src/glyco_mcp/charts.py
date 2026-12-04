""" Small SVG charts for the printable report. No dependencies: SVG is text. 

Two charts:
- readings over time (one dot per reading, day after day);
- readings by time of day (every day overlaid on a single 24-hour day),
  which makes time-of-day patterns easy to see.

The target range is shaded in the background, and each dot takes the color
of its zone. Values above Y_MAX are drawn as triangles at the top edge, so a
single HI reading does not squash the whole chart.
"""

from __future__ import annotations
from collections.abc import Callable, Sequence
from datetime import timedelta
from glyco_mcp.analysis.stats import DEFAULT_THRESHOLDS, Thresholds, Zone, classify
from glyco_mcp.models import GlucoseReading

WIDTH, HEIGHT = 340, 130
LEFT, RIGHT, TOP, BOTTOM = 26, 14, 6, 18
Y_MAX = 20.0
Y_TICKS = (0,5,10,15,20)

ZONE_COLORS = {
    Zone.VERY_LOW: "#8e1b1b",
    Zone.LOW: "#d64545",
    Zone.IN_RANGE: "#3c9a5f",
    Zone.HIGH: "#e8a33d",
    Zone.VERY_HIGH: "#b8661a",
}

TITLES = {
    "fr": {
        "time": "Lectures dans le temps",
        "hour": "Lectures selon l'heure (tous les jours superposés)",
        "hour_axis": "heure",
    },
    "en": {
        "time": "Readings over time",
        "hour": "Readings by time of day (all days overlaid)",
        "hour_axis": "hour",
    },
}

def _y(value: float) -> float:
    """ mmol/L -> vertical position. """
    plot_h = HEIGHT - TOP - BOTTOM
    return TOP + plot_h * (1-min(value, Y_MAX) / Y_MAX)

def _x_scale(lo: float, hi: float) -> Callable[[float], float]:
    plot_w = WIDTH - LEFT - RIGHT
    span = (hi - lo) or 1.0
    return lambda v: LEFT + plot_w * (v - lo) / span

def _frame(t: Thresholds, x_ticks: list[tuple[float, str]], x: Callable[[float], float]) -> str:
    """ Target bank, dashed very low / very high lines, axes and labels. """
    parts = [
        # target range shaded in green.
        f"<rect x='{LEFT}' y='{_y(t.high):.1f}' width='{WIDTH - LEFT - RIGHT}' "
        f"height='{_y(t.low) - _y(t.high):.1f}' fill='#3c9a5f' fill-opacity='0.12'/>",
    ]
    for limit in (t.very_low, t.very_high):
        parts.append(f"<line x1='{LEFT}' x2='{WIDTH - RIGHT}' y1='{_y(limit):.1f}' y2='{_y(limit):.1f}' "
            "stroke='#b42318' stroke-width='0.6' stroke-dasharray='3 2' stroke-opacity='0.6'/>"
        )
    for tick in Y_TICKS:
        y = _y(tick)
        parts.append(
            f"<line x1='{LEFT}' x2='{WIDTH - RIGHT}' y1='{y:.1f}' y2='{y:.1f}' "
            "stroke='#e5e5ea' stroke-width='0.5'/>"
            f"<text x='{LEFT - 4}' y='{y + 3:.1f}' text-anchor='end'>{tick}</text>"
        )
    for value, label in x_ticks:
        parts.append(
            f"<text x='{x(value):.1f}' y='{HEIGHT - 6}' text-anchor='middle'>{label}</text>"
        )
    return "".join(parts)


def _dots(points: list[tuple[float, float]], t: Thresholds, x: Callable[[float], float]) -> str:
    """ One circle per reading; a triangle at the top edge if above Y_MAX. """
    parts = []
    for xv, value in points:
        color = ZONE_COLORS[classify(value, t)]
        cx = x(xv)
        if value > Y_MAX:
            top = TOP + 1
            parts.append(
                f"<path class='dot' d='M{cx - 3:.1f},{top + 5:.1f} L{cx + 3:.1f},{top + 5:.1f} "
                f"L{cx:.1f},{top:.1f} Z' fill='{color}'/>"
            )
        else:
            parts.append(
                f"<circle class='dot' cx='{cx:.1f}' cy='{_y(value):.1f}' r='2.2' "
                f"fill='{color}' fill-opacity='0.85'/>"
            )
    return "".join(parts)


def _svg(title: str, body: str) -> str:
    return (
        f"<svg class='chart' viewBox='0 0 {WIDTH} {HEIGHT}' role='img' "
        "xmlns='http://www.w3.org/2000/svg' font-size='8' fill='#6e6e73'>"
        f"<title>{title}</title>{body}</svg>"
    )
            

def chart_over_time(
    readings: Sequence[GlucoseReading],
    lang: str = "en",
    t: Thresholds = DEFAULT_THRESHOLDS,) -> str:

    """ Every reading, day after day. """
    first_day = min(r.timestamp for r in readings).date()
    last_day = max(r.timestamp for r in readings).date()
    n_days = (last_day - first_day).days + 1

    def position(r: GlucoseReading) -> float:
        ts = r.timestamp
        return (ts.date() - first_day).days + (ts.hour + ts.minute / 60) / 24

    x = _x_scale(0, n_days)
    step = max(1, round(n_days / 5))
    ticks = []
    for offset in range(0, n_days, step):
        day = first_day + timedelta(days=offset)
        label = f"{day.day}/{day.month}" if lang == "fr" else f"{day.month}/{day.day}"
        ticks.append((offset + 0.5, label))

    points = [(position(r), r.value_mmol) for r in readings]
    return _svg(TITLES[lang]["time"], _frame(t, ticks, x) + _dots(points, t, x))

def chart_by_hour(readings: Sequence[GlucoseReading], lang: str="en", t: Thresholds = DEFAULT_THRESHOLDS,) -> str:
    """ Every day overlaid on one 24-hour day. """
    x = _x_scale(0,24)
    unit = " h" if lang == "fr" else ":00"
    ticks = [(h, f"{h}{unit}") for h in (0,6,12,18,24)]
    points = [
        (r.timestamp.hour + r.timestamp.minute / 60, r.value_mmol) for r in readings]
    return _svg(TITLES[lang]["hour"], _frame(t, ticks, x) + _dots(points, t, x))

