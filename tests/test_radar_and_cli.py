import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from ph_launch_radar.cli import main
from ph_launch_radar.config import Settings, load_dotenv, missing_keys_message, parse_category_list
from ph_launch_radar.history import build_trends, save_daily
from ph_launch_radar.models import Launch
from ph_launch_radar.radar import assign_positions, build_report, resolve_dry_run_dates
from ph_launch_radar.report import SAMPLE_BANNER


class PositionTests(unittest.TestCase):
    def test_assigns_daily_rank_when_present(self) -> None:
        launches = [
            Launch(id="a", name="A", tagline="t", url="https://example.com/a", votes_count=10, daily_rank=2),
            Launch(id="b", name="B", tagline="t", url="https://example.com/b", votes_count=20, daily_rank=1),
        ]
        ranked = assign_positions(launches)
        self.assertEqual([item.id for _, item in ranked], ["b", "a"])
        self.assertEqual([position for position, _ in ranked], [1, 2])

    def test_ranks_by_votes_when_daily_rank_is_missing(self) -> None:
        launches = [
            Launch(id="a", name="A", tagline="t", url="https://example.com/a", votes_count=10),
            Launch(id="b", name="B", tagline="t", url="https://example.com/b", votes_count=20),
        ]
        ranked = assign_positions(launches)
        self.assertEqual([item.id for _, item in ranked], ["b", "a"])

    def test_ranks_by_votes_if_any_daily_rank_is_missing(self) -> None:
        launches = [
            Launch(id="a", name="A", tagline="t", url="https://example.com/a", votes_count=10, daily_rank=1),
            Launch(id="b", name="B", tagline="t", url="https://example.com/b", votes_count=20),
        ]
        ranked = assign_positions(launches)
        self.assertEqual([item.id for _, item in ranked], ["b", "a"])


class DryRunRadarTests(unittest.TestCase):
    def test_dry_run_categorizes_top_ten_sample_day(self) -> None:
        report = build_report(date(2026, 1, 15), limit=10, dry_run=True)
        self.assertTrue(report.dry_run)
        self.assertTrue(report.sample_data)
        self.assertEqual(len(report.launches), 10)
        self.assertEqual([item.position for item in report.ranked()], list(range(1, 11)))
        self.assertEqual(report.ranked()[0].launch.name, "Northstar Inbox")
        counts = report.category_counts()
        self.assertEqual(counts["AI"], 3)
        self.assertEqual(counts["Design"], 2)
        self.assertEqual(counts["Developer Tools"], 2)
        self.assertEqual(counts["Productivity"], 2)
        self.assertEqual(counts["Marketing"], 1)
        groups = dict(report.by_category())
        self.assertEqual(len(groups["AI"]), 3)
        self.assertEqual(groups["AI"][0].launch.name, "Driftline Models")
        self.assertEqual(groups["AI"][0].position, 6)
        self.assertTrue(any("not real" in note.lower() for note in report.notes))
        for item in report.launches:
            self.assertTrue(item.launch.id.startswith("fixture-"))
            self.assertIn("example.com", item.launch.url)
            self.assertTrue(item.classification.blurb)
            self.assertFalse(hasattr(item.classification, "outreach_note"))

    def test_max_categories_two_lists_spanning_products_twice(self) -> None:
        report = build_report(date(2026, 1, 15), limit=10, dry_run=True, max_categories=2)
        self.assertEqual(report.max_categories, 2)
        by_id = {item.launch.id: item for item in report.launches}
        self.assertEqual(by_id["fixture-driftline-models"].classification.categories, ("AI", "Developer Tools"))
        self.assertEqual(by_id["fixture-wren-transcripts"].classification.categories, ("AI", "Productivity"))
        groups = dict(report.by_category())
        self.assertIn("Driftline Models", [item.launch.name for item in groups["Developer Tools"]])
        self.assertIn("Wren Transcripts", [item.launch.name for item in groups["Productivity"]])
        counts = report.category_counts()
        self.assertEqual(counts["AI"], 3)
        self.assertEqual(counts["Developer Tools"], 3)
        self.assertEqual(counts["Productivity"], 3)

    def test_limit_is_applied_in_dry_run(self) -> None:
        report = build_report(date(2026, 1, 15), limit=3, dry_run=True)
        self.assertEqual(len(report.launches), 3)

    def test_date_window_is_pacific(self) -> None:
        report = build_report(date(2026, 1, 15), dry_run=True)
        self.assertEqual(report.timezone, "America/Los_Angeles")
        self.assertEqual(report.posted_after, "2026-01-15T00:00:00-08:00")

    def test_previous_fixture_day_loads(self) -> None:
        report = build_report(date(2026, 1, 14), dry_run=True)
        self.assertEqual(report.ranked()[0].launch.name, "Atlas Sprint")
        self.assertEqual(len(report.launches), 10)

    def test_resolve_dry_run_dates_uses_fixture_days(self) -> None:
        days, notes = resolve_dry_run_dates([date(2026, 12, 4), date(2026, 12, 5)])
        self.assertEqual(days, [date(2026, 1, 14), date(2026, 1, 15)])
        self.assertTrue(notes)


class HistoryTests(unittest.TestCase):
    def test_trends_and_save_daily(self) -> None:
        earlier = build_report(date(2026, 1, 14), dry_run=True)
        later = build_report(date(2026, 1, 15), dry_run=True)
        trends = build_trends([later, earlier])
        self.assertEqual(trends.start, "2026-01-14")
        self.assertEqual(trends.end, "2026-01-15")
        self.assertEqual(trends.counts["AI"]["2026-01-15"], 3)
        self.assertEqual(trends.counts["AI"]["2026-01-14"], 2)
        self.assertTrue(trends.sample_data)
        with tempfile.TemporaryDirectory() as tmp:
            path = save_daily(Path(tmp), later)
            self.assertEqual(path.name, "2026-01-15.json")
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertTrue(payload["sample_data"])
            self.assertIn("https://www.producthunt.com/", payload["attribution"])


class DotenvTests(unittest.TestCase):
    def test_load_dotenv_does_not_overwrite_and_ignores_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / ".env"
            path.write_text(
                "XAI_API_KEY=from-file\nPRODUCT_HUNT_TOKEN=from-file\n# comment\n",
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {"XAI_API_KEY": "already-set"}, clear=False):
                os.environ.pop("PRODUCT_HUNT_TOKEN", None)
                load_dotenv(path)
                self.assertEqual(os.environ["XAI_API_KEY"], "already-set")
                self.assertEqual(os.environ["PRODUCT_HUNT_TOKEN"], "from-file")
                os.environ.pop("PRODUCT_HUNT_TOKEN", None)

    def test_missing_keys_message_mentions_dry_run(self) -> None:
        message = missing_keys_message(["XAI_API_KEY"])
        self.assertIn("XAI_API_KEY", message)
        self.assertIn("--dry-run", message)

    def test_parse_category_list_adds_other(self) -> None:
        self.assertEqual(parse_category_list("AI, Design, AI")[-1], "Other")
        self.assertIsNone(parse_category_list(None))
        self.assertIsNone(parse_category_list("  "))


class CliTests(unittest.TestCase):
    def test_dry_run_writes_labeled_digest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report"
            code = main(
                [
                    "--dry-run",
                    "--date",
                    "2026-01-15",
                    "--out",
                    str(out),
                    "--format",
                    "both",
                ]
            )
            self.assertEqual(code, 0)
            md = (Path(tmp) / "report.md").read_text(encoding="utf-8")
            payload = json.loads((Path(tmp) / "report.json").read_text(encoding="utf-8"))
            self.assertIn(SAMPLE_BANNER, md)
            self.assertIn("https://www.producthunt.com/", md)
            self.assertIn("Top 3 by category", md)
            self.assertNotIn("Outreach", md)
            self.assertTrue(payload["sample_data"])
            self.assertEqual(payload["count"], 10)
            self.assertEqual(payload["category_counts"]["AI"], 3)
            self.assertIn("Artificial Intelligence", md)
            self.assertIn("Topic groups", md)
            self.assertTrue(payload["category_groups"])
            self.assertIn("topics", payload["launches"][0]["launch"])
            self.assertEqual(payload["max_categories"], 1)

    def test_days_writes_history_and_trends(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            history = Path(tmp) / "history"
            out = Path(tmp) / "digest.md"
            code = main(
                [
                    "--dry-run",
                    "--date",
                    "2026-01-15",
                    "--days",
                    "2",
                    "--history-dir",
                    str(history),
                    "--out",
                    str(out),
                    "--format",
                    "md",
                ]
            )
            self.assertEqual(code, 0)
            self.assertTrue((history / "2026-01-14.json").is_file())
            self.assertTrue((history / "2026-01-15.json").is_file())
            text = out.read_text(encoding="utf-8")
            self.assertIn("Category trends", text)
            self.assertIn("2026-01-14", text)
            self.assertIn("2026-01-15", text)

    def test_live_mode_without_keys_exits_2(self) -> None:
        env = {key: value for key, value in os.environ.items() if key not in {"XAI_API_KEY", "PRODUCT_HUNT_TOKEN"}}
        with mock.patch.dict(os.environ, env, clear=True):
            with tempfile.TemporaryDirectory() as tmp:
                missing_env = Path(tmp) / "empty.env"
                missing_env.write_text("", encoding="utf-8")
                code = main(["--date", "2026-01-15", "--env-file", str(missing_env)])
            self.assertEqual(code, 2)

    def test_invalid_date_exits_2(self) -> None:
        self.assertEqual(main(["--dry-run", "--date", "not-a-date"]), 2)

    def test_settings_from_env_reads_keys(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "XAI_API_KEY": "xai-test",
                "PRODUCT_HUNT_TOKEN": "ph-test",
                "XAI_MODEL": "grok-4.7",
                "PH_RADAR_CATEGORIES": "AI,Design,Other",
            },
            clear=False,
        ):
            settings = Settings.from_env(Path("/tmp/does-not-exist.env"))
            self.assertEqual(settings.xai_api_key, "xai-test")
            self.assertEqual(settings.product_hunt_token, "ph-test")
            self.assertEqual(settings.missing_live_keys(), [])
            self.assertEqual(settings.categories, ("AI", "Design", "Other"))
            self.assertEqual(settings.max_categories, 1)


if __name__ == "__main__":
    unittest.main()
