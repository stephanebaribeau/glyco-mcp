""" Génère un fa ux fichier CSV de glucomètre, réaliste, pour les tests

Usage : 
    python scripts/generate_sample.py
    python scripts/generate_sample.py --days 60 --seed 7 --out data/samples/autres.csv

Les données sont INVENTÉES. Elles imitent une personne diabétique qui mesure sa glycémie environ 4 fois par jour,
avec quelques problèmes à découvrir :
- des pics après le souper plus élevés que les autres repas;
- quelques hypos et fin d'après-midi:
- une lecture LO et une lecture HI;
- quelques jours où des mesures sont oubliées.
"""

from __future__ import annotations
import argparse
import csv
import random
from datetime import  datetime, timedelta, timezone
from pathlib import Path

EST = timezone(timedelta(hours=-5))

DAILY_SCHEDULE = [
    (7, 15, "fasting", 6.8, 0.9),
    (14,0,"after_meal", 8.6, 1.5),
    (20,0,"after_meal", 11.2, 2.0),
    (22,30,"bedtime", 8.4, 1.4),
]

NOTES = ["", "", "", "", "", "pizza", "exercice", "stress au travail", "resto"]

def generate(days: int, seed: int) -> list[dict[str, str]]:
    rng = random.Random(seed)
    start = datetime(2026,11,1,tzinfo=EST)
    rows: list[dict[str,str]] = []

    for day in range(days):
        date = start + timedelta(days=day)
        for hour, minute, context, mean, sd in DAILY_SCHEDULE:
            if rng.random() < 0.08:
                continue
            ts = date.replace(hour=hour, minute=minute) + timedelta(minutes=rng.randint(-20,20))
            value = max(2.2, rng.gauss(mean,sd))
            rows.append(
                {
                    "timestamp": ts.isoformat(),
                    "value": f"{value:.1f}",
                    "unit": "mmol/L",
                    "context": context,
                    "note": rng.choice(NOTES),
                    }
            )

        if rng.random() < 0.25:
            ts = date.replace(hour=16,minute=rng.randint(0,59))
            rows.append(
                {
                    "timestamp": ts.isoformat(),
                    "value": f"{rng.uniform(2.8,3.8):.1f}",
                    "unit": "mmol/L",
                    "context": "before_meal",
                    "note": "tremblements",
                    }
            )

    rows.append(
        {
            "timestamp": (start + timedelta(days=9, hours=16, minutes=45)).isoformat(),
            "value": "LO",
            "unit": "mmol/L",
            "context": "before_meal",
            "note": "jus d'orange pris",
        }
    )

    rows.append(
        {
            "timestamp": (start + timedelta(days=17,hours=21,minutes=10)).isoformat(),
            "value": "HI",
            "unit": "mmol/L",
            "context": "after_meal",
            "note": "gâteau de fête",
        }
    )

    rows.sort(key=lambda r: r["timestamp"])
    return rows

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--days", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=Path("data/samples/fingerstick_sample.csv"))
    args = parser.parse_args()

    rows = generate(args.days, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(
            f, fieldnames=["timestamp", "value", "unit", "context", "note"])
        writer.writeheader()
        writer.writerows(rows)

    print(f"{len(rows)} lectures écrites dans {args.out}")


if __name__ == "__main__":
    main()