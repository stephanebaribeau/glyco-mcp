# glyco-mcp

> An open-source MCP server that lets an AI assistant like Claude analyze and explain your blood glucose data in plain language.

---

> [!WARNING]
> **glyco-mcp is not a medical device.** It analyzes and explains data. It does not diagnose anything and **never** recommends insulin or medication doses. Never change your treatment without talking to your healthcare team.

> [!NOTE]
> **Under active development.** The data reader works; the analysis module and the MCP server are being built. See the [roadmap](#roadmap).

---

## Why?

Glucose meters and sensors produce hundreds of readings a month, but raw numbers say very little on their own. glyco-mcp helps answer questions like:

- *"Are my readings after dinner higher than after other meals?"*
- *"What time of day do I have the most lows?"*
- *"How did this month go compared to last month?"*

Once connected to Claude (or any other MCP-compatible client), you ask your questions in natural language and get clear explanations based on your actual data.

## Project principles

1. **Python computes, the AI explains.** Every number (averages, lows, time in range) is computed by tested Python code. The AI receives those results and interprets them. A language model is never trusted to do arithmetic on medical data.
2. **Your data stays with you.** glyco-mcp runs on your own computer. No health data is ever sent to a project server.
3. **Nothing is dropped silently.** An unreadable data row is always reported, with the reason. Knowing what is missing from an analysis matters as much as what is in it.
4. **Analyze, don't prescribe.** The tool describes trends. Treatment decisions belong to the person and their healthcare team.

## Features

| Feature | Status |
|---|---|
| Validated data model (time zones, units, LO/HI readings) | ✅ |
| CSV reader for glucose meter exports (mmol/L and mg/dL) | ✅ |
| Support for European/French-locale Excel exports (`;`, decimal comma, BOM) | ✅ |
| Realistic sample data generator | ✅ |
| Statistics: mean, variability, lows/highs, time-of-day breakdown | 🚧 |
| MCP server for Claude | 📋 |
| Continuous glucose monitors (Dexcom, FreeStyle Libre) | 📋 |
| Nightscout integration | 📋 |

✅ done · 🚧 in progress · 📋 planned

## Installation

Requirements: **Python 3.10 or later**.

```bash
git clone https://github.com/stephanebaribeau/glyco-mcp.git
cd glyco-mcp

# Virtual environment (venv, conda, uv... your choice)
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate

pip install -e ".[dev]"
```

Check that everything works:

```bash
pytest
```

## Usage

### 1. Generate sample data

No real data needed to try it out:

```bash
python scripts/generate_sample.py
```

This creates `data/samples/fingerstick_sample.csv`: one month of **made-up** readings with a few hidden patterns to discover.

### 2. Read a file

```python
from glyco_mcp.readers.csv_reader import read_csv

result = read_csv("data/samples/fingerstick_sample.csv")

print(f"{len(result.readings)} valid readings")

for reading in result.readings[:3]:
    print(reading.timestamp, reading.value_mmol, reading.context.value)

# Rejected rows are always reported
for error in result.errors:
    print(f"Line {error.line_number}: {error.message}")
```

If your file has no time zone information, provide one:

```python
from zoneinfo import ZoneInfo

result = read_csv("my_data.csv", default_tz=ZoneInfo("America/Toronto"))
```

> On Windows, `ZoneInfo` may require the `tzdata` package: `pip install tzdata`.

## Supported CSV format

```csv
timestamp,value,unit,context,note
2026-11-01T07:15:00-05:00,6.2,mmol/L,fasting,
2026-11-01T14:00:00-05:00,8.9,mmol/L,after_meal,pizza
2026-11-01T16:30:00-05:00,LO,mmol/L,before_meal,had orange juice
```

| Column | Required | Values |
|---|---|---|
| `timestamp` | yes | ISO 8601 date, ideally with a time zone offset (`-05:00`) |
| `value` | yes | A number (`6.2` or `6,2`), or `LO` / `HI` |
| `unit` | no | `mmol/L` (default) or `mg/dL` |
| `context` | no | `fasting`, `before_meal`, `after_meal`, `bedtime` (French aliases such as `à jeun` and `coucher` are also accepted) |
| `note` | no | Free text |

The delimiter can be `,` or `;`, and column names are case-insensitive.

## Project structure

```
glyco-mcp/
├── src/glyco_mcp/
│   ├── models.py          # GlucoseReading: the core data model
│   ├── readers/           # Data readers (CSV now; Nightscout, Dexcom... later)
│   ├── analysis/          # Statistics (pure Python, no AI)
│   └── server.py          # MCP server: exposes the analysis to the AI
├── tests/                 # pytest test suite
├── scripts/               # Tools (sample data generator)
└── data/samples/          # MADE-UP sample data
```

The core (`models`, `readers`, `analysis`) depends on neither MCP nor any AI, so it can be reused in a web app, a command-line tool, and so on.

## Privacy

Blood glucose data is sensitive health information.

- glyco-mcp runs **locally**. The project has no server and collects nothing.
- When you use glyco-mcp with an AI assistant, the analysis results you ask about are sent to that AI provider under its own terms. Choose a provider you trust.
- The project's `.gitignore` excludes the `data/` folder (except samples) so you don't publish your data by accident. **Never put real data in `data/samples/`.**

## Roadmap

1. ~~Data model and CSV reader~~ ✅
2. Statistics module (mean, standard deviation, coefficient of variation, lows/highs, time-of-day analysis)
3. MCP server using the official Python SDK
4. AI instructions (safety rules, tone, limits)
5. Readers for continuous glucose monitors and Nightscout
6. Reports for medical appointments

## Contributing

Contributions are welcome, especially from people living with diabetes and healthcare professionals: your feedback on what is actually useful is invaluable.

- Report a bug or suggest an idea by opening an *issue*.
- For code: create a branch, add tests, make sure `pytest` passes, then open a *pull request*.
- Is your meter's export format not recognized? Open an *issue* with an **anonymized** sample file (change the values and dates).

## License

Licensed under the [Apache License 2.0](LICENSE.txt).