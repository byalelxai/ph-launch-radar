import json
import os
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from ph_launch_radar.cli import main
from ph_launch_radar.config import Settings, load_dotenv, missing_keys_message
from ph_launch_radar.radar import build_report
from ph_launch_radar.report import SAMPLE_BANNER


class DryRunRadarTests(unittest.TestCase):
    def test_dry_run_uses_fixtures_and_labels_sample_data(self) -> None:
        report = build_report(date(2026, 1, 15), limit=20, dry_run=True)
        self.assertTrue(report.dry_run)
        self.assertTrue(report.sample_data)
        self.assertEqual(len(report.launches), 3)
        names = {item.launch.name for item in report.launches}
        self.assertEqual(names, {"Northstar Inbox", "Claymore CLI", "Meadow Calendar"})
        self.assertTrue(any("not real" in note.lower() for note in report.notes))
        for item in report.launches:
            self.assertTrue(item.launch.id.startswith("fixture-"))
            self.assertIn("example.com", item.launch.url)
            self.assertGreaterEqual(item.analysis.interest_score, 0)
            self.assertLessEqual(item.analysis.interest_score, 10)

    def test_limit_is_applied_in_dry_run(self) -> None:
        report = build_report(date(2026, 1, 15), limit=1, dry_run=True)
        self.assertEqual(len(report.launches), 1)

    def test_date_window_is_pacific(self) -> None:
        report = build_report(date(2026, 1, 15), dry_run=True)
        self.assertEqual(report.timezone, "America/Los_Angeles")
        self.assertEqual(report.posted_after, "2026-01-15T00:00:00-08:00")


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


class CliTests(unittest.TestCase):
    def test_dry_run_writes_labeled_reports(self) -> None:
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
            self.assertTrue(payload["sample_data"])
            self.assertEqual(payload["count"], 3)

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
            {"XAI_API_KEY": "xai-test", "PRODUCT_HUNT_TOKEN": "ph-test", "XAI_MODEL": "grok-4.7"},
            clear=False,
        ):
            settings = Settings.from_env(Path("/tmp/does-not-exist.env"))
            self.assertEqual(settings.xai_api_key, "xai-test")
            self.assertEqual(settings.product_hunt_token, "ph-test")
            self.assertEqual(settings.missing_live_keys(), [])


if __name__ == "__main__":
    unittest.main()
