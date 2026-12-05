"""Offline fixtures used by --dry-run.

The products and analyses in these files are invented sample data.
They are not real Product Hunt launches and must stay labeled as such.
"""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from ph_launch_radar.grok_client import parse_analysis
from ph_launch_radar.models import Analysis, Launch
from ph_launch_radar.ph_client import parse_post

PACKAGE = "ph_launch_radar"
FIXTURE_POSTS = "fixtures/sample_posts.json"
FIXTURE_ANALYSES = "fixtures/sample_analyses.json"


def load_fixture_launches(fixtures_dir: Path | None = None) -> list[Launch]:
    payload = _load_json("sample_posts.json", fixtures_dir)
    posts = payload.get("posts")
    if not isinstance(posts, list):
        raise ValueError("Fixture sample_posts.json must contain a 'posts' array.")
    return [parse_post(item) for item in posts]


def load_fixture_analyses(fixtures_dir: Path | None = None) -> dict[str, Analysis]:
    payload = _load_json("sample_analyses.json", fixtures_dir)
    items = payload.get("analyses")
    if not isinstance(items, dict):
        raise ValueError("Fixture sample_analyses.json must contain an 'analyses' object.")
    return {key: parse_analysis(json.dumps(value), model="fixture") for key, value in items.items()}


def fixture_meta(fixtures_dir: Path | None = None) -> dict[str, Any]:
    payload = _load_json("sample_posts.json", fixtures_dir)
    return {
        "sample_data": True,
        "disclaimer": payload.get("disclaimer")
        or "Sample data only. These are not real Product Hunt launches.",
        "sample_date": payload.get("sample_date"),
    }


def _load_json(name: str, fixtures_dir: Path | None) -> dict[str, Any]:
    if fixtures_dir is not None:
        path = fixtures_dir / name
        return json.loads(path.read_text(encoding="utf-8"))
    package = resources.files(PACKAGE)
    with resources.as_file(package / "fixtures" / name) as path:
        return json.loads(path.read_text(encoding="utf-8"))
