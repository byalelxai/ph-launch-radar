"""Markdown and JSON report rendering."""

from __future__ import annotations

import json
from pathlib import Path

from ph_launch_radar.models import AnalyzedLaunch, RadarReport

SAMPLE_BANNER = (
    "SAMPLE DATA — this report was generated in dry-run / fixture mode. "
    "The products below are invented examples for offline demos. "
    "They are not real Product Hunt launches."
)


def render_markdown(report: RadarReport) -> str:
    lines: list[str] = ["# Product Hunt Launch Radar", ""]
    if report.sample_data or report.dry_run:
        lines.extend([f"> **{SAMPLE_BANNER}**", ""])

    lines.extend(
        [
            f"- **Day:** {report.date} ({report.timezone})",
            f"- **Window:** `{report.posted_after}` → `{report.posted_before}`",
            f"- **Launches:** {len(report.launches)}"
            + (f" (limit {report.limit})" if report.limit else ""),
            f"- **Grok model:** `{report.model}`",
            f"- **Mode:** {'dry-run (fixtures, no API calls)' if report.dry_run else 'live APIs'}",
            "",
        ]
    )
    for note in report.notes:
        lines.append(f"- {note}")
    if report.notes:
        lines.append("")

    if not report.launches:
        lines.extend(["No launches found for this day.", ""])
        return "\n".join(lines)

    ranked = sorted(
        report.launches,
        key=lambda item: (-item.analysis.interest_score, item.launch.name.lower()),
    )
    lines.extend(["## Ranked by interest score", "", _scoreboard(ranked), ""])

    for index, item in enumerate(ranked, start=1):
        lines.extend(_launch_section(index, item))
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_json(report: RadarReport) -> str:
    payload = report.to_dict()
    if report.sample_data or report.dry_run:
        payload["disclaimer"] = SAMPLE_BANNER
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def write_reports(report: RadarReport, destinations: list[Path]) -> list[Path]:
    written: list[Path] = []
    for path in destinations:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() == ".json":
            path.write_text(render_json(report), encoding="utf-8")
        else:
            path.write_text(render_markdown(report), encoding="utf-8")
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


def _scoreboard(items: list[AnalyzedLaunch]) -> str:
    rows = ["| Score | Product | Category | Tagline |", "| ---: | --- | --- | --- |"]
    for item in items:
        launch = item.launch
        name = _md_link(launch.name, launch.url)
        tagline = _cell(launch.tagline)
        rows.append(
            f"| {item.analysis.interest_score}/10 | {name} | {_cell(item.analysis.category)} | {tagline} |"
        )
    return "\n".join(rows)


def _launch_section(index: int, item: AnalyzedLaunch) -> list[str]:
    launch = item.launch
    analysis = item.analysis
    title = launch.name
    if launch.url:
        title = f"[{launch.name}]({launch.url})"
    lines = [
        f"## {index}. {title}",
        "",
        f"{launch.tagline}" if launch.tagline else "",
        "",
        f"- **Interest:** {analysis.interest_score}/10 — {analysis.interest_reason}",
        f"- **Category:** {analysis.category}",
    ]
    if launch.topics:
        lines.append(f"- **Topics:** {', '.join(launch.topics)}")
    if launch.makers:
        makers = ", ".join(_maker_label(m) for m in launch.makers)
        lines.append(f"- **Makers:** {makers}")
    if launch.website:
        lines.append(f"- **Website:** {launch.website}")
    lines.append(f"- **Votes / comments:** {launch.votes_count} / {launch.comments_count}")
    lines.extend(
        [
            "",
            "### Summary",
            "",
            analysis.summary,
            "",
            "### Outreach draft",
            "",
            analysis.outreach_note,
        ]
    )
    return [line for line in lines if line is not None]


def _maker_label(maker: object) -> str:
    name = getattr(maker, "name", "Maker")
    handle = getattr(maker, "handle", None)
    url = getattr(maker, "url", None)
    label = f"{name} ({handle})" if handle else name
    if url:
        return f"[{label}]({url})"
    return label


def _md_link(text: str, url: str | None) -> str:
    if url:
        return f"[{_cell(text)}]({url})"
    return _cell(text)


def _cell(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()
