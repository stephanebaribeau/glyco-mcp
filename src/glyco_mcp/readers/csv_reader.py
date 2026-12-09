"""Lecteur CSV générique pour les données de glucomètre.

Format attendu (une ligne d'en-tête, puis une lecture par ligne) :

    timestamp,value,unit,context,note
    2026-11-01T07:15:00-05:00,6.2,mmol/L,fasting,
    2026-11-01T12:40:00-05:00,HI,mmol/L,after_meal,gâteau de fête

- timestamp : format ISO 8601. Le fuseau est recommandé; sinon on utilise
  `default_tz`.
- value     : un nombre (6.2 ou 6,2), ou LO / HI.
- unit      : mmol/L ou mg/dL (optionnel, mmol/L par défaut).
- context   : fasting, before_meal, after_meal, bedtime (optionnel).
- note      : texte libre (optionnel).

Les séparateurs « , » et « ; » sont acceptés tous les deux (Excel en
français exporte souvent avec « ; »).
"""

from __future__ import annotations
import csv
from dataclasses import dataclass, field
from datetime import datetime, tzinfo
from pathlib import Path
from glyco_mcp.readers.dates import (
    AmbiguousDateOrderError,
    DateOrder,
    detect_date_order,
    needs_date_order,
    parse_datetime,
)
from glyco_mcp.models import (
    GlucoseReading,
    InvalidReadingError,
    MealContext,
    mgdl_to_mmol,
)
from glyco_mcp.readers.columns import ColumnError, ColumnMap, detect_columns

from typing import Literal
from glyco_mcp.readers.units import AmbiguousUnitError, infer_unit, normalize_unit

# Accepte quelques variantes couurantes pour les unités.
_UNITS_MMOL = {"", "mmol/l", "mmol", "mmoll"}
_UNITS_MGDL = {"mg/dl", "mgdl", "mg"}

LOCAL = "local"
TimeZoneChoice = tzinfo | Literal["local"] | None

# Accepte aussi des alias en français pour le context.
_CONTEXT_ALIASES = {
    "": MealContext.UNKNOWN,
    "unknown": MealContext.UNKNOWN,
    "fasting": MealContext.FASTING,
    "a_jeun": MealContext.FASTING,
    "à_jeun": MealContext.FASTING,
    "before_meal": MealContext.BEFORE_MEAL,
    "avant_repas": MealContext.BEFORE_MEAL,
    "after_meal": MealContext.AFTER_MEAL,
    "apres_repas": MealContext.AFTER_MEAL,
    "après_repas": MealContext.AFTER_MEAL,
    "bedtime": MealContext.BEDTIME,
    "coucher": MealContext.BEDTIME,
    "au_coucher": MealContext.BEDTIME,
    "pre_meal": MealContext.BEFORE_MEAL,
    "premeal": MealContext.BEFORE_MEAL,
    "avant_le_repas": MealContext.BEFORE_MEAL,
    "post_meal": MealContext.AFTER_MEAL,
    "postmeal": MealContext.AFTER_MEAL,
    "apres_le_repas": MealContext.AFTER_MEAL,
    "après_le_repas": MealContext.AFTER_MEAL,
}

@dataclass(frozen=True)
class RowError:
    """ Une ligne du fichier qui n'a pas pu être lue. """
    line_number: int
    message: str


@dataclass
class ReadResult:
    """ Résultat de lecture: les lectures valides et les erreurs. """
    readings: list[GlucoseReading] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)
    skipped_without_value: int = 0

    # Comment les dates ont été lues, pour le dire à la personne.
    date_order: DateOrder | None = None
    local_time_assumed: int = 0  # lectures sans fuseau, lues en heure locale
    unit: str | None = None
    unit_source: str | None = None

    @property
    def ok(self) -> bool:
        return not self.errors


class CsvFormatError(ValueError):
    """ Le fichier lui-même est inutilisable. """

# Fonctions de parsing

def parse_timestamp(raw: str, default_tz: TimeZoneChoice, order: DateOrder | None = None) -> datetime:
    raw = raw.strip()
    if not raw:
        raise InvalidReadingError("timestamp vide")
    try:
        ts = parse_datetime(raw, order)
    except ValueError as e:
        raise InvalidReadingError(f"timestamp illisible : {raw!r} ({e})") from None
    if ts.tzinfo is None:
        if default_tz is None:
            raise InvalidReadingError(f"timestamp sans fuseau horaire : {raw!r}"  "(passe default_tz au lecteur pour en imposer un)")
        if default_tz == LOCAL:
            ts = ts.astimezone()
        else:
            ts = ts.replace(tzinfo=default_tz)
    return ts


def parse_context(raw: str) -> MealContext:
    key = raw.strip().lower().replace(" ", "_").replace("-", "_")
    try:
        return _CONTEXT_ALIASES[key]
    except KeyError:
        raise InvalidReadingError(f"contexte inconnu : {raw!r}") from None


def parse_reading(row: dict[str, str], default_tz: TimeZoneChoice, order: DateOrder | None = None,) -> GlucoseReading:
    """ Transforme une ligne du CSV en GlucoseReading. """
    timestamp = parse_timestamp(row.get("timestamp") or "", default_tz, order)
    context= parse_context(row.get("context") or "")
    note = (row.get("note") or "").strip() or None
    unit = (row.get("unit") or "").strip().lower()
    raw_value = (row.get("value") or "").strip()

    common = {"context": context, "note": note}

    # Cas spéciaux : l'appareil a affiché LO ou HI.
    if raw_value.upper() == "LO":
        return GlucoseReading.below_range(timestamp, **common)
    if raw_value.upper() == "HI":
        return GlucoseReading.above_range(timestamp, **common)

    # Valeur numérique : accepte la virgule décimale (6,2)
    try:
        value = float(raw_value.replace(",", "."))
    except ValueError:
        raise InvalidReadingError(f"valeur illisible : {raw_value!r}") from None

    if unit in _UNITS_MGDL:
        value = mgdl_to_mmol(value)
    elif unit not in _UNITS_MMOL:
        raise InvalidReadingError(f"unité inconnue : {unit!r}")

    return GlucoseReading(timestamp, value, **common)


# Point d'entrée
def _decide_unit(rows: list[tuple[int, dict[str, str]]], columns: ColumnMap, given: str | None, file_name: str, ) -> tuple[str | None, str | None]:
    """ Fill in the unit of rows that have none. Returns (unit, source). """
    blanks = [standard for _, standard in rows if not standard["unit"]]
    if not blanks:
        if columns.unit:
            return None, "column"
        return columns.header_unit, "header"

    if given is not None:
        try:
            chosen, source = normalize_unit(given), "given"
        except ValueError as e:
            raise CsvFormatError(f"{file_name} : {e}") from None
    else:
        try:
            chosen, source = infer_unit(s["value"] for s in blanks), "inferred"
        except AmbiguousUnitError as e:
            raise CsvFormatError(f"{file_name} : unknown unit: {e} " "Specify the unit (mmol/L or mg/dL).") from None
        if chosen is None:
            return None, None

    for standard in blanks:
        standard["unit"] = chosen
    return chosen, source



def _has_time_zone(raw: str, order: DateOrder | None) -> bool:
    try:
        return parse_datetime(raw, order).tzinfo is not None
    except ValueError:
        return False

def _detect_delimiter(header_line: str) -> str:
    return ";" if header_line.count(";") > header_line.count(",") else ","


def read_csv(path: str | Path, default_tz: TimeZoneChoice = None, date_order: DateOrder | None = None, unit: str | None = None,) -> ReadResult:
    """ Lit un fichier CSV de glucomètre.

    Retourne toutes les lectures valides, triées par date, ainsi que la liste
    des lignes rejetées avec la raison.
    """
    path = Path(path)
    # utf-8-sig : enlève le « BOM » invisible qu'Excel ajoute au début.
    with path.open(encoding="utf-8-sig", newline="") as f:
        header_line = f.readline()
        if not header_line.strip():
            raise CsvFormatError(f"{path.name} est vide.")
        f.seek(0)

        reader = csv.DictReader(f, delimiter=_detect_delimiter(header_line))
        reader.fieldnames = [name.strip() for name in reader.fieldnames or []]

        # Reconnaît les colonnes, peu importe leur nom (voir columns.py).
        try:
            columns = detect_columns(reader.fieldnames)
        except ColumnError as e:
            raise CsvFormatError(f"{path.name} : {e}") from None

        # 1re passe : toutes les lignes en format standard.
        rows: list[tuple[int, dict[str, str]]] = []
        skipped = 0

        for row in reader:
            line = reader.line_num
            if not any((v or "").strip() for v in row.values()):
                continue  # ignore les lignes vides
            # Une ligne standard, avec les noms que parse_reading connaît.
            standard = {
                "timestamp": columns.raw_timestamp(row),
                "value": columns.get(row, "value"),
                "unit": columns.get(row, "unit") or (columns.header_unit or ""),
                "context": columns.get(row, "context"),
                "note": columns.get(row, "note"),
            }
            if not standard["value"]:
                skipped += 1
                continue
            rows.append((reader.line_num, standard))
    
    unit_used, unit_source = _decide_unit(rows, columns, unit, path.name)

    raw_dates = [standard["timestamp"] for _, standard in rows]
    if date_order is None:
        try:
            date_order = detect_date_order(raw_dates)
        except AmbiguousDateOrderError as e:
            raise CsvFormatError(f"{path.name} : {e}") from None
        if date_order is None and needs_date_order(raw_dates):
            example = next(d for d in raw_dates if needs_date_order([d]))
            raise CsvFormatError(
                f"{path.name} : ambiguous dates such as {example!r}: day/month or "
                "month/day? Specify the date order (day_first or month_first)."
            )
    result = ReadResult(skipped_without_value=skipped, date_order=date_order, unit=unit_used,
        unit_source=unit_source,)
    for line, standard in rows:
        try:
            reading = parse_reading(standard, default_tz, date_order)
        except InvalidReadingError as e:
            result.errors.append(RowError(line, str(e)))
            continue
        result.readings.append(reading)
        if default_tz == LOCAL and not _has_time_zone(standard["timestamp"], date_order):
            result.local_time_assumed += 1

    result.readings.sort(key=lambda r: r.timestamp)
    return result

