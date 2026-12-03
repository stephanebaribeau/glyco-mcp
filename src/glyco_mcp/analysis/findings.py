""" Points to discuss with the healthcare team, detected by fixed rules. """

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Any
from glyco_mcp.analysis.stats import CV_STABILITY_TARGET, Summary, Zone

TARGET_IN_RANGE_MIN = 70.0
TARGET_LOW_MAX = 4.0
TARGET_VERY_LOW_MAX = 1.0
TARGET_HIGH_MAX = 25.0
TARGET_VERY_HIGH_MAX = 5.0
CLUSTER_MIN_SHARE = 0.5
CLUSTER_MIN_COUNT = 3
MIN_READINGS_PER_DAY = 2.0

class Severity(Enum):
    ATTENTION = "attention"
    INFO = "info"


class FindingCode(Enum):
    VERY_LOW_READINGS = "very_low_readings"
    LOWS_ABOVE_TARGET = "lows_above_target"
    LOWS_CLUSTER = "lows_cluster"
    VERY_HIGH_ABOVE_TARGET = "very_high_above_target"
    HIGHS_ABOVE_TARGET = "highgs_above_target"
    HIGHS_CLUSTER = "highs_cluster"
    IN_RANGE_BELOW_TARGET = "in_range_below_target"
    HIGH_VARIABILITY = "high_variability"
    OUT_OF_METER_RANGE = "out_of_meter_range"
    FEW_READINGS = "few_readings"


@dataclass(frozen=True)
class Finding:
    code: FindingCode
    severity: Severity
    values: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code.value, "severity": self.severity.value, **self.values}


# Rules
def _pct(s: Summary, *zones: Zone) -> float:
    return 100 * sum(s.zones[z] for z in zones) / s.count


def _cluster(s: Summary, attr: str) -> dict[str, Any] |None:
    """ Find the context + time of day holding most of the lows (or highgs). """
    total = sum(getattr(g, attr) for g in s.by_context_and_time.values())
    if total == 0:
        return None
    (context, tod), group = max(s.by_context_and_time.items(), key=lambda kv: getattr(kv[1], attr))
    count = getattr(group, attr)
    if count >= CLUSTER_MIN_COUNT and count / total >= CLUSTER_MIN_SHARE:
        return {
            "count": count,
            "total": total,
            "context": context,
            "time_of_day": tod.value,
        }
    return None

def detect_findings(s: Summary) -> list[Finding]:
    """ Apply every rule to a summary. ATtention items come first. """
    found: list[Finding] = []
    attention, info = Severity.ATTENTION, Severity.INFO

    # Lows: The most urgent, so checked first.
    very_low = s.zones[Zone.VERY_LOW]
    if very_low > 0:
        found.append(
            Finding(
                FindingCode.VERY_LOW_READINGS,
                attention,
                {"count": very_low, "threshold": s.thresholds.very_low},
            )
        )

    low_pct = _pct(s, Zone.VERY_LOW, Zone.LOW)
    if low_pct > TARGET_LOW_MAX:
        found.append(
            Finding(
                FindingCode.LOWS_ABOVE_TARGET,
                attention,
                {"percent": round(low_pct, 1), "target": TARGET_LOW_MAX},
            )
        )

    if cluster := _cluster(s, "low_count"):
        found.append(Finding(FindingCode.LOWS_CLUSTER, attention, cluster))

    #high.
    very_high_pct = _pct(s, Zone.VERY_HIGH)
    if very_high_pct > TARGET_VERY_HIGH_MAX:
        found.append(
            Finding(
                FindingCode.VERY_HIGH_ABOVE_TARGET,
                attention,
                {"percent": round(very_high_pct, 1), "target": TARGET_VERY_HIGH_MAX},
            )
        )

    high_pct = _pct(s, Zone.HIGH, Zone.VERY_HIGH)
    if high_pct > TARGET_HIGH_MAX:
        found.append(
            Finding(
                FindingCode.HIGHS_ABOVE_TARGET,
                attention,
                {"percent": round(high_pct, 1), "target": TARGET_HIGH_MAX},
            )
        )

    if cluster := _cluster(s, "high_count"):
        found.append(Finding(FindingCode.HIGHS_CLUSTER, attention, cluster))

    # Overall picture.
    in_range_pct = _pct(s, Zone.IN_RANGE)
    if in_range_pct < TARGET_IN_RANGE_MIN:
        found.append(
            Finding(
                FindingCode.IN_RANGE_BELOW_TARGET,
                attention,
                {"percent": round(in_range_pct, 1), "target": TARGET_IN_RANGE_MIN},
            )
        )

    if s.cv is not None and s.cv > CV_STABILITY_TARGET:
        found.append(
            Finding(
                FindingCode.HIGH_VARIABILITY,
                attention,
                {"cv": round(s.cv, 1), "target": CV_STABILITY_TARGET},
            )
        )

    # Context for reading the report.
    if s.out_of_meter_range > 0:
        found.append(
            Finding(
                FindingCode.OUT_OF_METER_RANGE, info, {"count": s.out_of_meter_range}
            )
        )

    if s.readings_per_day < MIN_READINGS_PER_DAY:
        found.append(
            Finding(
                FindingCode.FEW_READINGS,
                info,
                {
                    "readings_per_day": round(s.readings_per_day, 1),
                    "minimum": MIN_READINGS_PER_DAY,
                },
            )
        )

    return found
