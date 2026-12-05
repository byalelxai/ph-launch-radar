"""Offline fixtures used by --dry-run.

The products and classifications in these files are invented sample data.
They are not real Product Hunt launches and must stay labeled as such.
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from ph_launch_radar.config import DEFAULT_MAX_CATEGORIES
from ph_launch_radar.grok_client import parse_day_classification
from ph_launch_radar.models import Launch
from ph_launch_radar.ph_client import parse_post

PACKAGE = "ph_launch_radar"


def load_fixture_days(fixtures_dir: Path | None = None) -> dict[str, list[Launch]]:
    payload = _load_json("sample_posts.json", fixtures_dir)
    days = payload.get("days")
    if isinstance(days, list) and days:
        result: dict[str, list[Launch]] = {}
        for day in days:
            date = str(day.get("date") or "").strip()
            posts = day.get("posts")
            if not date or not isinstance(posts, list):
                raise ValueError("Each fixture day needs a date and a posts array.")
            result[date] = [parse_post(item) for item in posts]
        return result
    posts = payload.get("posts")
    if not isinstance(posts, list):
        raise ValueError("Fixture sample_posts.json must contain 'days' or a 'posts' array.")
    date = str(payload.get("sample_date") or "1970-01-01")
    return {date: [parse_post(item) for item in posts]}


def load_fixture_launches(fixtures_dir: Path | None = None, day: str | None = None) -> list[Launch]:
    days = load_fixture_days(fixtures_dir)
    if day and day in days:
        return days[day]
    return days[max(days)]


def load_fixture_day_classification(
    fixtures_dir: Path | None,
    *,
    day: str | None,
    launches: list[Launch],
    max_categories: int = DEFAULT_MAX_CATEGORIES,
    override_categories: tuple[str, ...] | None = None,
    model: str = "fixture",
):
    payload = _load_json("sample_classifications.json", fixtures_dir)
    by_day = payload.get("days")
    record: dict[str, Any] | None = None
    if isinstance(by_day, dict):
        if day and day in by_day:
            record = by_day[day]
        else:
            record = by_day.get(max(by_day)) if by_day else None
    if record is None and payload.get("groups") is not None:
        record = payload
    if not isinstance(record, dict):
        raise ValueError(
            "Fixture sample_classifications.json must contain per-day groups and products."
        )
    # parse_day_classification expects a JSON object with groups + products.
    return parse_day_classification(
        json.dumps(record),
        launches,
        max_categories=max_categories,
        override_categories=override_categories,
        model=model,
    )


def latest_fixture_date(fixtures_dir: Path | None = None) -> str:
    return max(load_fixture_days(fixtures_dir))


def fixture_meta(fixtures_dir: Path | None = None) -> dict[str, Any]:
    payload = _load_json("sample_posts.json", fixtures_dir)
    return {
        "sample_data": True,
        "disclaimer": payload.get("disclaimer")
        or "Sample data only. These are not real Product Hunt launches.",
        "sample_dates": sorted(load_fixture_days(fixtures_dir)),
    }


def _load_json(name: str, fixtures_dir: Path | None) -> dict[str, Any]:
    if fixtures_dir is not None:
        path = fixtures_dir / name
        return json.loads(path.read_text(encoding="utf-8"))
    package = resources.files(PACKAGE)
    with resources.as_file(package / "fixtures" / name) as path:
        return json.loads(path.read_text(encoding="utf-8"))
