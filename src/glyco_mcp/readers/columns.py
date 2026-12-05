""" Recognize the columns of a glucose export whatever their names. """

from __future__ import annotations
import re
import unicodedata
from dataclasses import dataclass

# Accepted names, after normalization (lowercase, no accents, no punctuation, no unit in parentheses). Add new aliases here when a new export comes in.

ALIASES: dict[str, set[str]] = {
    "timestamp": {
        "timestamp", "time stamp", "datetime", "date time", "date and time",
        "date heure", "date et heure", "horodatage", "device timestamp",
    },
    "date": {"date", "jour", "day"},
    "time": {"time", "heure", "hour"},
    "value": {
        "value", "valeur", "glucose", "glucose value", "blood glucose",
        "blood glucose value", "blood sugar", "bg", "reading", "result",
        "resultat", "glycemie", "glycemie capillaire", "sugar",
    },
    "unit": {"unit", "units", "unite", "unites"},
    "context": {
        "context", "contexte", "meal", "meal tag", "meal context", "repas",
        "tag", "tags", "etiquette", "etiquette repas", "event",
    },
    "note": {"note", "notes", "comment", "comments", "commentaire", "commentaires"},
}


def normalize(header: str) -> str:
    """ Glycémie (mmol/L) -> glycemie. """
    text = unicodedata.normalize("NFKD", header)
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = re.sub(r"\(.*?\)|\[.*?\]", " ", text.lower())
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def unit_in_header(header: str) -> str | None:
    """ Glucose (mg/dL) -> mg/dL, no unit written -> None. """
    compact = header.lower().replace(" ", "")
    if "mg/dl" in compact or "mgdl" in compact:
        return "mg/dL"
    if "mmol" in compact:
        return "mmol/L"
    return None

class ColumnError(ValueError):
    """ The columns needed for a glucose reading could not be found. """

@dataclass(frozen=True)
class ColumnMap:
    """ Which column of the file holds each field (original column names). """
    value: str
    timestamp: str | None = None
    date: str | None = None
    time: str | None = None
    unit: str | None = None
    context: str | None = None
    note: str | None = None
    header_unit: str | None = None

    def raw_timestamp(self, row: dict[str, str]) -> str:
        """ The date and time of a row as one string, from one or two columns. """
        if self.timestamp:
            return (row.get(self.timestamp) or "").strip()
        date = (row.get(self.date or "") or "").strip()
        time = (row.get(self.time or "") or "").strip()
        return f"{date} {time}".strip()

    def get(self, row: dict[str, str], field: str) -> str:
        column = getattr(self, field)
        return (row.get(column) or "").strip() if column else ""

def detect_columns(headers: list[str]) -> ColumnMap:
    """ Find the columns for each field. Raises ColumnError if one is missing. """
    found: dict[str, str] = {}
    for header in headers:
        key = normalize(header)
        for field, names in ALIASES.items():
            if key in names and field not in found:
                found[field] = header
                break

    if "value" not in found:
        raise ColumnError(
            "No glucose column found. Columns in the file: "
            f"{', '.join(headers)}. Expected a name such as: "
            "value, glucose, blood glucose, glycémie, BG."
        )

    has_timestamp = "timestamp" in found
    has_date = "date" in found
    if not has_timestamp and not has_date:
        raise ColumnError(
            "No date column found. Columns in the file: "
            f"{', '.join(headers)}. Expected 'timestamp', or 'date' and 'time'."
        )

    return ColumnMap(
        value=found["value"],
        timestamp=found.get("timestamp"),
        date=None if has_timestamp else found.get("date"),
        time=None if has_timestamp else found.get("time"),
        unit=found.get("unit"),
        context=found.get("context"),
        note=found.get("note"),
        header_unit=unit_in_header(found["value"]),
    )