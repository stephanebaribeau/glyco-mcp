# glyco-mcp
[![Tests](https://github.com/stephanebaribeau/glyco-mcp/actions/workflows/tests.yml/badge.svg)](https://github.com/stephanebaribeau/glyco-mcp/actions/workflows/tests.yml)
> An open-source MCP server that lets an AI assistant like Claude analyze and explain your blood glucose data in plain language.

---

> [!WARNING]
> **glyco-mcp is not a medical device.** It analyzes and explains data. It does not diagnose anything and **never** recommends insulin or medication doses. Never change your treatment without talking to your healthcare team.

---

## What it does

Glucose meters produce hundreds of readings a month, but raw numbers say very little on their own. With glyco-mcp connected to Claude, you can simply ask:

- *"How is my blood sugar doing?"*
- *"Are my readings after dinner higher than after lunch?"*
- *"What time of day do I have the most lows?"*
- *"How did my last week go?"*
- *"Prepare a report for my doctor with the last 30 days."*
- 
Claude finds your latest file, glyco-mcp computes the statistics, and Claude explains them in your own language.

## Project principles

1. **Python computes, the AI explains.** Every number (averages, lows, variability) is computed by tested Python code. The AI receives those results and interprets them. A language model is never trusted to do arithmetic on medical data.
2. **Your data stays with you.** glyco-mcp runs on your own computer. The project has no server and collects nothing.
3. **Nothing is dropped silently.** An unreadable data row is always reported, with the reason. Knowing what is missing from an analysis matters as much as what is in it.
4. **Analyze, don't prescribe.** The tool describes trends. Treatment decisions belong to the person and their healthcare team.

## Features

| Feature | Status |
|---|---|
| CSV reader for glucose meter exports (mmol/L and mg/dL, LO/HI readings) | ✅ |
| Support for French-locale Excel exports (`;`, decimal comma, BOM) | ✅ |
| Statistics: mean, SD, coefficient of variation, time in zones | ✅ |
| Breakdowns by meal context, time of day, and both combined | ✅ |
| Customizable glucose thresholds | ✅ |
| Data folder: ask about "my readings" without typing file paths | ✅ |
| MCP server for Claude Desktop and Claude Code | ✅ |
| One-click install bundle (`.mcpb`) | ✅ |
| One-page printable report for medical appointments (French and English), with charts | ✅ |
| "Points to discuss" detected by fixed rules based on international targets | ✅ |
| Native OneTouch Reveal export support | 🙋 [help wanted](https://github.com/stephanebaribeau/glyco-mcp/issues) |
| Continuous glucose monitors (Dexcom, FreeStyle Libre) | 📋 |
| Nightscout integration | 📋 |

✅ done · 🙋 help wanted · 📋 planned

## Installation

### Step 1: Create your data folder

Create a folder named `glyco-data` in your home folder (for example `C:\Users\<you>\glyco-data` on Windows, or `/Users/<you>/glyco-data` on macOS), and save your glucose meter's CSV exports in it. See [Supported CSV format](#supported-csv-format).

### Step 2: Connect glyco-mcp to Claude

Pick the option that matches your setup.

#### Option A: Claude Desktop, one-click install (recommended)

1. Download `glyco-mcp-<version>.mcpb` from the [latest release](https://github.com/stephanebaribeau/glyco-mcp/releases/latest).
2. In Claude Desktop, open **Settings → Extensions → Advanced settings → Install Extension…** and select the file. You can also double-click the file, or drag it into the Claude Desktop window.
3. When asked, choose your `glyco-data` folder.

Claude Desktop installs Python and all dependencies automatically. Nothing else to install.

> **Don't see an Extensions page?** Some Claude Desktop setups don't offer it. Use Option B instead.

#### Option B: Claude Desktop, manual configuration

Requires **Python 3.10 or later**.

1. Install glyco-mcp:
   ```bash
   pip install git+https://github.com/stephanebaribeau/glyco-mcp.git
   ```
2. Find the full path of your Python:
   - Windows (PowerShell): `(Get-Command python).Source`
   - macOS/Linux: `which python3`
3. In Claude Desktop, open **Settings → Developer → Edit Config** and add a `mcpServers` block at the top of the file, keeping everything else:
   ```json
   {
     "mcpServers": {
       "glyco": {
         "command": "C:\\Users\\<you>\\path\\to\\python.exe",
         "args": ["-m", "glyco_mcp.server"],
         "env": {
           "GLYCO_DATA_DIR": "C:\\Users\\<you>\\glyco-data"
         }
       }
     },
     "...": "the rest of your existing settings"
   }
   ```
   On Windows, write every `\` in a path as `\\` (JSON requires it). Mind the comma after the closing `}` of `mcpServers`.
4. **Fully quit** Claude Desktop (on Windows: right-click its icon near the clock → Quit) and open it again.
5. Back in **Settings → Developer**, `glyco` should show as running.

> **Can't find the config file on Windows?** Depending on how Claude Desktop was installed, it can be in `%APPDATA%\Claude\`, in `%LOCALAPPDATA%\Claude-3p\`, or in a Microsoft Store folder under `%LOCALAPPDATA%\Packages\`. To find it:
> ```powershell
> Get-ChildItem $env:LOCALAPPDATA, $env:APPDATA -Recurse -Filter "claude_desktop_config.json" -ErrorAction SilentlyContinue | Select-Object FullName
> ```

#### Option C: Claude Code

After installing glyco-mcp with `pip` (Option B, step 1):

```bash
claude mcp add --scope user --env GLYCO_DATA_DIR=/path/to/glyco-data glyco -- /full/path/to/python -m glyco_mcp.server
claude mcp list
```

`glyco` should show as connected.

### Step 3: Ask

Open a new conversation and ask *"How is my blood sugar doing?"*. Allow the glyco tools when Claude asks for permission.

## Supported CSV format

```csv
timestamp,value,unit,context,note
2026-11-01T07:15:00-05:00,6.2,mmol/L,fasting,
2026-11-01T14:00:00-05:00,8.9,mmol/L,after_meal,pizza
2026-11-01T16:30:00-05:00,LO,mmol/L,before_meal,had orange juice
```

| Column | Required | Values |
|---|---|---|
| `timestamp` | yes | ISO 8601 date with a time zone offset (`-05:00`) |
| `value` | yes | A number (`6.2` or `6,2`), or `LO` / `HI` |
| `unit` | no | `mmol/L` (default) or `mg/dL` |
| `context` | no | `fasting`, `before_meal`, `after_meal`, `bedtime` (French aliases such as `à jeun` and `coucher` are also accepted) |
| `note` | no | Free text |

The delimiter can be `,` or `;`, and column names are case-insensitive.

Native support for meter-specific exports is coming. If you use a OneTouch meter, [you can help](https://github.com/stephanebaribeau/glyco-mcp/issues)!

## Tools

glyco-mcp gives Claude two read-only tools:

| Tool | What it does |
|---|---|
| `list_glucose_files` | Lists the CSV files in your data folder, newest first. |
| `summarize_glucose_file` | Computes statistics for one file: period, mean, SD, coefficient of variation, time in each zone, and breakdowns by meal context and time of day. Optional: analyze only the last N days, use custom thresholds. |
| `create_report` | Creates a one-page printable HTML report (French or English) in the `reports` subfolder of your data folder. Its "points to discuss" come from fixed rules, not from the AI. Open it in a browser to print it or save it as PDF. |

Default thresholds (mmol/L): very low < 3.0, low < 4.0, high > 10.0, very high > 13.9. Targets are personal: ask Claude to use the ones agreed with your healthcare team.

## Privacy

Blood glucose data is sensitive health information.

- glyco-mcp runs **locally**. The project has no server and collects nothing.
- When you use glyco-mcp with Claude, the statistics Claude asks for are sent to Anthropic as part of your conversation, under Anthropic's terms. The raw CSV file is read on your computer.
- If you contribute to the project: the `.gitignore` excludes the `data/` folder, and the `.mcpb` bundle never includes it. **Never put real data in `data/samples/`.**

## Development

```bash
git clone https://github.com/stephanebaribeau/glyco-mcp.git
cd glyco-mcp
python -m venv .venv
# Windows: .venv\Scripts\activate   ·   macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Useful scripts:

```bash
python scripts/generate_sample.py   # one month of MADE-UP readings with hidden patterns
python scripts/summarize.py         # print the statistics of a CSV file
```

Build the `.mcpb` bundle (requires Node.js):

```bash
npm install -g @anthropic-ai/mcpb
mcpb validate manifest.json
mcpb pack . glyco-mcp-<version>.mcpb
```

### Project structure

```
glyco-mcp/
├── src/glyco_mcp/
│   ├── models.py          # GlucoseReading: the core data model
│   ├── readers/           # Data readers (CSV)
│   ├── analysis/          # Statistics (pure Python, no AI)
│   └── server.py          # MCP server: exposes the analysis to the AI
├── tests/                 # pytest test suite
├── scripts/               # Sample data generator, summary script
├── data/samples/          # MADE-UP sample data
├── manifest.json          # .mcpb bundle description
└── .mcpbignore            # Files left out of the bundle
```

The core (`models`, `readers`, `analysis`) depends on neither MCP nor any AI, so it can be reused in a web app, a command-line tool, and so on.

## Roadmap

- Native readers for popular meter exports (OneTouch Reveal first)
- Continuous glucose monitor support (Dexcom, FreeStyle Libre) and Nightscout
- A one-page report to bring to medical appointments

## Contributing

Contributions are welcome, especially from people living with diabetes and healthcare professionals: your feedback on what is actually useful is invaluable.

- Report a bug or suggest an idea by opening an [issue](https://github.com/stephanebaribeau/glyco-mcp/issues).
- For code: create a branch, add tests, make sure `pytest` passes, then open a pull request.
- Is your meter's export format not supported? Open an issue with an **anonymized** sample (change the values and dates, remove names and serial numbers).

## License

Licensed under the [Apache License 2.0](LICENSE.txt).