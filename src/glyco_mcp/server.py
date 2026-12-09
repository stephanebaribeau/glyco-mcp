""" MCP server: exposes glucose analysis to AI assistants like Claude. """
from __future__ import annotations
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from dataclasses import dataclass
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from glyco_mcp.analysis.findings import detect_findings
from glyco_mcp.analysis.stats import (DEFAULT_THRESHOLDS, Summary, Thresholds, summarize,)
from glyco_mcp.analysis.stats import DEFAULT_THRESHOLDS, Thresholds, summarize
from glyco_mcp.readers.csv_reader import CsvFormatError, RowError, read_csv, LOCAL
from glyco_mcp.report import LANGUAGES, render_report
from glyco_mcp.models import GlucoseReading
from glyco_mcp.readers.dates import DateOrder

# How many rejected rows to show in detail (the total is always reported).
MAX_ERRORS_SHOWN = 10

# Reports are saved in this subfolder of the data folder.
REPORTS_DIR_NAME = "reports"

# Where the user drops their meter exports.
DATA_DIR_ENV = "GLYCO_DATA_DIR"
DEFAULT_DATA_DIR_NAME = "glyco-data"

def get_data_dir() -> Path:
    """ The user's data folder: $GLYCO_DATA_DIR. """
    configured = os.environ.get(DATA_DIR_ENV, "").strip()
    if configured:
        return Path(configured).expanduser()
    return Path.home() / DEFAULT_DATA_DIR_NAME


def resolve_file(file_path: str) -> Path:
    """ A bare file name is looked up in the data folder. """
    path = Path(file_path).expanduser()
    if not path.is_absolute():
        path = get_data_dir() / path
    return path



# Sent to the AI when it connects
INSTRUCTIONS = """\
glyco-mcp computes descriptive statistics on a person's blood glucose readings.

Rules when using these tools:
- When the person does not name a file, call list_glucose_files first and
  use the most recent file. Refer to files by name; never ask for a path.
- Every number you report must come from a tool result. Never estimate,
  recompute or invent glucose values or statistics.
- Never combine two separate breakdowns (e.g. by_context and by_time_of_day)
  to conclude something neither shows. Two equal counts are not the same
  readings. For "after meal in the evening" questions, use
  by_context_and_time_of_day.
- Describe patterns (time of day, meal context, lows, highs, variability) in
  plain language. Explain what a number means, not only what it is.
- Never recommend insulin doses, medication changes or treatment decisions.
  When a pattern deserves attention, suggest discussing it with the person's
  healthcare team.
- If readings were rejected or out of meter range (LO/HI), mention it: the
  analysis may be incomplete. Rows skipped because they hold no glucose
  value (insulin, carbs, activity) are normal in many exports: mention them
  briefly, not as a problem.
- Values are in mmol/L unless the person asks for mg/dL (multiply by 18).
- If a tool says the dates are ambiguous (day/month or month/day), ask the
  person how their meter writes dates, using an example date from the
  error, then call the tool again with date_order. Never choose for them.
- Likewise, if a tool says the unit is unknown, ask the person whether
  their meter shows mmol/L or mg/dL, then call again with unit. Never
  choose for them: a wrong unit multiplies every value by 18.
- Times without a time zone are read as the local time of this computer.
- Always reply in the person's language. Tool results are in English;
  translate them, including error messages and zone names.
- When the person wants something to bring to a medical appointment, use
  create_report (in their language if French or English), then tell them
  where the file is and how to print it. The report's "points to discuss"
  come from fixed rules: present them as they are, without adding your own.
"""

REMINDER = (
    "Descriptive statistics only. Not medical advice. Do not suggest insulin "
    "or medication doses; refer treatment questions to the healthcare team."
)

server = MCPServer(name="glyco-mcp", instructions=INSTRUCTIONS)



@server.tool(
    annotations=ToolAnnotations(
        title="List glucose files",
        read_only_hint=True,
        open_world_hint=False,
    )
)
def list_glucose_files() -> dict[str, Any]:
    """ List the CSV files in the user's glucose data folder, newest first. """
    folder = get_data_dir()
    if not folder.is_dir():
        raise ToolError(f"The data folder does not exist: {folder}. Create it and pyt your "
                        f"meter's CSV exports in it, or set {DATA_DIR_ENV} to another folder."
        )

    files = sorted(
        (p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".csv"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )

    return {
        "folder": str(folder),
        "files": [
            {
                "name": p.name,
                "modified": datetime.fromtimestamp(p.stat().st_mtime)
                .astimezone()
                .isoformat(timespec="minutes"),
                "size_kb": round(p.stat().st_size / 1024, 1),
            }
            for p in files
        ],
    }

@server.tool(
    annotations=ToolAnnotations(
        title="Summarize glucose readings",
        read_only_hint=True,  
        open_world_hint=False, 
    )
)
def summarize_glucose_file(
    file_path: str,
    last_days: int | None = None,
    very_low: float = DEFAULT_THRESHOLDS.very_low,
    low: float = DEFAULT_THRESHOLDS.low,
    high: float = DEFAULT_THRESHOLDS.high,
    very_high: float = DEFAULT_THRESHOLDS.very_high,
    date_order: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Read a glucose meter CSV file and return descriptive statistics.

    Returns the period covered, mean, standard deviation, coefficient of
    variation (CV), the share of readings in each zone (very low, low, in
    range, high, very high), and breakdowns by meal context and time of day.
    All values are in mmol/L.

    Args:
        file_path: A file name from list_glucose_files (looked up in the
            data folder), or a full path to a CSV file.
        last_days: Only analyze the last N days of the file (counted back
            from the most recent reading). Omit to analyze the whole file.
        very_low: Level 2 hypoglycemia threshold in mmol/L (below = very low).
        low: Hypoglycemia threshold in mmol/L (below = low).
        high: Hyperglycemia threshold in mmol/L (above = high).
        very_high: Level 2 hyperglycemia threshold in mmol/L (above = very high).
    """
    loaded = _load(file_path, last_days, (very_low, low, high, very_high), date_order, unit)
    return {
        "file": loaded.path.name,
        "summary": loaded.summary.to_dict(),
        "rejected_rows": loaded.rejected_rows(),
        "reading_notes": loaded.reading_notes(),      
        "reminder": REMINDER,
    }


@server.tool(
    annotations=ToolAnnotations(
        title="Create a report for a medical appointment",
        read_only_hint=False,  # writes an HTML file
        destructive_hint=False,  # never deletes anything
        idempotent_hint=True,  # same input, same report (same file name)
        open_world_hint=False,
    )
)
def create_report(
    file_path: str,
    language: str = "en",
    last_days: int | None = None,
    patient_name: str | None = None,
    very_low: float = DEFAULT_THRESHOLDS.very_low,
    low: float = DEFAULT_THRESHOLDS.low,
    high: float = DEFAULT_THRESHOLDS.high,
    very_high: float = DEFAULT_THRESHOLDS.very_high,
    date_order: str | None = None,
    unit: str | None = None,
) -> dict[str, Any]:
    """Create a one-page printable report to bring to a medical appointment.

    The report is an HTML file saved in the "reports" subfolder of the data
    folder. It contains the key statistics, the distribution of readings, the
    breakdowns by time of day and meal context, and "points to discuss"
    detected by fixed rules (not by AI). It can be opened in any browser and
    printed or saved as PDF.

    Args:
        file_path: A file name from list_glucose_files, or a full path.
        language: Report language: "fr" (French) or "en" (English). Use the
            person's language when it is one of these.
        last_days: Only include the last N days (counted back from the most
            recent reading). Common choices: 14 or 30. Omit for the whole file.
        patient_name: Optional name printed at the top of the report.
        very_low: Level 2 hypoglycemia threshold in mmol/L.
        low: Hypoglycemia threshold in mmol/L.
        high: Hyperglycemia threshold in mmol/L.
        very_high: Level 2 hyperglycemia threshold in mmol/L.
    """
    if language not in LANGUAGES:
        raise ToolError(f"language must be one of {', '.join(LANGUAGES)}, got {language!r}")

    loaded = _load(file_path, last_days, (very_low, low, high, very_high), date_order, unit)
    s = loaded.summary
    findings = detect_findings(s)
    html = render_report(
        s,
        findings,
        language,
        source_name=loaded.path.name,
        patient_name=patient_name,
        readings=loaded.readings,
    )

    folder = get_data_dir() / REPORTS_DIR_NAME
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"glucose-report_{s.start:%Y-%m-%d}_{s.end:%Y-%m-%d}_{language}.html"
    out.write_text(html, encoding="utf-8")

    return {
        "report_path": str(out),
        "language": language,
        "period": {"start": s.start.date().isoformat(), "end": s.end.date().isoformat()},
        "findings": [f.to_dict() for f in findings],
        "rejected_rows": loaded.rejected_rows(),
        "how_to_print": (
            "Open the file in a web browser, then print it or save it as PDF. "
            "Turn on 'background graphics' to keep the colors."
        ),
        "reminder": REMINDER,
    }


@dataclass(frozen=True)
class _Loaded:
    path: Path
    summary: Summary
    errors: list[RowError]
    readings: list[GlucoseReading]
    skipped_without_value: int = 0
    date_order: DateOrder | None = None
    local_time_assumed: int = 0
    unit: str | None = None
    unit_source: str | None = None

    def rejected_rows(self) -> dict[str, Any]:
        return {
            "count": len(self.errors),
            "skipped_without_glucose_value": self.skipped_without_value,
            "examples": [
                {"line": e.line_number, "reason": e.message}
                for e in self.errors[:MAX_ERRORS_SHOWN]
            ],
        }

    def reading_notes(self) -> dict[str, Any]:
        """How the file was read, so the AI can mention it if relevant."""
        return {
            "date_order": self.date_order.value if self.date_order else None,
            "times_read_as_local_time": self.local_time_assumed,
            "unit": self.unit,
            "unit_source": self.unit_source,
        }

def _load(
    file_path: str,
    last_days: int | None,
    limits: tuple[float, float, float, float],
    date_order: str | None = None,
    unit: str | None = None,
) -> _Loaded:
    """Find, read, filter and summarize a file. Shared by every tool.

    Raises ToolError with a clear message for anything the person can fix.
    """
    path = resolve_file(file_path)
    if path.suffix.lower() != ".csv":
        raise ToolError(f"Only .csv files are supported, got: {path.name}")
    if not path.is_file():
        raise ToolError(f"File not found: {path}")

    try:
        thresholds = Thresholds(*limits)
    except ValueError as e:
        raise ToolError(str(e)) from None

    order = None
    if date_order is not None:
        try:
            order = DateOrder(date_order)
        except ValueError:
            raise ToolError(
                "date_order must be 'day_first' or 'month_first', "
                f"got {date_order!r}"
            ) from None

    try:
        result = read_csv(path, default_tz=LOCAL, date_order=order, unit=unit)
    except CsvFormatError as e:
        raise ToolError(str(e)) from None

    readings = result.readings
    if not readings:
        raise ToolError(
            f"No valid readings in {path.name} "
            f"({len(result.errors)} row(s) rejected)."
        )

    if last_days is not None:
        if last_days < 1:
            raise ToolError("last_days must be 1 or more.")
        cutoff = readings[-1].timestamp - timedelta(days=last_days)
        readings = [r for r in readings if r.timestamp > cutoff]

    return _Loaded(path, summarize(readings, thresholds), result.errors, readings, result.skipped_without_value,result.date_order,result.local_time_assumed,result.unit,result.unit_source,)


def main() -> None:
    """ Entry point: start the serveur over stdio. """
    server.run()

if __name__ == "__main__":
    main()
