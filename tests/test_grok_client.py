import json
import unittest
from typing import Any

from ph_launch_radar.config import DEFAULT_CATEGORIES, parse_category_list
from ph_launch_radar.grok_client import (
    CLASSIFICATION_SCHEMA,
    GrokClient,
    GrokError,
    build_user_prompt,
    extract_json_object,
    normalize_category,
    parse_classification,
)
from ph_launch_radar.models import Launch, Maker


class RecordingPoster:
    def __init__(self, responses: list[dict[str, Any]] | None = None) -> None:
        self.responses = list(responses or [])
        self.calls: list[dict[str, Any]] = []

    def post_json(self, url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
        self.calls.append({"url": url, "payload": payload, "headers": headers, "timeout": timeout})
        if not self.responses:
            raise AssertionError("Unexpected extra HTTP call")
        return self.responses.pop(0)


def _completion(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


SAMPLE = {
    "category": "Developer Tools",
    "blurb": "A terminal log viewer, which is a classic developer-tool job.",
}


class ParseClassificationTests(unittest.TestCase):
    def test_parse_plain_json(self) -> None:
        item = parse_classification(json.dumps(SAMPLE), model="grok-4.7")
        self.assertEqual(item.category, "Developer Tools")
        self.assertIn("terminal", item.blurb)
        self.assertEqual(item.model, "grok-4.7")
        self.assertFalse(hasattr(item, "interest_score"))
        self.assertFalse(hasattr(item, "outreach_note"))

    def test_parse_fenced_json(self) -> None:
        raw = "```json\n" + json.dumps(SAMPLE) + "\n```"
        item = parse_classification(raw)
        self.assertEqual(item.blurb, SAMPLE["blurb"])

    def test_unknown_category_becomes_other(self) -> None:
        payload = {**SAMPLE, "category": "Spaceships"}
        self.assertEqual(parse_classification(json.dumps(payload)).category, "Other")

    def test_category_match_is_case_insensitive(self) -> None:
        payload = {**SAMPLE, "category": "developer tools"}
        self.assertEqual(parse_classification(json.dumps(payload)).category, "Developer Tools")

    def test_extract_embedded_object(self) -> None:
        raw = "Here you go:\n" + json.dumps(SAMPLE) + "\nThanks."
        self.assertEqual(extract_json_object(raw)["category"], "Developer Tools")

    def test_missing_blurb_raises(self) -> None:
        with self.assertRaises(GrokError):
            parse_classification(json.dumps({"category": "AI"}))

    def test_normalize_custom_categories(self) -> None:
        categories = parse_category_list("AI,Games")
        self.assertEqual(categories[-1], "Other")
        self.assertEqual(normalize_category("games", categories), "Games")
        self.assertEqual(normalize_category("nope", categories), "Other")


class GrokClientTests(unittest.TestCase):
    def test_classify_launch_sends_chat_completions_payload(self) -> None:
        poster = RecordingPoster([_completion(json.dumps(SAMPLE))])
        client = GrokClient(
            api_key="xai-test",
            model="grok-4.7",
            categories=DEFAULT_CATEGORIES,
            poster=poster,
        )
        launch = Launch(
            id="fixture-claymore-cli",
            name="Claymore CLI",
            tagline="Turn messy logs into a readable timeline",
            url="https://example.com/producthunt/claymore-cli",
            makers=(Maker(name="Sam Okoye", username="samokoye-sample"),),
        )
        item = client.classify_launch(launch)
        self.assertEqual(item.category, "Developer Tools")
        call = poster.calls[0]
        self.assertTrue(call["url"].endswith("/chat/completions"))
        payload = call["payload"]
        self.assertEqual(payload["model"], "grok-4.7")
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        self.assertEqual(payload["response_format"]["json_schema"]["name"], "launch_classification")
        self.assertEqual(payload["response_format"]["json_schema"]["schema"], CLASSIFICATION_SCHEMA)
        self.assertIn("Claymore CLI", payload["messages"][1]["content"])
        prompt = payload["messages"][0]["content"]
        self.assertIn("AI", prompt)
        self.assertNotIn("outreach", prompt.lower())
        self.assertNotIn("interest_score", prompt)
        self.assertTrue(call["headers"]["Authorization"].startswith("Bearer "))

    def test_user_prompt_includes_topics_not_outreach_cues(self) -> None:
        launch = Launch(
            id="1",
            name="Demo",
            tagline="A demo",
            url="https://example.com",
            topics=("Design",),
            makers=(Maker(name="Priya Raman"),),
        )
        prompt = build_user_prompt(launch)
        self.assertIn("Priya Raman", prompt)
        self.assertIn("Design", prompt)
        self.assertNotIn("first name", prompt.lower())


if __name__ == "__main__":
    unittest.main()
