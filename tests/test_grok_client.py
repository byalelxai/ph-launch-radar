import json
import unittest
from typing import Any

from ph_launch_radar.grok_client import (
    ANALYSIS_SCHEMA,
    GrokClient,
    GrokError,
    build_user_prompt,
    extract_json_object,
    parse_analysis,
)
from ph_launch_radar.models import Launch, Maker


class RecordingPoster:
    def __init__(self, responses: list[dict[str, Any]] | None = None, errors: list[Exception] | None = None) -> None:
        self.responses = list(responses or [])
        self.errors = list(errors or [])
        self.calls: list[dict[str, Any]] = []

    def post_json(self, url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
        self.calls.append({"url": url, "payload": payload, "headers": headers, "timeout": timeout})
        if self.errors:
            raise self.errors.pop(0)
        if not self.responses:
            raise AssertionError("Unexpected extra HTTP call")
        return self.responses.pop(0)


def _completion(content: str) -> dict[str, Any]:
    return {"choices": [{"message": {"role": "assistant", "content": content}}]}


SAMPLE_ANALYSIS = {
    "category": "Developer Tools",
    "interest_score": 7,
    "interest_reason": "A sharp, useful tool.",
    "summary": "A CLI that makes logs readable.",
    "outreach_note": "Hi Sam — this looks useful.",
}


class ParseAnalysisTests(unittest.TestCase):
    def test_parse_plain_json(self) -> None:
        analysis = parse_analysis(json.dumps(SAMPLE_ANALYSIS), model="grok-4.7")
        self.assertEqual(analysis.category, "Developer Tools")
        self.assertEqual(analysis.interest_score, 7)
        self.assertEqual(analysis.model, "grok-4.7")

    def test_parse_fenced_json(self) -> None:
        raw = "```json\n" + json.dumps(SAMPLE_ANALYSIS) + "\n```"
        analysis = parse_analysis(raw)
        self.assertEqual(analysis.summary, SAMPLE_ANALYSIS["summary"])

    def test_score_is_clamped(self) -> None:
        payload = {**SAMPLE_ANALYSIS, "interest_score": 15}
        self.assertEqual(parse_analysis(json.dumps(payload)).interest_score, 10)
        payload = {**SAMPLE_ANALYSIS, "interest_score": -3}
        self.assertEqual(parse_analysis(json.dumps(payload)).interest_score, 0)

    def test_unknown_category_becomes_other(self) -> None:
        payload = {**SAMPLE_ANALYSIS, "category": "Spaceships"}
        self.assertEqual(parse_analysis(json.dumps(payload)).category, "Other")

    def test_extract_embedded_object(self) -> None:
        raw = "Here you go:\n" + json.dumps(SAMPLE_ANALYSIS) + "\nThanks."
        self.assertEqual(extract_json_object(raw)["interest_score"], 7)

    def test_missing_fields_raise(self) -> None:
        with self.assertRaises(GrokError):
            parse_analysis(json.dumps({"category": "AI", "interest_score": 4}))


class GrokClientTests(unittest.TestCase):
    def test_analyze_launch_sends_chat_completions_payload(self) -> None:
        poster = RecordingPoster([_completion(json.dumps(SAMPLE_ANALYSIS))])
        client = GrokClient(api_key="xai-test", model="grok-4.7", poster=poster)
        launch = Launch(
            id="fixture-claymore-cli",
            name="Claymore CLI",
            tagline="Turn messy logs into a readable timeline",
            url="https://example.com/producthunt/claymore-cli",
            makers=(Maker(name="Sam Okoye", username="samokoye-sample"),),
        )
        analysis = client.analyze_launch(launch)
        self.assertEqual(analysis.interest_score, 7)
        call = poster.calls[0]
        self.assertTrue(call["url"].endswith("/chat/completions"))
        payload = call["payload"]
        self.assertEqual(payload["model"], "grok-4.7")
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        self.assertEqual(payload["response_format"]["json_schema"]["schema"], ANALYSIS_SCHEMA)
        self.assertIn("Claymore CLI", payload["messages"][1]["content"])
        self.assertTrue(call["headers"]["Authorization"].startswith("Bearer "))

    def test_user_prompt_includes_maker_first_name(self) -> None:
        launch = Launch(
            id="1",
            name="Demo",
            tagline="A demo",
            url="https://example.com",
            makers=(Maker(name="Priya Raman"),),
        )
        prompt = build_user_prompt(launch)
        self.assertIn("Priya", prompt)
        self.assertIn("Demo", prompt)


if __name__ == "__main__":
    unittest.main()
