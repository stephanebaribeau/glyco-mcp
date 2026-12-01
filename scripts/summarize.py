""" Print a  readable summary of a glucose CSV file.
Usage:
    python scripts/summarize.py
    python scripts/summarize.py path/to/file.csv
"""

from __future__ import annotations
import sys
from pathlib import Path
from glyco_mcp.analysis.stats import CV_STABILITY_TARGET, TimeOfDay, Zone, summarize
from glyco_mcp.readers.csv_reader import read_csv

DEFAULT_FILE = Path("data/samples/fingerstick_sample.csv")

def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_FILE
    result = read_csv(path)

    if result.errors:
        print(f"⚠ {len(result.errors)} row(s) could not be read:")
        for e in result.errors:
            print(f"    line {e.line_number}: {e.message}")
            print()

    s = summarize(result.readings)

    print(f"Period: {s.start:%Y-%m-%d} -> {s.end:%Y-%m-%d} ({s.days} days)")
    print(f"Readings: {s.count} ({s.readings_per_day:.1f} per day)")
    if s.sd is None:
        print(f"Mean: {s.mean:.1f} mmol/L (SD/CV need at least 2 readings)")
    else:
        print(f"Mean:  {s.mean:.1f} mmol/L SD: {s.sd:.1f}  CV: {s.cv:.0f}% "   f"(target ≤ {CV_STABILITY_TARGET:.0f}%)")

    print(f"Min: {s.minimum:.1f}   Max: {s.maximum:.1f}  LO/HI: {s.out_of_meter_range}")

    print("\nZones:")
    for zone, pct in s.zone_percentages().items():
        bar = "█" * round(pct / 2)
        print(f"  {zone.value:<10} {s.zones[zone]:>4} {pct:5.1f}% {bar}")

    print("\nBy context:")
    for name, g in sorted(s.by_context.items()):
        print(f"  {name:<12} n={g.count:<4} mean={g.mean:5.1f}  "  f"lows={g.low_count:<3} highs={g.high_count}")

    print("\nBy time of day:")
    for tod in TimeOfDay:
        g = s.by_time_of_day.get(tod)
        if g:
            print(f"   {tod.value:<10} n={g.count:<4} mean={g.mean:5.1f}   "   f"lows={g.low_count:<3} highs={g.high_count}")

if __name__=="__main__":
    main()
