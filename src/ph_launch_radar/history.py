"""Save daily digest JSON and compare category counts over time."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ph_launch_radar.config import ATTRIBUTION_LINE, PRODUCT_HUNT_HOME
from ph_launch_radar.models import RadarReport
from ph_launch_radar.report import render_json


@dataclass(frozen=True)
class TrendSummary:
    start: str
    end: str
    days: int
    categories: tuple[str, ...]
    counts: dict[str, dict[str, int]]
    sample_data: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": self.start,
            "end": self.end,
            "days": self.days,
            "categories": list(self.categories),
            "counts": self.counts,
            "sample_data": self.sample_data,
            "attribution": ATTRIBUTION_LINE,
            "attribution_url": PRODUCT_HUNT_HOME,
        }


def save_daily(history_dir: Path, report: RadarReport) -> Path:
    history_dir.mkdir(parents=True, exist_ok=True)
    path = history_dir / f"{report.date}.json"
    path.write_text(render_json(report), encoding="utf-8")
    return path


def load_daily(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_trends(reports: list[RadarReport]) -> TrendSummary:
    if not reports:
        raise ValueError("At least one daily report is required to build trends.")
    ordered = sorted(reports, key=lambda item: item.date)
    categories = _union_categories(ordered)
    counts: dict[str, dict[str, int]] = {category: {} for category in categories}
    for report in ordered:
        day_counts = report.category_counts()
        for category in categories:
            counts.setdefault(category, {})
            counts[category][report.date] = day_counts.get(category, 0)
    return TrendSummary(
        start=ordered[0].date,
        end=ordered[-1].date,
        days=len(ordered),
        categories=categories,
        counts=counts,
        sample_data=any(report.sample_data for report in ordered),
    )


def _union_categories(reports: list[RadarReport]) -> tuple[str, ...]:
    """Keep first-seen category names so later days can introduce new groups."""
    names: list[str] = []
    seen: set[str] = set()
    for report in reports:
        for category in report.categories:
            key = category.casefold()
            if key in seen:
                continue
            seen.add(key)
            names.append(category)
    return tuple(names)
