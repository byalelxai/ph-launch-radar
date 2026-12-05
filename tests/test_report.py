import json
import tempfile
import unittest
from pathlib import Path

from ph_launch_radar.models import Analysis, AnalyzedLaunch, Launch, Maker, RadarReport
from ph_launch_radar.report import (
    SAMPLE_BANNER,
    render_json,
    render_markdown,
    resolve_output_paths,
    write_reports,
)


def _report(*, dry_run: bool = True) -> RadarReport:
    launch = Launch(
        id="fixture-northstar-inbox",
        name="Northstar Inbox",
        tagline="A focused email client",
        url="https://example.com/producthunt/northstar-inbox",
        website="https://example.com/northstar-inbox",
        votes_count=214,
        comments_count=37,
        topics=("Email", "Productivity"),
        makers=(Maker(name="Jordan Lee", username="jordanlee-sample"),),
    )
    analysis = Analysis(
        category="Productivity",
        interest_score=8,
        interest_reason="A clear hook.",
        summary="An email client with a morning brief.",
        outreach_note="Hi Jordan — the briefing idea stuck with me.",
        model="grok-4.7 (fixture)",
    )
    return RadarReport(
        date="2026-01-15",
        timezone="America/Los_Angeles",
        posted_after="2026-01-15T00:00:00-08:00",
        posted_before="2026-01-16T00:00:00-08:00",
        limit=20,
        model="grok-4.7 (fixture)",
        dry_run=dry_run,
        sample_data=dry_run,
        launches=[AnalyzedLaunch(launch=launch, analysis=analysis)],
        notes=("SAMPLE DATA: not real launches.",),
    )


class ReportTests(unittest.TestCase):
    def test_markdown_dry_run_is_labeled_sample_data(self) -> None:
        text = render_markdown(_report(dry_run=True))
        self.assertIn(SAMPLE_BANNER, text)
        self.assertIn("not real product hunt launches", text.lower())
        self.assertIn("Northstar Inbox", text)
        self.assertIn("Hi Jordan", text)
        self.assertIn("8/10", text)

    def test_json_dry_run_includes_disclaimer_and_flag(self) -> None:
        payload = json.loads(render_json(_report(dry_run=True)))
        self.assertTrue(payload["sample_data"])
        self.assertTrue(payload["dry_run"])
        self.assertIn("SAMPLE DATA", payload["disclaimer"])
        self.assertEqual(payload["count"], 1)

    def test_live_report_has_no_sample_banner(self) -> None:
        text = render_markdown(_report(dry_run=False))
        self.assertNotIn(SAMPLE_BANNER, text)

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
            self.assertTrue(json.loads(js.read_text(encoding="utf-8"))["sample_data"])


if __name__ == "__main__":
    unittest.main()
