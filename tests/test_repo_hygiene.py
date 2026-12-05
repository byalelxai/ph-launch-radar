import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RepoHygieneTests(unittest.TestCase):
    def test_env_example_has_empty_values_and_expected_names(self) -> None:
        text = (ROOT / ".env.example").read_text(encoding="utf-8")
        self.assertIn("XAI_API_KEY=", text)
        self.assertIn("PRODUCT_HUNT_TOKEN=", text)
        for line in text.splitlines():
            if line.startswith("XAI_API_KEY=") or line.startswith("PRODUCT_HUNT_TOKEN="):
                self.assertEqual(line.split("=", 1)[1], "")

    def test_gitignore_covers_dotenv(self) -> None:
        text = (ROOT / ".gitignore").read_text(encoding="utf-8")
        self.assertIn(".env", text)
        self.assertIn("!.env.example", text)

    def test_tracked_files_do_not_look_like_secrets(self) -> None:
        skipped = {".git"}
        for path in ROOT.rglob("*"):
            if any(part in skipped or part.endswith(".egg-info") for part in path.parts):
                continue
            if path.is_dir() or path.suffix in {".png", ".jpg", ".pyc"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            if path.name.lower() in {".env"}:
                self.fail(f"Found a .env file that must not be in the project: {path}")
            if "XAI_API_KEY=" in text:
                for line in text.splitlines():
                    if line.strip().startswith("XAI_API_KEY=") and line.split("=", 1)[1].strip():
                        self.fail(f"Non-empty XAI_API_KEY in {path}")
            if "PRODUCT_HUNT_TOKEN=" in text:
                for line in text.splitlines():
                    stripped = line.strip()
                    if stripped.startswith("PRODUCT_HUNT_TOKEN=") and stripped.split("=", 1)[1].strip():
                        self.fail(f"Non-empty PRODUCT_HUNT_TOKEN in {path}")

    def test_removed_scoring_and_outreach(self) -> None:
        skipped = {".git"}
        forbidden = ("interest_score", "interest_reason", "outreach_note", "Outreach draft")
        for path in ROOT.rglob("*"):
            if any(part in skipped or part in {"tests"} or part.endswith(".egg-info") for part in path.parts):
                continue
            if path.is_dir() or path.name == Path(__file__).name:
                continue
            if path.suffix not in {".py", ".md", ".json", ".yml", ".toml", ".txt", ".example"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for token in forbidden:
                self.assertNotIn(token, text, msg=f"{token} still appears in {path}")

    def test_no_ownpage_references(self) -> None:
        skipped = {".git"}
        needle_a = "own" + ".page"
        needle_b = "own" + "page"
        for path in ROOT.rglob("*"):
            if any(part in skipped for part in path.parts) or path.is_dir() or path.suffix in {".pyc"}:
                continue
            if path.name == Path(__file__).name:
                continue
            try:
                text = path.read_text(encoding="utf-8").lower()
            except UnicodeDecodeError:
                continue
            self.assertNotIn(needle_a, text, msg=str(path))
            self.assertNotIn(needle_b, text, msg=str(path))


if __name__ == "__main__":
    unittest.main()
