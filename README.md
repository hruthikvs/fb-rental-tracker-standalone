# FB Rental Tracker — Standalone

A fully standalone Python tool that scrapes Facebook rental group posts, extracts structured data using **Kimi K2** (via [Agno](https://github.com/agno-agi/agno)), scores listings against your preferences, and exports a colour-coded Excel tracker.

**No Claude dependency** — runs as `python run.py` with just a Moonshot API key.

---

## Architecture

```
run.py            ← entry point
  ├─ scrape.py         ← Chrome DevTools MCP (deterministic, reads selectors.json)
  ├─ analyze.py        ← Agno + Kimi K2 (per-post field extraction)
  ├─ score.py          ← pure Python (broker detection + match scoring)
  └─ excel.py          ← openpyxl (generates listings.xlsx)

bootstrap_selectors.py  ← Agno + Kimi K2 + Chrome MCP (self-healing DOM discovery)
prompts/
  extractor.md          ← extraction prompt (tune this to improve quality)
  selector_discovery.md ← DOM discovery prompt
selectors.json          ← current working CSS selectors (auto-updated by bootstrap)
```

---

## Prerequisites

- Python 3.10+
- [Chrome DevTools MCP](https://github.com/nickytonline/chrome-devtools-mcp): `npm install -g @nickytonline/chrome-devtools-mcp`
- A [Moonshot AI](https://platform.moonshot.ai/) account and API key (Kimi K2)
- A Facebook account with access to the rental group(s)

---

## Setup

### 1. Clone and install

```bash
git clone https://github.com/YOUR_USERNAME/fb-rental-tracker-standalone.git
cd fb-rental-tracker-standalone

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure

```bash
cp config.example.json config.json
cp .env.example .env
```

Edit `config.json`:
- `group_urls` — paste your Facebook group URL(s)
- `budget_ideal_min` / `budget_ideal_max` — your monthly budget in ₹
- `budget_hard_min` / `budget_hard_max` — outer limits (auto-filter posts outside this)
- `office_location` — your office area for commute ranking

Edit `.env`:
```
MOONSHOT_API_KEY=your_key_here
```

---

## Usage

### Run a scrape (last 24 hours)
```bash
python run.py
```

### Custom look-back window
```bash
python run.py --hours 48
```

### Re-analyze without re-scraping
```bash
python run.py --analyze-only   # re-run Kimi K2 extraction on existing raw_posts.json
python run.py --score-only     # re-score existing extracted_posts.json
```

### Fix broken selectors (if scraper returns 0 posts)
```bash
python bootstrap_selectors.py
```
This opens Chrome, lets you log in, then the agent probes the live FB DOM and rewrites `selectors.json`.

---

## What it produces

`listings.xlsx` with these columns:

| Column | Description |
|--------|-------------|
| Match Score | 0–100 rank (sorted descending) |
| Post Link | Hyperlink to the original post |
| Society / Building | Building name |
| Area / Locality | Neighbourhood |
| Commute Estimate | Same area / Close / Moderate / Far |
| Flat Type | 2BHK / 3BHK / etc. |
| Room Type | Master / Single / Shared / etc. |
| Rent / Maintenance / Total | Monthly costs |
| Broker Flag | None / Doubt / Suspected / Likely (colour-coded) |
| **Status** | Dropdown: Visited / Interested / Rejected / Shortlisted |
| **Notes** | Your notes |
| **Feedback** | Write corrections here; edit `prompts/extractor.md` to tune |

---

## Scoring (0–100)

| Component | Max | Logic |
|-----------|-----|-------|
| Budget fit | 30 | Full score if within ideal range; scales to 0 at hard limits |
| Commute | 25 | Same area=25, Close <5km=18, Moderate=12, Far=5 |
| Gated community | 15 | Yes=15, Unknown=8, No=0 |
| Broker confidence | 15 | None=15, Doubt=9, Suspected=4, Likely=0 |
| Room type match | 10 | Exact=10, close=5, mismatch=0 |
| Soft warnings | 5 | -2.5 if veg only; -2.5 if no bachelors |

---

## Tuning

- **Extraction quality**: Edit `prompts/extractor.md` — add examples, adjust field definitions
- **Selector recovery**: Edit `prompts/selector_discovery.md` to guide DOM probing
- **Scoring weights**: Edit `score.py` directly (pure Python, no LLM involved)
- **Swap models**: Change `models.extractor.id` in `config.json` to any OpenAI-compatible model

---

## Cost

Typical run (~20 posts × ~800 tokens each):
- Kimi K2: ~16k input tokens ≈ **< $0.02 per run**

---

## License

MIT
