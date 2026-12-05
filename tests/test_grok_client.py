import json
import unittest
from typing import Any

from ph_launch_radar.config import parse_category_list
from ph_launch_radar.grok_client import (
    DAY_CLASSIFICATION_SCHEMA,
    GrokClient,
    GrokError,
    apply_assignments,
    build_day_prompt,
    build_system_prompt,
    collect_topics,
    extract_json_object,
    grounded_categories,
    parse_day_classification,
    parse_groups,
)
from ph_launch_radar.models import Launch, Maker, TopicGroup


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


def _launch(launch_id: str, name: str, topics: tuple[str, ...]) -> Launch:
    return Launch(
        id=launch_id,
        name=name,
        tagline=f"{name} tagline",
        url=f"https://example.com/producthunt/{launch_id}",
        topics=topics,
        makers=(Maker(name="Sam Okoye", username="samokoye-sample"),),
    )


SAMPLE_DAY = {
    "groups": [
        {"category": "AI", "topics": ["Artificial Intelligence", "AI Agents", "Machine Learning"]},
        {"category": "Developer Tools", "topics": ["Developer Tools", "APIs"]},
        {"category": "Productivity", "topics": ["Productivity", "Email"]},
    ],
    "products": [
        {
            "id": "fixture-quilt-agents",
            "categories": ["AI"],
            "blurb": "Research agents filed under AI from their Artificial Intelligence and AI Agents topics.",
        },
        {
            "id": "fixture-driftline-models",
            "categories": ["AI", "Developer Tools"],
            "blurb": "On-device models that sit in AI, with a Developer Tools secondary from that topic.",
        },
        {
            "id": "fixture-northstar-inbox",
            "categories": ["Productivity"],
            "blurb": "An email briefing client in Productivity.",
        },
    ],
}

LAUNCHES = [
    _launch("fixture-quilt-agents", "Quilt Agents", ("Artificial Intelligence", "AI Agents")),
    _launch(
        "fixture-driftline-models",
        "Driftline Models",
        ("Artificial Intelligence", "Machine Learning", "Developer Tools"),
    ),
    _launch("fixture-northstar-inbox", "Northstar Inbox", ("Email", "Productivity")),
]


class ParseDayTests(unittest.TestCase):
    def test_parse_merges_topics_and_keeps_primary(self) -> None:
        result = parse_day_classification(json.dumps(SAMPLE_DAY), LAUNCHES, max_categories=1, model="grok-4.7")
        self.assertEqual([group.category for group in result.groups], ["AI", "Developer Tools", "Productivity"])
        self.assertEqual(result.products["fixture-quilt-agents"].category, "AI")
        self.assertEqual(result.products["fixture-quilt-agents"].categories, ("AI",))
        self.assertEqual(result.products["fixture-driftline-models"].categories, ("AI",))
        ai = next(group for group in result.groups if group.category == "AI")
        self.assertIn("Artificial Intelligence", ai.topics)
        self.assertIn("AI Agents", ai.topics)

    def test_second_category_allowed_when_topics_span_groups(self) -> None:
        result = parse_day_classification(json.dumps(SAMPLE_DAY), LAUNCHES, max_categories=2)
        self.assertEqual(
            result.products["fixture-driftline-models"].categories,
            ("AI", "Developer Tools"),
        )
        self.assertEqual(result.products["fixture-quilt-agents"].categories, ("AI",))

    def test_invented_topics_and_ungrounded_categories_are_dropped(self) -> None:
        raw = {
            "groups": [
                {"category": "AI", "topics": ["Artificial Intelligence", "Spaceships"]},
                {"category": "Cooking", "topics": ["Not A Real Topic"]},
            ],
            "products": [
                {
                    "id": "fixture-quilt-agents",
                    "categories": ["AI", "Cooking"],
                    "blurb": "Should not keep Cooking.",
                }
            ],
        }
        result = parse_day_classification(json.dumps(raw), LAUNCHES, max_categories=2)
        self.assertEqual(result.groups[0].topics, ("Artificial Intelligence",))
        self.assertTrue(all(group.category != "Cooking" for group in result.groups))
        self.assertEqual(result.products["fixture-quilt-agents"].categories, ("AI",))

    def test_parse_fenced_json_and_extract_embedded(self) -> None:
        raw = "```json\n" + json.dumps(SAMPLE_DAY) + "\n```"
        result = parse_day_classification(raw, LAUNCHES, max_categories=1)
        self.assertEqual(result.products["fixture-northstar-inbox"].category, "Productivity")
        embedded = "Here you go:\n" + json.dumps(SAMPLE_DAY) + "\nThanks."
        self.assertEqual(extract_json_object(embedded)["groups"][0]["category"], "AI")

    def test_missing_json_raises(self) -> None:
        with self.assertRaises(GrokError):
            parse_day_classification("not json at all", LAUNCHES)

    def test_override_list_is_respected(self) -> None:
        override = parse_category_list("AI,Developer Tools")
        raw = {
            "groups": [
                {"category": "AI", "topics": ["Artificial Intelligence", "AI Agents", "Machine Learning"]},
                {"category": "Developer Tools", "topics": ["Developer Tools", "APIs"]},
                {"category": "Productivity", "topics": ["Productivity", "Email"]},
            ],
            "products": [
                {
                    "id": "fixture-northstar-inbox",
                    "categories": ["Productivity"],
                    "blurb": "This override has no Productivity label.",
                }
            ],
        }
        # Northstar's topics are Email/Productivity, which are not in allowed override groups
        # after Productivity is dropped, so it should fall back to Other.
        result = parse_day_classification(
            json.dumps(raw),
            LAUNCHES,
            max_categories=1,
            override_categories=override,
        )
        self.assertTrue(all(group.category in override for group in result.groups))
        self.assertEqual(result.products["fixture-northstar-inbox"].category, "Other")


class GroundingTests(unittest.TestCase):
    def test_collect_topics_is_unique_and_stable(self) -> None:
        self.assertEqual(
            collect_topics(LAUNCHES)[:3],
            ("Artificial Intelligence", "AI Agents", "Machine Learning"),
        )

    def test_grounded_categories_follow_product_topics(self) -> None:
        groups = (
            TopicGroup("AI", ("Artificial Intelligence", "AI Agents")),
            TopicGroup("Developer Tools", ("Developer Tools",)),
        )
        launch = LAUNCHES[1]
        self.assertEqual(
            grounded_categories(launch, ["Design", "AI"], groups, max_categories=2, override_categories=None),
            ("AI", "Developer Tools"),
        )


class GrokClientTests(unittest.TestCase):
    def test_classify_day_sends_one_chat_completions_payload(self) -> None:
        poster = RecordingPoster([_completion(json.dumps(SAMPLE_DAY))])
        client = GrokClient(api_key="xai-test", model="grok-4.7", poster=poster)
        result = client.classify_day(LAUNCHES, max_categories=2)
        self.assertEqual(result.products["fixture-driftline-models"].categories, ("AI", "Developer Tools"))
        self.assertEqual(len(poster.calls), 1)
        call = poster.calls[0]
        self.assertTrue(call["url"].endswith("/chat/completions"))
        payload = call["payload"]
        self.assertEqual(payload["model"], "grok-4.7")
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        self.assertEqual(payload["response_format"]["json_schema"]["name"], "day_classification")
        self.assertEqual(payload["response_format"]["json_schema"]["schema"], DAY_CLASSIFICATION_SCHEMA)
        prompt = payload["messages"][1]["content"]
        self.assertIn("Artificial Intelligence", prompt)
        self.assertIn("AI Agents", prompt)
        self.assertIn("fixture-quilt-agents", prompt)
        system = payload["messages"][0]["content"]
        self.assertIn("Do not invent topics", system)
        self.assertNotIn("interest_score", system)
        self.assertTrue(call["headers"]["Authorization"].startswith("Bearer "))

    def test_system_prompt_mentions_override_when_set(self) -> None:
        prompt = build_system_prompt(1, ("AI", "Design", "Other"))
        self.assertIn("AI, Design, Other", prompt)
        derived = build_system_prompt(1, None)
        self.assertIn("Do not use a pre-set list", derived)
        self.assertIn("Quilt Agents", build_day_prompt(LAUNCHES, 1, None))


if __name__ == "__main__":
    unittest.main()
