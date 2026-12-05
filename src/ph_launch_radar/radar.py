"""Orchestrate a Product Hunt pull and Grok analysis into a report."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from ph_launch_radar.config import DEFAULT_LIMIT, DEFAULT_MODEL, PH_TIMEZONE, Settings
from ph_launch_radar.dates import ph_day_window_iso
from ph_launch_radar.fixtures import fixture_meta, load_fixture_analyses, load_fixture_launches
from ph_launch_radar.grok_client import GrokClient
from ph_launch_radar.models import AnalyzedLaunch, RadarReport
from ph_launch_radar.ph_client import ProductHuntClient

SAMPLE_NOTES = (
    "SAMPLE DATA: fixture products and mocked Grok responses. Not real Product Hunt launches.",
    "No Product Hunt or xAI API calls were made.",
)


def build_report(
    day: date,
    limit: int = DEFAULT_LIMIT,
    *,
    dry_run: bool = False,
    settings: Settings | None = None,
    model: str | None = None,
    order: str = "RANKING",
    fixtures_dir: Path | None = None,
    ph_client: ProductHuntClient | None = None,
    grok_client: GrokClient | None = None,
) -> RadarReport:
    if limit < 1:
        raise ValueError("limit must be at least 1")

    posted_after, posted_before = ph_day_window_iso(day)
    resolved_model = model or (settings.xai_model if settings else DEFAULT_MODEL)

    if dry_run:
        return _dry_run_report(
            day,
            limit,
            posted_after,
            posted_before,
            resolved_model,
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
    analyzed = [AnalyzedLaunch(launch=item, analysis=grok.analyze_launch(item)) for item in launches]
    return RadarReport(
        date=day.isoformat(),
        timezone=PH_TIMEZONE,
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        model=resolved_model,
        dry_run=False,
        sample_data=False,
        launches=analyzed,
        notes=("Analyses were produced by the Grok API (xAI Chat Completions).",),
    )


def _dry_run_report(
    day: date,
    limit: int,
    posted_after: str,
    posted_before: str,
    model: str,
    fixtures_dir: Path | None,
) -> RadarReport:
    launches = load_fixture_launches(fixtures_dir)[:limit]
    analyses = load_fixture_analyses(fixtures_dir)
    meta = fixture_meta(fixtures_dir)
    analyzed: list[AnalyzedLaunch] = []
    missing: list[str] = []
    for launch in launches:
        analysis = analyses.get(launch.id)
        if analysis is None:
            missing.append(launch.id)
            continue
        # Keep the configured model name in the report, but the text is still a fixture.
        analyzed.append(
            AnalyzedLaunch(
                launch=launch,
                analysis=analysis.__class__(**{**analysis.to_dict(), "model": f"{model} (fixture)"}),
            )
        )
    if missing:
        raise KeyError(f"Fixture analyses missing for launch id(s): {', '.join(missing)}")

    notes = list(SAMPLE_NOTES)
    sample_date = meta.get("sample_date")
    if sample_date and sample_date != day.isoformat():
        notes.append(
            f"Fixture posts were authored as a sample for {sample_date}; "
            f"the date window below still uses {day.isoformat()} so you can see how live runs are scoped."
        )

    return RadarReport(
        date=day.isoformat(),
        timezone=PH_TIMEZONE,
        posted_after=posted_after,
        posted_before=posted_before,
        limit=limit,
        model=f"{model} (fixture)",
        dry_run=True,
        sample_data=True,
        launches=analyzed,
        notes=tuple(notes),
    )
