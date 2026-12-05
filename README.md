# Product Hunt Launch Radar

A small command-line tool that pulls a day's new [Product Hunt](https://www.producthunt.com/) launches through the official GraphQL API, then uses the [Grok API](https://docs.x.ai/) (xAI) to categorize each product, score how interesting it is, write a short summary, and draft a friendly outreach note to the maker.

It is meant to be useful on its own — a daily briefing for launch outreach — and is built so the Grok integration is real, not a stub.

## What it does

1. Asks Product Hunt's GraphQL v2 API for posts published on a given calendar day. The day is measured in Pacific Time (`America/Los_Angeles`), which is how Product Hunt's daily leaderboard is scoped.
2. Sends each launch to Grok over xAI's OpenAI-compatible Chat Completions API (`https://api.x.ai/v1/chat/completions`), asking for structured JSON.
3. Writes a Markdown and/or JSON report: a scoreboard ranked by interest, then a short summary and outreach draft for every product.

No emails are sent. Outreach notes are drafts for you to review and send yourself.

## Demo output

The report in [`examples/`](examples/) was generated with `--dry-run`. It uses **invented fixture products and mocked Grok-style responses**. Those products are **not real Product Hunt launches**. Live runs replace the fixtures with that day's actual posts and with output from the Grok API.

A dry-run report is labeled up front:

```markdown
# Product Hunt Launch Radar

> **SAMPLE DATA — this report was generated in dry-run / fixture mode. The products below are invented examples for offline demos. They are not real Product Hunt launches.**

- **Day:** 2026-01-15 (America/Los_Angeles)
- **Launches:** 3
- **Mode:** dry-run (fixtures, no API calls)

## Ranked by interest score

| Score | Product | Category | Tagline |
| ---: | --- | --- | --- |
| 8/10 | Northstar Inbox | Productivity | A focused email client that turns your inbox into a daily briefing |
| 7/10 | Claymore CLI | Developer Tools | Turn messy logs into a readable timeline in your terminal |
| 6/10 | Meadow Calendar | Productivity | A calm shared calendar for small teams who hate status meetings |
```

See the full sample files:

- [examples/sample-report.md](examples/sample-report.md)
- [examples/sample-report.json](examples/sample-report.json)

## How Grok is used

Each launch is sent as its own Chat Completions request.

- **Endpoint:** `POST https://api.x.ai/v1/chat/completions`
- **Default model:** `grok-4.7` (override with `--model` or `XAI_MODEL`)
- **Structured output:** `response_format` is a JSON Schema named `launch_analysis`. If a server rejects that schema format with HTTP 400, the client retries once with `{ "type": "json_object" }`.
- **What Grok returns for each product:**
  - `category` — one of a fixed list (AI, Developer Tools, Productivity, Design, Marketing, SaaS, Consumer, Infrastructure, Health, Finance, Education, Other)
  - `interest_score` — integer 0–10, with a short reason
  - `summary` — 1–3 sentences, based only on the Product Hunt fields
  - `outreach_note` — a short, specific note you could send the maker. The prompt tells Grok not to invent usage, relationships, or a sales pitch.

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
# then edit .env and add your keys
```

You can also run it without installing:

```bash
PYTHONPATH=src python3 -m ph_launch_radar --dry-run
```

## Environment variables

Copy [`.env.example`](.env.example) to `.env`. The `.env` file is gitignored. **Never commit real keys.**

| Variable | Required for live runs | Description |
| --- | --- | --- |
| `XAI_API_KEY` | Yes | API key from [the xAI console](https://console.x.ai/) |
| `PRODUCT_HUNT_TOKEN` | Yes | Developer token from a [Product Hunt API application](https://www.producthunt.com/v2/oauth/applications). A developer token is enough; you do not need the full OAuth user flow for public posts. |
| `XAI_MODEL` | No | Defaults to `grok-4.7` |
| `XAI_API_BASE` | No | Defaults to `https://api.x.ai/v1` |
| `PRODUCT_HUNT_API_URL` | No | Defaults to `https://api.producthunt.com/v2/api/graphql` |

`--dry-run` does not need any keys.

## Usage

```bash
# Offline demo (no API keys, sample data only)
ph-launch-radar --dry-run --date 2026-01-15 --out examples/sample-report.md

# Today's Product Hunt day (Pacific Time), printed as markdown
ph-launch-radar

# A specific day, capped at 20 launches, Markdown + JSON
ph-launch-radar --date 2026-12-05 --limit 20 --out report --format both

# JSON only
ph-launch-radar --date 2026-12-05 --out report.json
```

Useful flags:

| Flag | Meaning |
| --- | --- |
| `--date YYYY-MM-DD` | Product Hunt calendar day in Pacific Time. Defaults to today in that zone. |
| `--limit N` | Maximum launches (default: 20). |
| `--out PATH` | Write a file. `.md` / `.json` pick the format. |
| `--format md\|json\|both\|auto` | `auto` follows the `--out` extension. |
| `--dry-run` | Use built-in fixtures. No network calls. |
| `--model NAME` | Grok model id. |
| `--order RANKING\|VOTES\|NEWEST` | Product Hunt sort order (default: `RANKING`). |

Exit codes: `0` success, `2` usage / missing keys, `1` runtime error.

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
    fixtures/               # Invented sample posts + mocked analyses
  examples/                 # Sample reports (labeled as sample data)
  tests/
  .env.example
  LICENSE                   # MIT, Copyright (c) 2026 Aleksandar Blazhev
```

## License

[MIT](LICENSE) © 2026 Aleksandar Blazhev
