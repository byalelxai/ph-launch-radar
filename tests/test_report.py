import json
import tempfile
import unittest
from pathlib import Path

from ph_launch_radar.config import ATTRIBUTION_LINE, ATTRIBUTION_MARKDOWN, PRODUCT_HUNT_HOME
from ph_launch_radar.history import TrendSummary
from ph_launch_radar.models import Classification, ClassifiedLaunch, Launch, Maker, RadarReport, TopicGroup
from ph_launch_radar.report import (
    SAMPLE_BANNER,
    render_json,
    render_markdown,
    resolve_output_paths,
    write_reports,
)


def _item(
    position: int,
    name: str,
    category: str,
    votes: int,
    blurb: str,
    topics: tuple[str, ...] | None = None,
    categories: tuple[str, ...] | None = None,
) -> ClassifiedLaunch:
    slug = name.lower().replace(" ", "-")
    assigned = categories or (category,)
    return ClassifiedLaunch(
        position=position,
        launch=Launch(
            id=f"fixture-{slug}",
            name=name,
            tagline=f"{name} tagline",
            url=f"https://example.com/producthunt/{slug}",
            website=f"https://example.com/{slug}",
            votes_count=votes,
            comments_count=3,
            daily_rank=position,
            topics=topics or (category,),
            makers=(Maker(name="Jordan Lee", username="jordanlee-sample"),),
        ),
        classification=Classification(categories=assigned, blurb=blurb, model="grok-4.7 (fixture)"),
    )


def _report(*, dry_run: bool = True) -> RadarReport:
    launches = [
        _item(1, "Northstar Inbox", "Productivity", 214, "An email briefing client for cutting daily busywork."),
        _item(2, "Claymore CLI", "Developer Tools", 167, "A terminal log viewer for engineers."),
        _item(3, "Meadow Calendar", "Productivity", 121, "A calmer shared week view for small teams."),
        _item(4, "Lumen Palette", "Design", 118, "A living color system for design files and code."),
        _item(5, "Hearth Copy", "Marketing", 109, "Launch-page copy from a product brief."),
    ]
    return RadarReport(
        date="2026-01-15",
        timezone="America/Los_Angeles",
        posted_after="2026-01-15T00:00:00-08:00",
        posted_before="2026-01-16T00:00:00-08:00",
        limit=10,
        order="VOTES",
        model="grok-4.7 (fixture)",
        dry_run=dry_run,
        sample_data=dry_run,
        categories=("Productivity", "Developer Tools", "Design", "Marketing"),
        category_groups=(
            TopicGroup("Productivity", ("Email", "Productivity")),
            TopicGroup("Developer Tools", ("Developer Tools",)),
            TopicGroup("Design", ("Design Tools",)),
            TopicGroup("Marketing", ("Marketing",)),
        ),
        per_category=3,
        max_categories=1,
        launches=launches,
        notes=("SAMPLE DATA: not real launches.",),
    )


class ReportTests(unittest.TestCase):
    def test_markdown_digest_and_attribution(self) -> None:
        text = render_markdown(_report(dry_run=True))
        self.assertIn(SAMPLE_BANNER, text)
        self.assertIn("not real product hunt launches", text.lower())
        self.assertIn("Today's top 10", text)
        self.assertIn("Top 3 by category", text)
        self.assertIn("Topic groups", text)
        self.assertIn("### Productivity", text)
        self.assertIn("Northstar Inbox", text)
        self.assertIn("PH #1", text)
        self.assertIn("PH #3", text)
        self.assertIn("topics:", text)
        self.assertIn(ATTRIBUTION_MARKDOWN, text)
        self.assertIn(PRODUCT_HUNT_HOME, text)
        self.assertNotIn("outreach", text.lower())
        self.assertNotIn("interest score", text.lower())
        self.assertNotIn("Interest:", text)

    def test_category_section_keeps_ph_order_and_caps_at_three(self) -> None:
        report = _report()
        # Add a fourth Productivity product at PH #6; only top 3 in the category should show.
        extra = _item(6, "Oak Standups", "Productivity", 75, "Async stand-ups rolled into a digest.", topics=("Productivity", "Remote Work"))
        report.launches.append(extra)
        text = render_markdown(report)
        prod = text.split("### Productivity", 1)[1].split("###", 1)[0]
        self.assertIn("Northstar Inbox", prod)
        self.assertIn("Meadow Calendar", prod)
        self.assertIn("Oak Standups", prod)
        self.assertIn("1. ", prod)
        self.assertIn("3. ", prod)
        self.assertNotIn("4. ", prod)

    def test_json_includes_disclaimer_attribution_and_groups(self) -> None:
        payload = json.loads(render_json(_report(dry_run=True)))
        self.assertTrue(payload["sample_data"])
        self.assertTrue(payload["dry_run"])
        self.assertIn("SAMPLE DATA", payload["disclaimer"])
        self.assertEqual(payload["attribution"], ATTRIBUTION_LINE)
        self.assertEqual(payload["attribution_url"], PRODUCT_HUNT_HOME)
        self.assertIn("Productivity", payload["by_category"])
        self.assertEqual(payload["category_counts"]["Productivity"], 2)
        self.assertTrue(payload["category_groups"])
        self.assertIn("topics", payload["launches"][0]["launch"])
        blob = json.dumps(payload)
        self.assertNotIn("interest" + "_score", blob)
        self.assertNotIn("outreach" + "_note", blob)

    def test_live_report_has_attribution_but_no_sample_banner(self) -> None:
        text = render_markdown(_report(dry_run=False))
        self.assertNotIn(SAMPLE_BANNER, text)
        self.assertIn(ATTRIBUTION_MARKDOWN, text)
        self.assertIn("This is a real run for 2026-01-15", text)
        self.assertIn("using Grok model", text)

    def test_trends_section(self) -> None:
        trends = TrendSummary(
            start="2026-01-14",
            end="2026-01-15",
            days=2,
            categories=("AI", "Design"),
            counts={"AI": {"2026-01-14": 2, "2026-01-15": 3}, "Design": {"2026-01-14": 2, "2026-01-15": 2}},
            sample_data=True,
        )
        text = render_markdown(_report(), trends=trends)
        self.assertIn("Category trends", text)
        self.assertIn("2026-01-14 to 2026-01-15", text)
        payload = json.loads(render_json(_report(), trends=trends))
        self.assertEqual(payload["trends"]["days"], 2)
        self.assertIn("latest", payload)

    def test_resolve_output_paths(self) -> None:
        self.assertIsNone(resolve_output_paths(None, "auto"))
        self.assertEqual(resolve_output_paths("report.md", "auto"), [Path("report.md")])
        self.assertEqual(resolve_output_paths("report.json", "auto"), [Path("report.json")])
        both = resolve_output_paths("out/daily", "both")
        self.assertEqual(both, [Path("out/daily.md"), Path("out/daily.json")])

    def test_write_reports(self) -> None:
        report = _report()
        with tempfile.TemporaryDirectory() as tmp:
            md = Path(tmp) / "sample.md"
            js = Path(tmp) / "sample.json"
            write_reports(report, [md, js])
            self.assertIn("SAMPLE DATA", md.read_text(encoding="utf-8"))
            self.assertIn(PRODUCT_HUNT_HOME, md.read_text(encoding="utf-8"))
            self.assertTrue(json.loads(js.read_text(encoding="utf-8"))["sample_data"])


if __name__ == "__main__":
    unittest.main()
