""" MCP server: exposes glucose analysis to AI assistants like Claude. """
from __future__ import annotations
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from glyco_mcp.analysis.stats import DEFAULT_THRESHOLDS, Thresholds, summarize
from glyco_mcp.readers.csv_reader import CsvFormatError, read_csv

# How many rejected rows to show in detail (the total is always reported).
MAX_ERRORS_SHOWN = 10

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
- Always reply in the person's language. Tool results are in English;
  translate them, including error messages and zone names
- If readings were rejected or out of meter range (LO/HI), mention it: the
  analysis may be incomplete.
- Values are in mmol/L unless the person asks for mg/dL (multiply by 18).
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
    annotations = ToolAnnotations(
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
) -> dict[str, Any]:
    """Read a glucose meter CSV file and return descriptive statistics.

    Returns the period covered, mean, standard deviation, coefficient of
    variation (CV), the share of readings in each zone (very low, low, in
    range, high, very high), and breakdowns by meal context and time of day.
    All values are in mmol/L.

    Args:
        file_path: Path to the CSV file on the user's computer.
        last_days: Only analyze the last N days of the file (counted back
            from the most recent reading). Omit to analyze the whole file.
        very_low: Level 2 hypoglycemia threshold in mmol/L (below = very low).
        low: Hypoglycemia threshold in mmol/L (below = low).
        high: Hyperglycemia threshold in mmol/L (above = high).
        very_high: Level 2 hyperglycemia threshold in mmol/L (above = very high).
    """
    path = resolve_file(file_path)
    if path.suffix.lower() != ".csv":
        raise ToolError(f"Only .csv files are supported, got: {path.name}")
    if not path.is_file():
        raise ToolError(f"File not found: {path}")

    try:
        thresholds = Thresholds(very_low, low, high, very_high)
    except ValueError as e:
        raise ToolError(str(e)) from None

    try:
        result = read_csv(path)
    except CsvFormatError as e:
        raise ToolError(str(e)) from None

    readings = result.readings
    if not readings:
        raise ToolError(
            f"No valud readings in {path.name} "
            f"({len(result.errors)} row(s) rejected)."
        )

    if last_days is not None:
        if last_days < 1:
            raise ToolError("last_days must be 1 or more.")
        cutoff = readings[-1].timestamp - timedelta(days=last_days)
        readings = [r for r in readings if r.timestamp > cutoff]

    summary = summarize(readings, thresholds)  

    return {
        "file": path.name,
        "summary": summary.to_dict(),
        "rejected_rows": {
            "count": len(result.errors),
            "examples": [
        {       "line": e.line_number, "reason": e.message} for e in result.errors[:MAX_ERRORS_SHOWN]
            ]
        },
        "reminder": REMINDER,
    }


def main() -> None:
    """ Entry point: start the serveur over stdio. """
    server.run()

if __name__ == "__main__":
    main()
