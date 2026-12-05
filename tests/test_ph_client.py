import unittest
from typing import Any

from ph_launch_radar.models import Launch
from ph_launch_radar.ph_client import POSTS_QUERY, ProductHuntClient, ProductHuntError, parse_post


class RecordingPoster:
    def __init__(self, responses: list[dict[str, Any]]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def post_json(self, url: str, payload: dict[str, Any], headers: dict[str, str], timeout: float) -> dict[str, Any]:
        self.calls.append({"url": url, "payload": payload, "headers": headers, "timeout": timeout})
        if not self.responses:
            raise AssertionError("Unexpected extra HTTP call")
        return self.responses.pop(0)


def _edge(node: dict[str, Any]) -> dict[str, Any]:
    return {"node": node}


class ParsePostTests(unittest.TestCase):
    def test_parse_post_maps_graphql_shape(self) -> None:
        launch = parse_post(
            {
                "id": "123",
                "name": "Harbor Notes",
                "tagline": "Notes for people who think in outlines",
                "description": "A notes app.",
                "slug": "harbor-notes",
                "url": "https://example.com/producthunt/harbor-notes",
                "website": "https://example.com/harbor-notes",
                "votesCount": 10,
                "commentsCount": 2,
                "dailyRank": 4,
                "createdAt": "2026-01-15T08:00:00-08:00",
                "topics": {"edges": [{"node": {"name": "Notes"}}]},
                "makers": [
                    {
                        "name": "Ada Example",
                        "username": "ada-example",
                        "headline": "Maker",
                        "url": "https://example.com/ada",
                    }
                ],
                "user": {"name": "Ada Example", "username": "ada-example"},
            }
        )
        self.assertEqual(launch.id, "123")
        self.assertEqual(launch.topics, ("Notes",))
        self.assertEqual(launch.daily_rank, 4)
        self.assertEqual(launch.makers[0].handle, "@ada-example")
        self.assertEqual(launch.hunter_username, "ada-example")

    def test_parse_post_accepts_topic_nodes(self) -> None:
        launch = parse_post(
            {
                "id": "1",
                "name": "Demo",
                "tagline": "A demo",
                "url": "https://example.com",
                "topics": {"nodes": [{"name": "AI"}]},
            }
        )
        self.assertEqual(launch.topics, ("AI",))


class ProductHuntClientTests(unittest.TestCase):
    def test_fetch_paginates_until_limit(self) -> None:
        first = {
            "data": {
                "posts": {
                    "pageInfo": {"hasNextPage": True, "endCursor": "cursor-1"},
                    "edges": [
                        _edge({"id": "1", "name": "One", "tagline": "t", "url": "https://example.com/1"}),
                        _edge({"id": "2", "name": "Two", "tagline": "t", "url": "https://example.com/2"}),
                    ],
                }
            }
        }
        second = {
            "data": {
                "posts": {
                    "pageInfo": {"hasNextPage": False, "endCursor": "cursor-2"},
                    "edges": [
                        _edge({"id": "3", "name": "Three", "tagline": "t", "url": "https://example.com/3"}),
                        _edge({"id": "4", "name": "Four", "tagline": "t", "url": "https://example.com/4"}),
                    ],
                }
            }
        }
        poster = RecordingPoster([first, second])
        client = ProductHuntClient(token="test-token", poster=poster)
        launches = client.fetch_launches(
            posted_after="2026-01-15T00:00:00-08:00",
            posted_before="2026-01-16T00:00:00-08:00",
            limit=3,
        )
        self.assertEqual([item.id for item in launches], ["1", "2", "3"])
        self.assertEqual(len(poster.calls), 2)
        self.assertEqual(poster.calls[0]["payload"]["query"], POSTS_QUERY)
        self.assertEqual(poster.calls[0]["payload"]["variables"]["first"], 3)
        self.assertEqual(poster.calls[1]["payload"]["variables"]["cursor"], "cursor-1")
        self.assertTrue(poster.calls[0]["headers"]["Authorization"].startswith("Bearer "))
        self.assertNotIn("test-token", str(launches))

    def test_graphql_errors_are_raised(self) -> None:
        poster = RecordingPoster([{"errors": [{"message": "rate limited"}]}])
        client = ProductHuntClient(token="test-token", poster=poster)
        with self.assertRaisesRegex(ProductHuntError, "rate limited"):
            client.fetch_launches("a", "b", limit=1)

    def test_results_are_launch_instances(self) -> None:
        poster = RecordingPoster(
            [
                {
                    "data": {
                        "posts": {
                            "pageInfo": {"hasNextPage": False},
                            "edges": [
                                _edge({"id": "9", "name": "Nine", "tagline": "t", "url": "https://example.com/9"})
                            ],
                        }
                    }
                }
            ]
        )
        client = ProductHuntClient(token="test-token", poster=poster)
        launches = client.fetch_launches("a", "b", limit=5)
        self.assertIsInstance(launches[0], Launch)
        self.assertEqual(launches[0].name, "Nine")


if __name__ == "__main__":
    unittest.main()
