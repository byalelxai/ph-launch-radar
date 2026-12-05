"""Command-line interface for Product Hunt Launch Radar."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ph_launch_radar import __version__
from ph_launch_radar.config import (
    DEFAULT_LIMIT,
    DEFAULT_MAX_CATEGORIES,
    DEFAULT_MODEL,
    DEFAULT_ORDER,
    DEFAULT_PER_CATEGORY,
    Settings,
    missing_keys_message,
    parse_category_list,
)
from ph_launch_radar.dates import date_range_ending, parse_iso_date, today_in_ph_tz
from ph_launch_radar.fixtures import latest_fixture_date
from ph_launch_radar.history import build_trends, save_daily
from ph_launch_radar.radar import build_report, resolve_dry_run_dates
from ph_launch_radar.report import render_json, render_markdown, resolve_output_paths, write_reports

ORDERS = ("VOTES", "RANKING", "NEWEST")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ph-launch-radar",
        description=(
            "Pull a day's top Product Hunt launches and use the Grok API "
            "to merge their official topics into readable category groups."
        ),
    )
    parser.add_argument(
        "--date",
        metavar="YYYY-MM-DD",
        help="Product Hunt calendar day in Pacific Time (default: today in America/Los_Angeles; dry-run defaults to the latest sample day).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=DEFAULT_LIMIT,
        help=f"How many of the day's top launches to include (default: {DEFAULT_LIMIT}).",
    )
    parser.add_argument(
        "--per-category",
        type=int,
        default=DEFAULT_PER_CATEGORY,
        dest="per_category",
        help=f"How many products to list in each category (default: {DEFAULT_PER_CATEGORY}).",
    )
    parser.add_argument(
        "--categories",
        metavar="LIST",
        help="Optional comma-separated override list (or PH_RADAR_CATEGORIES). By default, categories are derived from each day's Product Hunt topics. Other is added if you set a list and omit it.",
    )
    parser.add_argument(
        "--max-categories",
        type=int,
        default=None,
        dest="max_categories",
        help=f"How many categories a product may appear under when its topics span groups (default: {DEFAULT_MAX_CATEGORIES}).",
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
        "--days",
        type=int,
        default=1,
        help="How many consecutive days to include, ending on --date (default: 1). Saves each day as JSON when --history-dir is set or when this is greater than 1.",
    )
    parser.add_argument(
        "--history-dir",
        metavar="DIR",
        help="Directory for daily JSON files (default: ./history when --days is greater than 1).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help=f"Grok model id (default: {DEFAULT_MODEL}, or XAI_MODEL if set).",
    )
    parser.add_argument(
        "--order",
        default=DEFAULT_ORDER,
        choices=ORDERS,
        help=f"Product Hunt posts order (default: {DEFAULT_ORDER}).",
    )
    parser.add_argument(
        "--fixtures",
        metavar="DIR",
        help="Directory containing sample_posts.json and sample_classifications.json (dry-run only).",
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

    fixtures_dir = Path(args.fixtures) if args.fixtures else None
    if fixtures_dir and not args.dry_run:
        print("error: --fixtures can only be used with --dry-run", file=sys.stderr)
        return 2

    try:
        if args.date:
            end_day = parse_iso_date(args.date)
        elif args.dry_run:
            end_day = parse_iso_date(latest_fixture_date(fixtures_dir))
        else:
            end_day = today_in_ph_tz()
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.limit < 1:
        print("error: --limit must be at least 1", file=sys.stderr)
        return 2
    if args.per_category < 1:
        print("error: --per-category must be at least 1", file=sys.stderr)
        return 2
    if args.days < 1:
        print("error: --days must be at least 1", file=sys.stderr)
        return 2
    if args.max_categories is not None and args.max_categories < 1:
        print("error: --max-categories must be at least 1", file=sys.stderr)
        return 2

    try:
        destinations = resolve_output_paths(args.out, args.fmt)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    env_file = Path(args.env_file) if args.env_file else None
    settings = Settings.from_env(env_file)
    if not args.dry_run:
        missing = settings.missing_live_keys()
        if missing:
            print(missing_keys_message(missing), file=sys.stderr)
            return 2

    categories = parse_category_list(args.categories) if args.categories else settings.categories
    max_categories = args.max_categories if args.max_categories is not None else settings.max_categories
    history_dir = Path(args.history_dir) if args.history_dir else (Path("history") if args.days > 1 else None)

    requested_days = date_range_ending(end_day, args.days)
    extra_notes: tuple[str, ...] = ()
    if args.dry_run and args.days > 1:
        requested_days, extra_notes = resolve_dry_run_dates(requested_days, fixtures_dir)

    reports = []
    try:
        for day in requested_days:
            report = build_report(
                day,
                limit=args.limit,
                dry_run=args.dry_run,
                settings=settings,
                model=args.model,
                order=args.order,
                categories=categories,
                per_category=args.per_category,
                max_categories=max_categories,
                fixtures_dir=fixtures_dir,
            )
            if extra_notes:
                report.notes = report.notes + extra_notes
                extra_notes = ()
            if history_dir is not None:
                saved = save_daily(history_dir, report)
                print(f"Saved {saved}", file=sys.stderr)
            reports.append(report)
    except Exception as exc:  # noqa: BLE001 — CLI should surface a short error
        print(f"error: {exc}", file=sys.stderr)
        return 1

    latest = reports[-1]
    trends = build_trends(reports) if len(reports) > 1 else None
    if latest.usage:
        parts = []
        if latest.usage.get("prompt_tokens") is not None:
            parts.append(f"{latest.usage['prompt_tokens']} prompt")
        if latest.usage.get("completion_tokens") is not None:
            parts.append(f"{latest.usage['completion_tokens']} completion")
        if latest.usage.get("total_tokens") is not None:
            parts.append(f"{latest.usage['total_tokens']} total")
        print("Grok usage: " + ", ".join(parts) + " tokens", file=sys.stderr)

    if destinations is None:
        stream = (
            render_json(latest, trends=trends)
            if args.fmt == "json"
            else render_markdown(latest, trends=trends)
        )
        sys.stdout.write(stream)
        return 0

    written = write_reports(latest, destinations, trends=trends)
    for path in written:
        print(f"Wrote {path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
