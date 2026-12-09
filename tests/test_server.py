""" Tests for the MCP server. """

import asyncio
import json
import os
from pathlib import Path
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from glyco_mcp.server import (
    create_report,
    get_data_dir,
    list_glucose_files,
    server,
    summarize_glucose_file,
)

CSV = (
    "timestamp,value,unit,context\n"
    "2026-11-01T07:00:00-05:00,6.0,mmol/L,fasting\n"
    "2026-11-01T20:00:00-05:00,12.0,mmol/L,after_meal\n"
    "2026-11-05T07:00:00-05:00,5.0,mmol/L,fasting\n"
    "2026-11-05T16:00:00-05:00,3.5,mmol/L,before_meal\n"
    "2026-11-05T20:00:00-05:00,abc,mmol/L,after_meal\n"  # rejected row
)

@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """Every test gets its own empty data folder, never the real one."""
    folder = tmp_path / "glyco-data"
    folder.mkdir()
    monkeypatch.setenv("GLYCO_DATA_DIR", str(folder))
    return folder


@pytest.fixture
def csv_file(tmp_path):
    path = tmp_path / "readings.csv"
    path.write_text(CSV, encoding="utf-8")
    return path


# The tool function
def test_summary_returned(csv_file):
    result = summarize_glucose_file(str(csv_file))
    assert result["file"] == "readings.csv"
    assert result["summary"]["count"] == 4
    assert result["summary"]["zones"]["low"]["count"] == 1
    assert "Not medical advice" in result["reminder"]


def test_rejected_rows_reported(csv_file):
    result = summarize_glucose_file(str(csv_file))
    assert result["rejected_rows"]["count"] == 1
    assert result["rejected_rows"]["examples"][0]["line"] == 6


def test_rows_without_glucose_reported(data_dir):
    (data_dir / "mixed.csv").write_text(
        "Timestamp,Glucose,Insulin\n"
        "2026-11-01T07:15:00-05:00,6.2,\n"
        "2026-11-01T07:20:00-05:00,,4\n",
        encoding="utf-8",
    )
    result = summarize_glucose_file("mixed.csv")
    assert result["rejected_rows"]["skipped_without_glucose_value"] == 1
    assert result["rejected_rows"]["count"] == 0



AMBIGUOUS = "Date;Heure;Glycémie\n01/11/2026;07:15;6,2\n03/11/2026;07:15;6,8\n"


def test_ambiguous_dates_ask_for_date_order(data_dir):
    (data_dir / "export.csv").write_text(AMBIGUOUS, encoding="utf-8")
    with pytest.raises(ToolError, match="ambiguous"):
        summarize_glucose_file("export.csv")


def test_date_order_resolves_ambiguity(data_dir):
    (data_dir / "export.csv").write_text(AMBIGUOUS, encoding="utf-8")
    result = summarize_glucose_file("export.csv", date_order="day_first")
    assert result["summary"]["period"]["start"].startswith("2026-11-01")
    assert result["reading_notes"]["date_order"] == "day_first"
    assert result["reading_notes"]["times_read_as_local_time"] == 2


def test_bad_date_order(data_dir):
    (data_dir / "export.csv").write_text(AMBIGUOUS, encoding="utf-8")
    with pytest.raises(ToolError, match="date_order"):
        summarize_glucose_file("export.csv", date_order="sideways")


def test_report_accepts_date_order(data_dir):
    (data_dir / "export.csv").write_text(AMBIGUOUS, encoding="utf-8")
    result = create_report("export.csv", date_order="day_first")
    assert result["period"]["start"] == "2026-11-01"


def test_server_rule_never_choose_date_order():
    assert "Never choose for them" in server.instructions

AMBIGUOUS_UNIT = "Timestamp,Glucose\n2026-11-01 07:15,22\n2026-11-01 20:00,30\n"


def test_unknown_unit_asks_for_unit(data_dir):
    (data_dir / "export.csv").write_text(AMBIGUOUS_UNIT, encoding="utf-8")
    with pytest.raises(ToolError, match="unknown unit"):
        summarize_glucose_file("export.csv")


def test_given_unit_resolves_ambiguity(data_dir):
    (data_dir / "export.csv").write_text(AMBIGUOUS_UNIT, encoding="utf-8")
    result = summarize_glucose_file("export.csv", unit="mg/dL")
    assert result["summary"]["max"] == pytest.approx(30 / 18, abs=0.05)
    assert result["reading_notes"]["unit"] == "mg/dL"
    assert result["reading_notes"]["unit_source"] == "given"


def test_inferred_unit_is_reported(data_dir):
    (data_dir / "export.csv").write_text(
        "Timestamp,Glucose\n2026-11-01 07:15,104\n", encoding="utf-8"
    )
    notes = summarize_glucose_file("export.csv")["reading_notes"]
    assert (notes["unit"], notes["unit_source"]) == ("mg/dL", "inferred")


def test_server_rule_never_choose_unit():
    assert "a wrong unit multiplies every value by 18" in server.instructions

def test_last_days_filter(csv_file):
    """ Last reading is Nov 5 at 16:00 """
    result = summarize_glucose_file(str(csv_file), last_days=2)
    assert result["summary"]["count"] == 2


def test_custom_thresholds(csv_file):
    result = summarize_glucose_file(str(csv_file), high=11.0)
    assert result["summary"]["thresholds"]["high"] == 11.0


def test_result_is_jason_serializable(csv_file):
    json.dumps(summarize_glucose_file(str(csv_file)))


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"file_path": "missing.csv"}, "not found"),
        ({"file_path": "notes.txt"}, ".csv"),
    ]
)

def test_bad_paths(kwargs, message):
    with pytest.raises(ToolError, match=message):
        summarize_glucose_file(**kwargs)


def test_bad_thresholds(csv_file):
    with pytest.raises(ToolError, match="Thresholds"):
        summarize_glucose_file(str(csv_file), low=11.0)


def test_bad_last_days(csv_file):
    with pytest.raises(ToolError, match="last_days"):
        summarize_glucose_file(str(csv_file), last_days=0)



# The Data folder
def test_data_dir_from_environment(data_dir):
    assert get_data_dir() == data_dir

def test_data_dir_default(monkeypatch, tmp_path):
    monkeypatch.delenv("GLYCO_DATA_DIR")
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    assert get_data_dir() == tmp_path / "glyco-data"

def test_list_files_newest_first(data_dir):
    old = data_dir / "october.csv"
    new = data_dir / "november.csv"
    old.write_text(CSV, encoding="utf-8")
    new.write_text(CSV, encoding="utf-8")
    os.utime(old, (1_000_000, 1_000_000))
    (data_dir / "notes.txt").write_text("not a csv", encoding="utf-8")

    result = list_glucose_files()
    assert [f["name"] for f in result["files"]] == ["november.csv", "october.csv"]

def test_list_files_empty_folder(data_dir):
    assert list_glucose_files()["files"] == []

def test_list_files_missing_folder(data_dir):
    data_dir.rmdir()
    with pytest.raises(ToolError, match="does not exist"):
        list_glucose_files()

def test_summarize_by_name_only(data_dir):
    (data_dir / "november.csv").write_text(CSV, encoding="utf-8")
    result = summarize_glucose_file("november.csv")
    assert result["summary"]["count"] == 4


# The Report
def test_report_saved_in_reports_folder(data_dir, csv_file):
    result = create_report(str(csv_file), language="fr")
    path = Path(result["report_path"])
    assert path.parent == data_dir / "reports"
    assert path.name == "glucose-report_2026-11-01_2026-11-05_fr.html"
    html = path.read_text(encoding="utf-8")
    assert '<html lang="fr">' in html
    assert "Résumé des glycémies" in html


def test_report_by_name_from_data_folder(data_dir):
    (data_dir / "november.csv").write_text(CSV, encoding="utf-8")
    result = create_report("november.csv", language="en")
    assert Path(result["report_path"]).is_file()
    assert result["period"] == {"start": "2026-11-01", "end": "2026-11-05"}


def test_report_returns_findings_and_rejected_rows(csv_file):
    result = create_report(str(csv_file))
    assert isinstance(result["findings"], list)
    assert result["rejected_rows"]["count"] == 1
    assert "Not medical advice" in result["reminder"]


def test_report_last_days_changes_period(csv_file):
    result = create_report(str(csv_file), last_days=2)
    assert result["period"]["start"] == "2026-11-05"


def test_report_patient_name_is_escaped(csv_file):
    result = create_report(str(csv_file), patient_name="<b>Marie</b>")
    html = Path(result["report_path"]).read_text(encoding="utf-8")
    assert "&lt;b&gt;Marie&lt;/b&gt;" in html


def test_report_same_input_same_file(csv_file):
    first = create_report(str(csv_file), language="en")["report_path"]
    second = create_report(str(csv_file), language="en")["report_path"]
    assert first == second


def test_report_bad_language(csv_file):
    with pytest.raises(ToolError, match="language"):
        create_report(str(csv_file), language="es")


def test_report_missing_file():
    with pytest.raises(ToolError, match="not found"):
        create_report("missing.csv")


# The server, as an IA client sees it
def test_tool_are_listed():
    tools = asyncio.run(server.list_tools())
    names = [t.name for t in tools]
    assert "list_glucose_files" in names
    assert "summarize_glucose_file" in names
    assert "create_report" in names


def test_server_has_safety_instructions():
    assert "Never recommend insulin" in server.instructions
    assert "Never combine two separate breakdowns" in server.instructions


def test_call_through_server(csv_file):
    result = asyncio.run(
        server.call_tool("summarize_glucose_file", {"file_path": str(csv_file)})
    )
    assert not result.is_error
