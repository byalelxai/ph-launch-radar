"""Orchestrate a Product Hunt pull and Grok topic grouping into a daily digest."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

from ph_launch_radar.config import (
    DEFAULT_LIMIT,
    DEFAULT_MAX_CATEGORIES,
    DEFAULT_MODEL,
    DEFAULT_ORDER,
    DEFAULT_PER_CATEGORY,
    PH_TIMEZONE,
    Settings,
)
from ph_launch_radar.dates import day_is_complete, format_snapshot_pt, now_in_ph_tz, ph_day_window_iso
from ph_launch_radar.fixtures import (
    fixture_meta,
    latest_fixture_date,
    load_fixture_day_classification,
    load_fixture_days,
    load_fixture_launches,
)
from ph_launch_radar.grok_client import DayClassification, GrokClient
from ph_launch_radar.models import ClassifiedLaunch, Launch, RadarReport, TopicGroup
from ph_launch_radar.ph_client import ProductHuntClient

SAMPLE_NOTES = (
    "SAMPLE DATA: fixture products and mocked Grok classifications. Not real Product Hunt launches.",
    "No Product Hunt or xAI API calls were made.",
    "Categories are derived from invented Product Hunt-style topics, then merged into readable groups.",
)


def assign_positions(launches: list[Launch]) -> list[tuple[int, Launch]]:
    """Number launches 1..n.

    Use Product Hunt dailyRank when every post has one. If any post lacks
    a daily rank (common while a day is still in progress), rank by votes.
    """
    items = list(launches)
    if items and all(item.daily_rank is not None for item in items):
        items.sort(key=lambda item: (item.daily_rank or 0, -item.votes_count, item.name.lower()))
    else:
        items.sort(key=lambda item: (-item.votes_count, item.name.lower()))
    return list(enumerate(items, start=1))


def order_categories(
    groups: tuple[TopicGroup, ...],
    classified: list[ClassifiedLaunch],
) -> tuple[str, ...]:
    """Order category names by the best Product Hunt position among their products."""

    def best_position(category: str) -> int:
        positions = [
            item.position
            for item in classified
            if category in item.classification.categories
        ]
        return min(positions) if positions else 10**9

    names = [group.category for group in groups]
    for item in classified:
        for category in item.classification.categories:
            if category not in names:
                names.append(category)
    return tuple(sorted(names, key=lambda name: (best_position(name), name.casefold())))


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
    max_categories: int | None = None,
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
    override = categories if categories is not None else (settings.categories if settings else None)
    resolved_max = (
        max_categories
        if max_categories is not None
        else (settings.max_categories if settings else DEFAULT_MAX_CATEGORIES)
    )
    if resolved_max < 1:
        raise ValueError("max_categories must be at least 1")

    if dry_run:
        return _dry_run_report(
            day,
            limit,
            posted_after,
            posted_before,
            resolved_model,
            order,
            override,
            per_category,
            resolved_max,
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
    )

    launches = ph.fetch_launches(
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        order=order,
    )
    day_result = grok.classify_day(
        launches,
        max_categories=resolved_max,
        override_categories=override,
    )
    return _assemble_report(
        usage=grok.last_usage,
        day=day,
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        order=order,
        model=resolved_model,
        dry_run=False,
        sample_data=False,
        override=override,
        per_category=per_category,
        max_categories=resolved_max,
        positioned=assign_positions(launches),
        day_result=day_result,
        notes=("Categories were derived from Product Hunt topics and normalized by the Grok API (xAI Chat Completions).",),
    )


def _dry_run_report(
    day: date,
    limit: int,
    posted_after: str,
    posted_before: str,
    model: str,
    order: str,
    override: tuple[str, ...] | None,
    per_category: int,
    max_categories: int,
    fixtures_dir: Path | None,
) -> RadarReport:
    available = load_fixture_days(fixtures_dir)
    launches = load_fixture_launches(fixtures_dir, day=day.isoformat())[:limit]
    day_result = load_fixture_day_classification(
        fixtures_dir,
        day=day.isoformat(),
        launches=launches,
        max_categories=max_categories,
        override_categories=override,
        model=f"{model} (fixture)",
    )
    meta = fixture_meta(fixtures_dir)

    notes = list(SAMPLE_NOTES)
    if day.isoformat() not in available:
        notes.append(
            f"Fixture posts come from sample day {latest_fixture_date(fixtures_dir)}; "
            f"the date window below still uses {day.isoformat()} so you can see how live runs are scoped."
        )
    sample_dates = meta.get("sample_dates") or []
    if sample_dates:
        notes.append("Built-in sample days: " + ", ".join(sample_dates) + ".")
    if override:
        notes.append("An optional --categories override was applied to the fixture grouping.")
    if max_categories > 1:
        notes.append(
            f"Products may appear in up to {max_categories} categories when their Product Hunt topics span groups."
        )

    return _assemble_report(
        day=day,
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        order=order,
        model=f"{model} (fixture)",
        dry_run=True,
        sample_data=True,
        override=override,
        per_category=per_category,
        max_categories=max_categories,
        positioned=assign_positions(launches),
        day_result=day_result,
        notes=tuple(notes),
    )


def _assemble_report(
    *,
    day: date,
    posted_after: str,
    posted_before: str,
    limit: int,
    order: str,
    model: str,
    dry_run: bool,
    sample_data: bool,
    override: tuple[str, ...] | None,
    per_category: int,
    max_categories: int,
    positioned: list[tuple[int, Launch]],
    day_result: DayClassification,
    notes: tuple[str, ...],
    usage: dict | None = None,
    now: datetime | None = None,
) -> RadarReport:
    classified: list[ClassifiedLaunch] = []
    missing: list[str] = []
    for position, launch in positioned:
        item = day_result.products.get(launch.id)
        if item is None:
            missing.append(launch.id)
            continue
        classified.append(ClassifiedLaunch(position=position, launch=launch, classification=item))
    if missing:
        raise KeyError(f"Classifications missing for launch id(s): {', '.join(missing)}")

    categories = order_categories(day_result.groups, classified)
    moment = now_in_ph_tz(now)
    complete = day_is_complete(day, moment)
    snapshot_at = None if complete else moment.isoformat()
    snapshot_label = None if complete else format_snapshot_pt(moment)
    notes_list = list(notes)
    if not complete and snapshot_label:
        notes_list.append(
            f"Snapshot taken at {snapshot_label}. This Product Hunt day is still in progress "
            "and ends at midnight Pacific Time. Votes and ranks may still change."
        )
    notes = tuple(notes_list)
    return RadarReport(
        date=day.isoformat(),
        timezone=PH_TIMEZONE,
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        order=order,
        model=model,
        dry_run=dry_run,
        sample_data=sample_data,
        categories=categories,
        category_groups=day_result.groups,
        per_category=per_category,
        max_categories=max_categories,
        override_categories=override,
        launches=classified,
        notes=notes,
        usage=usage,
        snapshot_at=snapshot_at,
        snapshot_label=snapshot_label,
        day_complete=complete,
    )
