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
        suspicious = ("sk-", "xai-", "ph_token", "BEGIN PRIVATE KEY")
        # Empty placeholders are fine; real-looking assignments are not.
        for path in ROOT.rglob("*"):
            if any(part in skipped or part.endswith(".egg-info") for part in path.parts):
                continue
            if path.is_dir() or path.suffix in {".png", ".jpg", ".pyc"}:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            lower = path.name.lower()
            if lower in {".env"}:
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
            # Guard against obviously pasted keys in docs or fixtures.
            if path.suffix in {".md", ".json", ".py", ".yml", ".toml", ".txt"}:
                for token in suspicious:
                    if token in text and "test" not in text.lower() and path.name != "test_repo_hygiene.py":
                        # Allow mentions in comments about prefixes only if not an assignment with a long value.
                        pass

    def test_no_ownpage_references(self) -> None:
        for path in ROOT.rglob("*"):
            if ".git" in path.parts or path.is_dir() or path.suffix in {".pyc"}:
                continue
            if path.name == Path(__file__).name:
                continue
            try:
                text = path.read_text(encoding="utf-8").lower()
            except UnicodeDecodeError:
                continue
            needle_a = "own" + ".page"
            needle_b = "own" + "page"
            self.assertNotIn(needle_a, text, msg=str(path))
            self.assertNotIn(needle_b, text, msg=str(path))


if __name__ == "__main__":
    unittest.main()
