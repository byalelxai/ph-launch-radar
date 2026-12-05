"""Command-line interface for Product Hunt Launch Radar."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ph_launch_radar import __version__
from ph_launch_radar.config import (
    DEFAULT_LIMIT,
    DEFAULT_MODEL,
    Settings,
    missing_keys_message,
)
from ph_launch_radar.dates import parse_iso_date, today_in_ph_tz
from ph_launch_radar.radar import build_report
from ph_launch_radar.report import render_json, render_markdown, resolve_output_paths, write_reports

ORDERS = ("RANKING", "VOTES", "NEWEST")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ph-launch-radar",
        description=(
            "Pull a day's Product Hunt launches and use the Grok API "
            "to categorize, score, summarize, and draft maker outreach."
        ),
    )
    parser.add_argument(
        "--date",
        metavar="YYYY-MM-DD",
        help="Product Hunt calendar day in Pacific Time (default: today in America/Los_Angeles).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"Maximum number of launches to include (default: {DEFAULT_LIMIT}).",
    )
    parser.add_argument(
        "--out",
        metavar="PATH",
        help="Write a report to PATH. .md or .json selects the format; omit to print markdown on stdout.",
    )
    parser.add_argument(
        "--format",
        dest="fmt",
        choices=("md", "json", "both", "auto"),
        default="auto",
        help="Output format. auto (default) follows the --out extension, or markdown on stdout.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Use built-in sample fixtures. Makes no Product Hunt or Grok API calls.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"Grok model id (default: {DEFAULT_MODEL}, or XAI_MODEL if set).",
    )
    parser.add_argument(
        "--order",
        default="RANKING",
        choices=ORDERS,
        help="Product Hunt posts order (default: RANKING).",
    )
    parser.add_argument(
        "--fixtures",
        metavar="DIR",
        help="Directory containing sample_posts.json and sample_analyses.json (dry-run only).",
    )
    parser.add_argument(
        "--env-file",
        metavar="PATH",
        help="Optional path to a .env file (default: ./.env if present).",
    )
    parser.add_argument("--version", action="version", version=f"ph-launch-radar {__version__}")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        day = parse_iso_date(args.date) if args.date else today_in_ph_tz()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.limit < 1:
        print("error: --limit must be at least 1", file=sys.stderr)
        return 2

    try:
        destinations = resolve_output_paths(args.out, args.fmt)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    fixtures_dir = Path(args.fixtures) if args.fixtures else None
    if fixtures_dir and not args.dry_run:
        print("error: --fixtures can only be used with --dry-run", file=sys.stderr)
        return 2

    env_file = Path(args.env_file) if args.env_file else None
    settings = Settings.from_env(env_file)
    if not args.dry_run:
        missing = settings.missing_live_keys()
        if missing:
            print(missing_keys_message(missing), file=sys.stderr)
            return 2

    try:
        report = build_report(
            day,
            limit=args.limit,
            dry_run=args.dry_run,
            settings=settings,
            model=args.model,
            order=args.order,
            fixtures_dir=fixtures_dir,
        )
    except Exception as exc:  # noqa: BLE001 — CLI should surface a short error
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if destinations is None:
        stream = render_json(report) if args.fmt == "json" else render_markdown(report)
        sys.stdout.write(stream)
        return 0

    written = write_reports(report, destinations)
    for path in written:
        print(f"Wrote {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
