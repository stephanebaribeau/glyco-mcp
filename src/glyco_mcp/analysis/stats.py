from __future__ import annotations
import statistics
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from  enum import Enum
from typing import Any
from glyco_mcp.models import GlucoseReading

CV_STABILITY_TARGET = 36.0


@dataclass(frozen=True)
class Thresholds:
    """ Glucode zone limits, in mml/L. """
    very_low: float=3.0
    low: float=4.0
    high: float=10.0
    very_high: float=13.9


    def __post_init__(self) -> None:
        if not 0 < self.very_low < self.low < self.high < self.very_high:
            raise ValueError("Thresholds must satisfy 0 < very_low < low < high < very_high, " f"got {self}")

DEFAULT_THRESHOLDS = Thresholds()


class Zone(Enum):
    VERY_LOW = "very_low"
    LOW = "low"
    IN_RANGE = "in_range"
    HIGH = "high"
    VERY_HIGH = "very_high"


def classify(value_mmol: float, t: Thresholds = DEFAULT_THRESHOLDS) -> Zone:
    """ Put one value in its zone. Boundaries : low < 4.0, high > 10.0. """
    if value_mmol < t.very_low:      # if n° 1 : moins de 3,0 ?
        return Zone.VERY_LOW
    if value_mmol < t.low:           # if n° 2 : moins de 4,0 ?
        return Zone.LOW
    if value_mmol <= t.high:         # if n° 3 : 10,0 ou moins ?
        return Zone.IN_RANGE
    if value_mmol <= t.very_high:    # if n° 4 : 13,9 ou moins ?
        return Zone.HIGH
    return Zone.VERY_HIGH  


# Time of day
class TimeOfDay(Enum):
    NIGHT = "night"
    MORNING = "morning"
    AFTERNOON = "afternoon"
    EVENING = "evening"

    @classmethod
    def from_datetime(cls, ts: datetime) -> TimeOfDay:
        hour = ts.hour
        if hour < 6:
            return cls.NIGHT
        if hour < 12:
            return cls.MORNING
        if hour < 18:
            return cls.AFTERNOON
        return cls.EVENING


# Result types
@dataclass(frozen=True)
class GroupStats:
    """ Statistics for a subset of readings (ont context, one time of day...). """
    count: int
    mean: float
    minimum: float
    maximum: float
    low_count: int
    high_count: int



@dataclass(frozen=True)
class Summary:
    """ Everything the assistant needs to describe a period of readings. """
    start: datetime
    end: datetime
    days: int
    count: int
    readings_per_day: float
    mean: float
    sd: float | None
    cv: float |None
    minimum: float
    maximum: float
    out_of_meter_range: int
    zones: dict[Zone, int]
    by_context: dict[str, GroupStats]
    by_context_and_time: dict[tuple[str, TimeOfDay], GroupStats]
    by_time_of_day: dict[TimeOfDay, GroupStats]
    thresholds: Thresholds = field(default=DEFAULT_THRESHOLDS)

    def zone_percentages(self) -> dict[Zone, float]:
        return {z: 100 * n / self.count for z, n in self.zones.items()}

    def to_dict(self) -> dict[str, Any]:
        """ JSON-friendly version. """
        def r(x: float | None) -> float | None:
            return None if x is None else round(x, 1)

        def group(g: GroupStats) -> dict[str, Any]:
            return {
                "count": g.count,
                "mean": r(g.mean),
                "min": r(g.minimum),
                "max": r(g.maximum),
                "low_count": g.low_count,
                "high_count": g.high_count,
            }

        return {
            "unit": "mmol/L",
            "period": {
                "start": self.start.isoformat(),
                "end": self.end.isoformat(),
                "days": self.days,
            },
            "count": self.count,
            "readings_per_day": r(self.readings_per_day),
            "mean": r(self.mean),
            "sd": r(self.sd),
            "cv_percent": r(self.cv),
            "cv_stability_target_percent": CV_STABILITY_TARGET,
            "min": r(self.minimum),
            "max": r(self.maximum),
            "out_of_meter_range": self.out_of_meter_range,
            "thresholds": {
                "very_low": self.thresholds.very_low,
                "low": self.thresholds.low,
                "high": self.thresholds.high,
                "very_high": self.thresholds.very_high,
            },
            "zones": {
                z.value: {"count": self.zones[z], "percent": r(p)}
                for z, p in self.zone_percentages().items()
            },
            "by_context": {k: group(g) for k, g in self.by_context.items()},
            "by_context_and_time_of_day": self._cross_tab_dict(group),
            "by_time_of_day": {k.value: group(g) for k, g in self.by_time_of_day.items()},
        }

    def _cross_tab_dict(self, group: Callable[[GroupStats], Any]) -> dict[str, Any]:
        nested: dict[str, dict[str, Any]] = {}
        for (context, tod), g in sorted(
            self.by_context_and_time.items(), key=lambda kv: (kv[0][0], kv[0][1].value)
        ):
            nested.setdefault(context, {})[tod.value] = group(g)
        return nested


# Computation

def _group_stats(values: Sequence[float], t: Thresholds) -> GroupStats:
    return GroupStats(
        count=len(values),
        mean=statistics.fmean(values),
        minimum=min(values),
        maximum=max(values),
        low_count=sum(1 for v in values if v < t.low),
        high_count=sum(1 for v in values if v > t.high),
    )

def _group_by(
    readings: Sequence[GlucoseReading],
    key: Callable[[GlucoseReading], Any],
    t: Thresholds,
) -> dict[Any, GroupStats]:
    groups:  dict[Any, list[float]] = {}
    for reading in readings:
        groups.setdefault(key(reading), []).append(reading.value_mmol)
    return {k: _group_stats(v,t) for k, v in groups.items()}

def summarize(readings: Sequence[GlucoseReading], thresholds: Thresholds = DEFAULT_THRESHOLDS) -> Summary:
    """ Compute descriptive statistics for a list of readings. """
    if not readings:
        raise ValueError("Cannot summarize an empty list of readings.")

    ordered = sorted(readings, key=lambda r: r.timestamp)
    values = [r.value_mmol for r in ordered]
    start, end = ordered[0].timestamp, ordered[-1].timestamp
    days = (end.date() - start.date()).days + 1

    mean = statistics.fmean(values)
    sd = statistics.stdev(values) if len(values) >= 2 else None
    cv = 100 * sd / mean if sd is not None else None

    zones = dict.fromkeys(Zone, 0)
    for v in values:
        zones[classify(v, thresholds)] += 1

    return Summary(
        start=start,
        end=end,
        days=days,
        count=len(values),
        readings_per_day=len(values) / days,
        mean=mean,
        sd=sd,
        cv=cv,
        minimum=min(values),
        maximum=max(values),
        out_of_meter_range=sum(1 for r in ordered if r.is_out_of_meter_range),
        zones=zones,
        by_context=_group_by(ordered, lambda r: r.context.value, thresholds),
        by_time_of_day=_group_by(ordered, lambda r: TimeOfDay.from_datetime(r.timestamp), thresholds),
        by_context_and_time=_group_by(
            ordered,
            lambda r: (r.context.value, TimeOfDay.from_datetime(r.timestamp)),
            thresholds,
        ),
        thresholds=thresholds,
    )
    

