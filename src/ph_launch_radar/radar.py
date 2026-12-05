"""Orchestrate a Product Hunt pull and Grok classification into a daily digest."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ph_launch_radar.config import (
    DEFAULT_CATEGORIES,
    DEFAULT_LIMIT,
    DEFAULT_MODEL,
    DEFAULT_ORDER,
    DEFAULT_PER_CATEGORY,
    PH_TIMEZONE,
    Settings,
)
from ph_launch_radar.dates import ph_day_window_iso
from ph_launch_radar.fixtures import (
    fixture_meta,
    latest_fixture_date,
    load_fixture_classifications,
    load_fixture_days,
    load_fixture_launches,
)
from ph_launch_radar.grok_client import GrokClient
from ph_launch_radar.models import ClassifiedLaunch, Classification, Launch, RadarReport
from ph_launch_radar.ph_client import ProductHuntClient

SAMPLE_NOTES = (
    "SAMPLE DATA: fixture products and mocked Grok classifications. Not real Product Hunt launches.",
    "No Product Hunt or xAI API calls were made.",
)


def assign_positions(launches: list[Launch]) -> list[tuple[int, Launch]]:
    """Number launches 1..n, preferring Product Hunt dailyRank when every post has one."""
    items = list(launches)
    if items and all(item.daily_rank is not None for item in items):
        items.sort(key=lambda item: (item.daily_rank or 0, -item.votes_count, item.name.lower()))
    return list(enumerate(items, start=1))


def resolve_dry_run_dates(
    requested: list[date],
    fixtures_dir: Path | None = None,
) -> tuple[list[date], tuple[str, ...]]:
    available = sorted(load_fixture_days(fixtures_dir))
    if not available:
        raise ValueError("No fixture days are available for a dry run.")
    requested_iso = {day.isoformat() for day in requested}
    overlap = [date.fromisoformat(day) for day in available if day in requested_iso]
    if overlap:
        notes: list[str] = []
        if len(overlap) < len(requested):
            notes.append(
                "Dry-run history only includes sample days that exist in the fixture set."
            )
        return overlap, tuple(notes)
    chosen_iso = available[-min(len(requested), len(available)) :]
    return (
        [date.fromisoformat(day) for day in chosen_iso],
        (
            "Dry-run history uses the built-in sample days rather than the requested live date range.",
        ),
    )


def build_report(
    day: date,
    limit: int = DEFAULT_LIMIT,
    *,
    dry_run: bool = False,
    settings: Settings | None = None,
    model: str | None = None,
    order: str = DEFAULT_ORDER,
    categories: tuple[str, ...] | None = None,
    per_category: int = DEFAULT_PER_CATEGORY,
    fixtures_dir: Path | None = None,
    ph_client: ProductHuntClient | None = None,
    grok_client: GrokClient | None = None,
) -> RadarReport:
    if limit < 1:
        raise ValueError("limit must be at least 1")
    if per_category < 1:
        raise ValueError("per_category must be at least 1")

    posted_after, posted_before = ph_day_window_iso(day)
    resolved_model = model or (settings.xai_model if settings else DEFAULT_MODEL)
    resolved_categories = categories or (settings.categories if settings else DEFAULT_CATEGORIES)

    if dry_run:
        return _dry_run_report(
            day,
            limit,
            posted_after,
            posted_before,
            resolved_model,
            order,
            resolved_categories,
            per_category,
            fixtures_dir,
        )

    if settings is None:
        raise ValueError("Live mode requires Settings with API keys.")

    ph = ph_client or ProductHuntClient(
        token=settings.product_hunt_token or "",
        api_url=settings.ph_api_url,
    )
    grok = grok_client or GrokClient(
        api_key=settings.xai_api_key or "",
        model=resolved_model,
        api_base=settings.xai_api_base,
        categories=resolved_categories,
    )

    launches = ph.fetch_launches(
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        order=order,
    )
    classified = [
        ClassifiedLaunch(
            position=position,
            launch=item,
            classification=grok.classify_launch(item),
        )
        for position, item in assign_positions(launches)
    ]
    return RadarReport(
        date=day.isoformat(),
        timezone=PH_TIMEZONE,
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        order=order,
        model=resolved_model,
        dry_run=False,
        sample_data=False,
        categories=resolved_categories,
        per_category=per_category,
        launches=classified,
        notes=("Categories and blurbs were produced by the Grok API (xAI Chat Completions).",),
    )


def _dry_run_report(
    day: date,
    limit: int,
    posted_after: str,
    posted_before: str,
    model: str,
    order: str,
    categories: tuple[str, ...],
    per_category: int,
    fixtures_dir: Path | None,
) -> RadarReport:
    available = load_fixture_days(fixtures_dir)
    launches = load_fixture_launches(fixtures_dir, day=day.isoformat())[:limit]
    classifications = load_fixture_classifications(fixtures_dir)
    meta = fixture_meta(fixtures_dir)
    classified: list[ClassifiedLaunch] = []
    missing: list[str] = []
    for position, launch in assign_positions(launches):
        item = classifications.get(launch.id)
        if item is None:
            missing.append(launch.id)
            continue
        classified.append(
            ClassifiedLaunch(
                position=position,
                launch=launch,
                classification=Classification(
                    category=item.category,
                    blurb=item.blurb,
                    model=f"{model} (fixture)",
                ),
            )
        )
    if missing:
        raise KeyError(f"Fixture classifications missing for launch id(s): {', '.join(missing)}")

    notes = list(SAMPLE_NOTES)
    if day.isoformat() not in available:
        notes.append(
            f"Fixture posts come from sample day {latest_fixture_date(fixtures_dir)}; "
            f"the date window below still uses {day.isoformat()} so you can see how live runs are scoped."
        )
    sample_dates = meta.get("sample_dates") or []
    if sample_dates:
        notes.append("Built-in sample days: " + ", ".join(sample_dates) + ".")

    return RadarReport(
        date=day.isoformat(),
        timezone=PH_TIMEZONE,
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        order=order,
        model=f"{model} (fixture)",
        dry_run=True,
        sample_data=True,
        categories=categories,
        per_category=per_category,
        launches=classified,
        notes=tuple(notes),
    )
