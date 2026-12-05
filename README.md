# Product Hunt Launch Radar

A small command-line tool that pulls a day's top [Product Hunt](https://www.producthunt.com/) launches through the official GraphQL API, then uses the [Grok API](https://docs.x.ai/) (xAI) to assign each one to a category. The result is a daily digest: the overall top 10, plus the top 3 products in each category.

The goal is to follow Product Hunt day by day, by category — for example, the day's top AI products, top design products, and so on — rather than to score launches or draft outreach.

This project is for personal, non-commercial use. See [Usage terms](#usage-terms).

## What it does

1. Asks Product Hunt's GraphQL v2 API for the day's top launches (default: 10, ordered by votes). The day is measured in Pacific Time (`America/Los_Angeles`), which is how Product Hunt's daily leaderboard is scoped. If Product Hunt returns a `dailyRank` for every post, that rank is used for position.
2. Sends each launch to Grok over xAI's OpenAI-compatible Chat Completions API (`https://api.x.ai/v1/chat/completions`) and asks for structured JSON: a category from a fixed list, and one short line on what the product is and why it fits that category.
3. Writes a Markdown and/or JSON digest:
   - the overall top 10
   - up to 3 products per category, ordered by their Product Hunt position that day

Default categories are `AI`, `Design`, `Developer Tools`, `Productivity`, `Marketing`, and `Other`. You can change the list with `--categories` or `PH_RADAR_CATEGORIES`.

Optional: `--days N` walks backward from `--date`, saves each day as JSON, and adds a short category-trends table so you can compare how the top list split across categories over time.

## Demo output

The report in [`examples/`](examples/) was generated with `--dry-run`. It uses **invented fixture products and mocked Grok-style classifications**. Those products are **not real Product Hunt launches**. Live runs replace the fixtures with that day's actual top posts and with output from the Grok API.

A dry-run digest is labeled up front:

```markdown
# Product Hunt Launch Radar — 2026-01-15

> **SAMPLE DATA — this report was generated in dry-run / fixture mode. The products below are invented examples for offline demos. They are not real Product Hunt launches.**

## Today's top 10

| # | Product | Votes | Category | Tagline |
| ---: | --- | ---: | --- | --- |
| 1 | Northstar Inbox | 214 | Productivity | A focused email client that turns your inbox into a daily briefing |
| 2 | Claymore CLI | 167 | Developer Tools | Turn messy logs into a readable timeline in your terminal |

## Top 3 by category

### Productivity
1. [Northstar Inbox](https://example.com/producthunt/northstar-inbox) (PH #1, 214 votes) — An email client that collapses overnight mail into a morning brief, so it belongs with tools that cut daily busywork.

Launch data from [Product Hunt](https://www.producthunt.com/). This project is for personal, non-commercial use and is not affiliated with Product Hunt.
```

See the full sample files:

- [examples/sample-report.md](examples/sample-report.md)
- [examples/sample-report.json](examples/sample-report.json)

A two-day dry-run with trends is in [examples/sample-trends.md](examples/sample-trends.md).

## How Grok is used

Each launch is sent as its own Chat Completions request.

- **Endpoint:** `POST https://api.x.ai/v1/chat/completions`
- **Default model:** `grok-4.7` (override with `--model` or `XAI_MODEL`)
- **Structured output:** `response_format` is a JSON Schema named `launch_classification`. If a server rejects that schema format with HTTP 400, the client retries once with `{ "type": "json_object" }`.
- **What Grok returns for each product:**
  - `category` — one label from the configured list
  - `blurb` — one short line: what the product is, and why that category is the right bucket, based only on the Product Hunt fields

The tool never sends your Product Hunt token to xAI, and never sends your xAI key to Product Hunt.

## Setup

Python 3.10 or newer. There are no third-party runtime dependencies.

```bash
git clone https://github.com/byalelxai/ph-launch-radar.git
cd ph-launch-radar

python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate

pip install -e .

cp .env.example .env
# then edit .env and add your own keys
```

You can also run it without installing:

```bash
PYTHONPATH=src python3 -m ph_launch_radar --dry-run
```

## Environment variables

Copy [`.env.example`](.env.example) to `.env`. The `.env` file is gitignored. **Never commit real keys.** Each person who runs a live digest should use their own Product Hunt developer token.

| Variable | Required for live runs | Description |
| --- | --- | --- |
| `XAI_API_KEY` | Yes | API key from [the xAI console](https://console.x.ai/) |
| `PRODUCT_HUNT_TOKEN` | Yes | Your own developer token from a [Product Hunt API application](https://www.producthunt.com/v2/oauth/applications). A developer token is enough; you do not need the full OAuth user flow for public posts. |
| `XAI_MODEL` | No | Defaults to `grok-4.7` |
| `PH_RADAR_CATEGORIES` | No | Comma-separated category list. `Other` is added if you leave it out. |
| `XAI_API_BASE` | No | Defaults to `https://api.x.ai/v1` |
| `PRODUCT_HUNT_API_URL` | No | Defaults to `https://api.producthunt.com/v2/api/graphql` |

`--dry-run` does not need any keys.

## Usage

```bash
# Offline demo (no API keys, sample data only)
ph-launch-radar --dry-run --date 2026-01-15 --out examples/sample-report.md

# Today's top 10, printed as markdown
ph-launch-radar

# A specific day, Markdown + JSON
ph-launch-radar --date 2026-12-05 --out digest --format both

# Two sample days plus a category-trends table (saves daily JSON)
ph-launch-radar --dry-run --date 2026-01-15 --days 2 --history-dir history --out examples/sample-trends.md

# Custom categories
ph-launch-radar --categories "AI,Design,Developer Tools,Productivity,Marketing,Other"
```

Useful flags:

| Flag | Meaning |
| --- | --- |
| `--date YYYY-MM-DD` | Product Hunt calendar day in Pacific Time. Defaults to today in that zone; dry-run defaults to the latest sample day. |
| `--limit N` | How many of the day's top launches to include (default: 10). |
| `--per-category N` | How many products to list in each category (default: 3). |
| `--categories LIST` | Comma-separated category labels. |
| `--order VOTES\|RANKING\|NEWEST` | Product Hunt sort order (default: `VOTES`). |
| `--days N` | Consecutive days ending on `--date`. When N is greater than 1, daily JSON is saved under `--history-dir` (default: `./history`) and the digest includes a trends table. |
| `--history-dir DIR` | Where to save `YYYY-MM-DD.json` files. |
| `--out PATH` | Write a file. `.md` / `.json` pick the format. |
| `--format md\|json\|both\|auto` | `auto` follows the `--out` extension. |
| `--dry-run` | Use built-in fixtures. No network calls. |
| `--model NAME` | Grok model id. |

Exit codes: `0` success, `2` usage / missing keys, `1` runtime error.

## Usage terms

The [Product Hunt API documentation](https://api.producthunt.com/v2/docs) says the API must not be used for commercial purposes. If you want to use it for a business, Product Hunt asks you to contact [hello@producthunt.com](mailto:hello@producthunt.com). The docs also ask that applications include attribution linking back to Product Hunt.

This project follows those terms as follows:

- It is intended for **personal, non-commercial** use. It is not a Product Hunt product and is not affiliated with Product Hunt.
- Each person who runs a live digest should create their **own** Product Hunt API application and use their **own** developer token. Do not share or commit tokens.
- Every generated report includes a line that credits Product Hunt and links to [https://www.producthunt.com/](https://www.producthunt.com/).

If those terms change, follow the official docs, not this README.

## Tests

Tests are offline. They use fixtures and a fake HTTP layer, so they do not need API keys and do not call Product Hunt or xAI.

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

Or, after `pip install -e .`:

```bash
python3 -m unittest discover -s tests -v
```

## Project layout

```
ph-launch-radar/
  src/ph_launch_radar/      # CLI and library
    fixtures/               # Invented sample posts + mocked classifications
  examples/                 # Sample digests (labeled as sample data)
  tests/
  .env.example
  LICENSE                   # MIT, Copyright (c) 2026 Aleksandar Blazhev
```

## License

[MIT](LICENSE) © 2026 Aleksandar Blazhev
