# Aeroplan Award Flight Scraper

A CLI tool to search for Air Canada Aeroplan award flight availability and find the best deals. Includes a Streamlit GUI to browse and filter results.

## Features

- Search award flights across date ranges and multiple destinations
- Region aliases for bulk searching (e.g., `europe`, `caribbean`, `asia`)
- Filter by cabin class, max points, and trip length
- SQLite database for persistent storage of search results
- Streamlit GUI for interactive browsing with hierarchical destination filtering
- Deal detection comparing prices against Aeroplan's published reward chart

## Requirements

- Python 3.10+
- Google Chrome
- An Aeroplan account (login handled manually)

## Installation

```bash
# Clone the repository
git clone https://github.com/yourusername/aeroplan-scraper.git
cd aeroplan-scraper

# Create virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -e .

# Install Playwright browsers (required for patchright)
playwright install chromium
```

## Usage

### 1. Start Chrome with Remote Debugging

The scraper connects to your real Chrome browser via the Chrome DevTools Protocol. This avoids bot detection since it uses your actual browser with cookies and history.

**macOS:**
```bash
open -na "Google Chrome" --args --remote-debugging-port=9222 --no-first-run
```

**Linux:**
```bash
google-chrome --remote-debugging-port=9222 --no-first-run
```

**Windows:**
```bash
"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --no-first-run
```

### 2. Log into Aeroplan

Navigate to [aircanada.com](https://www.aircanada.com) in the Chrome window and log into your Aeroplan account manually.

### 3. Run a Search

```bash
# Basic search: Toronto to London, specific date
aeroplan search --origin YYZ --dest LHR --depart-start 2026-08-15

# Date range search
aeroplan search --origin YYZ --dest CDG --depart-start 2026-08-01 --depart-end 2026-08-15

# Round trip with return dates
aeroplan search --origin YYZ --dest FCO \
  --depart-start 2026-08-01 --depart-end 2026-08-07 \
  --return-start 2026-08-14 --return-end 2026-08-21

# Search entire region
aeroplan search --origin YYZ --dest europe --depart-start 2026-08-15

# Filter by cabin class
aeroplan search --origin YYZ --dest LHR --depart-start 2026-08-15 --cabin business

# Multiple origins/destinations
aeroplan search --origin YYZ,YUL --dest LHR,CDG,AMS --depart-start 2026-08-15
```

### 4. Browse Results

Launch the Streamlit GUI to filter and explore your search results:

```bash
aeroplan view
```

## CLI Options

| Option | Description |
|--------|-------------|
| `--origin, -o` | Comma-separated origin IATA codes (e.g., `YYZ,YUL`) |
| `--dest, -d` | Comma-separated destinations or region alias (e.g., `LHR`, `europe`) |
| `--depart-start` | Earliest departure date (YYYY-MM-DD) |
| `--depart-end` | Latest departure date (defaults to `--depart-start`) |
| `--return-start` | Earliest return date for round trips |
| `--return-end` | Latest return date for round trips |
| `--cabin, -c` | Cabin class: `any`, `economy`, `premium`, `business`, `first` |
| `--passengers, -p` | Number of passengers (1-9) |
| `--max-points` | Exclude results above this points cost |
| `--min-days` | Minimum trip length in nights |
| `--max-days` | Maximum trip length in nights |
| `--top` | Number of results to display (default: 20) |
| `--headless` | Run browser in headless mode |
| `--debug` | Enable debug logging |
| `--batch` | Skip confirmation prompts |

## Region Aliases

Use these shortcuts instead of listing individual airports:

| Region | Airports |
|--------|----------|
| `europe` | All European airports |
| `asia` | All Asian airports |
| `caribbean` | MBJ, NAS, PUJ, SJU, BGI, AUA |
| `south_america` | GRU, GIG, EZE, BOG, MDE, CLO, SCL, LIM |
| `uk` | LHR, LGW, MAN, EDI |
| `germany` | FRA, MUC, DUS, BER |
| `japan` | NRT, HND, KIX, NGO |
| ... | (and many more) |

Run with `--debug` to see all available aliases.

## Data Storage

- Search results are stored in `results.db` (SQLite)
- The database persists across sessions for cumulative searching
- JSON backups are saved to `results/` for each search

## Commands

| Command | Description |
|---------|-------------|
| `aeroplan search` | Search for award flights |
| `aeroplan view` | Launch the Streamlit results browser |
| `aeroplan import-db` | Import JSON files into the database |

## How It Works

1. Connects to your Chrome browser via CDP (Chrome DevTools Protocol)
2. Navigates to Aeroplan's flight search page
3. Intercepts API responses to capture flight data
4. Parses and stores results in SQLite
5. Displays sorted results in terminal and/or Streamlit GUI

## Troubleshooting

**"Could not connect to Chrome on port 9222"**
- Quit Chrome completely and restart with the `--remote-debugging-port=9222` flag
- Make sure no other process is using port 9222

**No results found**
- Verify you're logged into Aeroplan in the Chrome window
- Check if award flights exist for your route/dates on the Aeroplan website directly

**Bot detection / Access denied**
- Using your real Chrome browser should avoid most detection
- Try clearing cookies and logging in fresh

## License

MIT

## Disclaimer

This tool is for personal use only. Use responsibly and respect Air Canada's terms of service. The author is not responsible for any account restrictions resulting from use of this tool.
