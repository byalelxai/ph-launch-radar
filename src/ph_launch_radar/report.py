"""Markdown and JSON report rendering."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from ph_launch_radar.config import ATTRIBUTION_MARKDOWN, PRODUCT_HUNT_HOME
from ph_launch_radar.models import ClassifiedLaunch, RadarReport

if TYPE_CHECKING:
    from ph_launch_radar.history import TrendSummary

SAMPLE_BANNER = (
    "SAMPLE DATA — this report was generated in dry-run / fixture mode. "
    "The products below are invented examples for offline demos. "
    "They are not real Product Hunt launches."
)


def render_markdown(
    report: RadarReport,
    trends: TrendSummary | None = None,
) -> str:
    lines: list[str] = [f"# Product Hunt Launch Radar — {report.date}", ""]
    if not (report.sample_data or report.dry_run):
        lines.extend(
            [
                (
                    f"This is a real run for {report.date}, using Grok model `{report.model}`. "
                    "Launch data comes from the Product Hunt API."
                ),
                "",
            ]
        )
    if report.snapshot_label and not report.day_complete:
        lines.extend(
            [
                (
                    f"> **Snapshot** taken at {report.snapshot_label}"
                    + (f" (`{report.snapshot_at}`)." if report.snapshot_at else ".")
                    + " This Product Hunt day is still in progress and ends at midnight Pacific Time "
                    "(10:00 in Europe/Sofia the following morning). Votes and ranks may still change."
                ),
                "",
            ]
        )
    if trends and trends.days > 1:
        lines = [f"# Product Hunt Launch Radar — {trends.start} to {trends.end}", ""]
        if report.sample_data or report.dry_run or trends.sample_data:
            lines.extend([f"> **{SAMPLE_BANNER}**", ""])
        lines.extend(_trends_section(trends))
        lines.extend([f"## Daily digest — {report.date}", ""])
        if report.sample_data or report.dry_run:
            # Banner already shown at the top for multi-day sample runs.
            pass
    elif report.sample_data or report.dry_run:
        lines.extend([f"> **{SAMPLE_BANNER}**", ""])

    lines.extend(_meta_lines(report))
    for note in report.notes:
        lines.append(f"- {note}")
    if report.notes:
        lines.append("")

    if not report.launches:
        lines.extend(["No launches found for this day.", "", ATTRIBUTION_MARKDOWN, ""])
        return "\n".join(lines).rstrip() + "\n"

    ranked = report.ranked()
    lines.extend(["## Today's top 10" if report.limit == 10 else f"## Today's top {report.limit}", ""])
    lines.extend([_top_table(ranked), ""])

    if report.category_groups:
        lines.extend(["## Topic groups", ""])
        if report.override_categories:
            lines.append(
                "Product Hunt topics were mapped onto an optional override list: "
                + ", ".join(report.override_categories)
                + "."
            )
        else:
            lines.append(
                "Grok merged the day's official Product Hunt topics into these readable groups."
            )
        lines.append("")
        for group in report.category_groups:
            topic_list = ", ".join(group.topics) if group.topics else "(none)"
            lines.append(f"- **{group.category}:** {topic_list}")
        lines.append("")

    extra = ""
    if report.max_categories > 1:
        extra = (
            f" A product may appear in up to {report.max_categories} categories "
            "when its Product Hunt topics span more than one group."
        )
    lines.extend(
        [
            f"## Top {report.per_category} by category",
            "",
            "Only categories that appear in this day's list are shown. "
            "Within each category, products are ordered by their Product Hunt position. "
            f"Up to {report.per_category} are listed."
            + extra,
            "",
        ]
    )
    for category, items in report.by_category():
        lines.append(f"### {category}")
        lines.append("")
        for index, item in enumerate(items, start=1):
            lines.append(_category_line(index, item))
        lines.append("")

    lines.extend([ATTRIBUTION_MARKDOWN, ""])
    return "\n".join(lines).rstrip() + "\n"


def render_json(
    report: RadarReport,
    trends: TrendSummary | None = None,
) -> str:
    if trends and trends.days > 1:
        payload: dict = {
            "start": trends.start,
            "end": trends.end,
            "trends": trends.to_dict(),
            "latest": report.to_dict(),
        }
        if report.sample_data or report.dry_run or trends.sample_data:
            payload["disclaimer"] = SAMPLE_BANNER
            payload["sample_data"] = True
        payload["attribution"] = report.to_dict()["attribution"]
        payload["attribution_url"] = PRODUCT_HUNT_HOME
        return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"

    payload = report.to_dict()
    if report.sample_data or report.dry_run:
        payload["disclaimer"] = SAMPLE_BANNER
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def write_reports(
    report: RadarReport,
    destinations: list[Path],
    trends: TrendSummary | None = None,
) -> list[Path]:
    written: list[Path] = []
    for path in destinations:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() == ".json":
            path.write_text(render_json(report, trends=trends), encoding="utf-8")
        else:
            path.write_text(render_markdown(report, trends=trends), encoding="utf-8")
        written.append(path)
    return written


def resolve_output_paths(out: str | None, fmt: str) -> list[Path] | None:
    """Return output files, or None to print markdown on stdout.

    fmt is one of: md, json, both, auto.
    auto uses the --out extension, or md on stdout when --out is omitted.
    """
    if not out:
        if fmt == "json":
            raise ValueError("Writing JSON requires --out PATH (stdout is markdown).")
        return None

    path = Path(out)
    suffix = path.suffix.lower()
    effective = fmt
    if fmt == "auto":
        if suffix == ".json":
            effective = "json"
        elif suffix in {".md", ".markdown"}:
            effective = "md"
        else:
            effective = "both"

    if effective == "md":
        return [path if suffix else path.with_suffix(".md")]
    if effective == "json":
        return [path if suffix == ".json" else path.with_suffix(".json")]
    if effective == "both":
        stem = path.with_suffix("") if suffix in {".md", ".markdown", ".json"} else path
        return [stem.with_suffix(".md"), stem.with_suffix(".json")]
    raise ValueError(f"Unknown format: {fmt}")


def _meta_lines(report: RadarReport) -> list[str]:
    scope = f"Top {report.limit} by {report.order.lower()}"
    if report.override_categories:
        source = "optional override list, mapped from Product Hunt topics"
    else:
        source = "derived from Product Hunt topics, normalized by Grok"
    categories = ", ".join(report.categories) or "(none)"
    lines = [
        f"- **Day:** {report.date} ({report.timezone})",
        f"- **Window:** `{report.posted_after}` → `{report.posted_before}`",
        f"- **Scope:** {scope} ({len(report.launches)} launches)",
        f"- **Categories:** {categories} ({source})",
        f"- **Max categories per product:** {report.max_categories}",
        f"- **Grok model:** `{report.model}`",
        f"- **Mode:** {'dry-run (fixtures, no API calls)' if report.dry_run else 'live APIs'}",
    ]
    if report.usage:
        lines.append(f"- **Grok usage:** {_usage_label(report.usage)}")
    if report.snapshot_label and not report.day_complete:
        lines.append(f"- **Snapshot:** {report.snapshot_label} (votes still changing)")
    lines.append("")
    return lines


def _top_table(items: list[ClassifiedLaunch]) -> str:
    rows = [
        "| # | Product | Votes | Category | Topics | Tagline |",
        "| ---: | --- | ---: | --- | --- | --- |",
    ]
    for item in items:
        launch = item.launch
        name = _md_link(launch.name, launch.url)
        rows.append(
            f"| {item.position} | {name} | {launch.votes_count} | {_cell(_category_label(item))} | {_cell(_topics_label(launch.topics))} | {_cell(launch.tagline)} |"
        )
    return "\n".join(rows)


def _category_line(index: int, item: ClassifiedLaunch) -> str:
    launch = item.launch
    name = _md_link(launch.name, launch.url)
    topics = _topics_label(launch.topics)
    topic_bit = f"; topics: {topics}" if topics else ""
    return (
        f"{index}. {name} (PH #{item.position}, {launch.votes_count} votes{topic_bit}) — "
        f"{item.classification.blurb}"
    )


def _category_label(item: ClassifiedLaunch) -> str:
    cats = item.classification.categories
    if len(cats) > 1:
        return f"{cats[0]} (+{', '.join(cats[1:])})"
    return item.classification.category


def _topics_label(topics: tuple[str, ...]) -> str:
    return ", ".join(topics)


def _trends_section(trends: TrendSummary) -> list[str]:
    dates = _trend_dates(trends)
    header = "| Category | " + " | ".join(dates) + " |"
    divider = "| --- | " + " | ".join(["---:" for _ in dates]) + " |"
    rows = [header, divider]
    for category in trends.categories:
        cells = [str(trends.counts.get(category, {}).get(day, 0)) for day in dates]
        if not any(int(cell) > 0 for cell in cells):
            continue
        rows.append("| " + " | ".join([category, *cells]) + " |")
    return [
        "## Category trends",
        "",
        "How many of each day's top list landed in each category. Category names come from that day's Product Hunt topics (normalized). A product counted in two categories is counted in both.",
        "",
        *rows,
        "",
    ]


def _trend_dates(trends: TrendSummary) -> list[str]:
    dates: list[str] = []
    for counts in trends.counts.values():
        for day in counts:
            if day not in dates:
                dates.append(day)
    return sorted(dates)


def _md_link(text: str, url: str | None) -> str:
    if url:
        return f"[{_cell(text)}]({url})"
    return _cell(text)


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def _usage_label(usage: dict) -> str:
    prompt = usage.get("prompt_tokens")
    completion = usage.get("completion_tokens")
    total = usage.get("total_tokens")
    parts: list[str] = []
    if prompt is not None:
        parts.append(f"{prompt} prompt tokens")
    if completion is not None:
        parts.append(f"{completion} completion tokens")
    if total is not None:
        parts.append(f"{total} total")
    details = usage.get("completion_tokens_details") or {}
    reasoning = usage.get("reasoning_tokens") or details.get("reasoning_tokens")
    if reasoning:
        parts.append(f"{reasoning} reasoning")
    return ", ".join(str(part) for part in parts) if parts else "available"
