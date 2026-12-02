""" Tests for the MCP server. """

import asyncio
import json
import os
import pytest
from mcp.server.mcpserver.exceptions import ToolError
from glyco_mcp.server import server, summarize_glucose_file, get_data_dir, list_glucose_files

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



# The server, as an IA client sees it
def test_tool_are_listed():
    tools = asyncio.run(server.list_tools())
    names = [t.name for t in tools]
    assert "summarize_glucose_file" in names


def test_server_has_safety_instructions():
    assert "Never recommend insulin" in server.instructions
    assert "Never combine two separate breakdowns" in server.instructions


def test_call_through_server(csv_file):
    result = asyncio.run(
        server.call_tool("summarize_glucose_file", {"file_path": str(csv_file)})
    )
    assert not result.is_error
