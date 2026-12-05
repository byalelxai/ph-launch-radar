"""Product Hunt GraphQL v2 client."""

from __future__ import annotations

from typing import Any

from ph_launch_radar import __version__
from ph_launch_radar.config import DEFAULT_PH_API_URL
from ph_launch_radar.http import HttpError, JsonPoster, UrllibPoster
from ph_launch_radar.models import Launch, Maker

POSTS_QUERY = """
query DailyLaunches($after: DateTime, $before: DateTime, $first: Int, $cursor: String, $order: PostsOrder) {
  posts(postedAfter: $after, postedBefore: $before, first: $first, after: $cursor, order: $order) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        name
        tagline
        description
        slug
        url
        website
        votesCount
        commentsCount
        dailyRank
        createdAt
        topics(first: 10) {
          edges {
            node {
              name
            }
          }
        }
        makers {
          name
          username
          headline
          url
        }
        user {
          name
          username
        }
      }
    }
  }
}
""".strip()

PAGE_SIZE = 20
REQUEST_TIMEOUT = 30.0


class ProductHuntError(RuntimeError):
    """Raised when the Product Hunt API returns an error."""


class ProductHuntClient:
    def __init__(
        self,
        token: str,
        api_url: str = DEFAULT_PH_API_URL,
        poster: JsonPoster | None = None,
    ) -> None:
        if not token:
            raise ValueError("A Product Hunt developer token is required.")
        self.token = token
        self.api_url = api_url
        self.poster = poster or UrllibPoster()

    def fetch_launches(
        self,
        posted_after: str,
        posted_before: str,
        limit: int = 10,
        order: str = "VOTES",
    ) -> list[Launch]:
        if limit < 1:
            raise ValueError("limit must be at least 1")

        launches: list[Launch] = []
        cursor: str | None = None
        remaining = limit

        while remaining > 0:
            page_size = min(PAGE_SIZE, remaining)
            data = self._query(
                {
                    "after": posted_after,
                    "before": posted_before,
                    "first": page_size,
                    "cursor": cursor,
                    "order": order,
                }
            )
            connection = (data.get("posts") or {}) if data else {}
            edges = connection.get("edges") or []
            for edge in edges:
                node = (edge or {}).get("node") or {}
                launches.append(parse_post(node))
                if len(launches) >= limit:
                    return launches

            page_info = connection.get("pageInfo") or {}
            if not page_info.get("hasNextPage"):
                break
            cursor = page_info.get("endCursor")
            if not cursor:
                break
            remaining = limit - len(launches)

        return launches

    def _query(self, variables: dict[str, Any]) -> dict[str, Any]:
        payload = {"query": POSTS_QUERY, "variables": variables}
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"ph-launch-radar/{__version__}",
        }
        try:
            body = self.poster.post_json(
                self.api_url, payload, headers, timeout=REQUEST_TIMEOUT
            )
        except HttpError as exc:
            raise ProductHuntError(str(exc)) from exc

        errors = body.get("errors")
        if errors:
            messages = "; ".join(
                str(err.get("message") or err) for err in errors if err
            )
            raise ProductHuntError(f"Product Hunt GraphQL error: {messages}")

        data = body.get("data")
        if not isinstance(data, dict):
            raise ProductHuntError("Product Hunt response did not include a data object.")
        return data


def parse_post(node: dict[str, Any]) -> Launch:
    topics = _topic_names(node.get("topics"))
    makers = tuple(_parse_maker(item) for item in (node.get("makers") or []) if item)
    hunter = node.get("user") or {}
    return Launch(
        id=str(node.get("id") or ""),
        name=str(node.get("name") or "").strip() or "Untitled",
        tagline=str(node.get("tagline") or "").strip(),
        description=_optional_str(node.get("description")),
        slug=str(node.get("slug") or ""),
        url=str(node.get("url") or ""),
        website=_optional_str(node.get("website")),
        votes_count=_as_int(node.get("votesCount")),
        comments_count=_as_int(node.get("commentsCount")),
        daily_rank=_optional_int(node.get("dailyRank")),
        created_at=_optional_str(node.get("createdAt")),
        topics=tuple(topics),
        makers=makers,
        hunter_name=_optional_str((hunter or {}).get("name")),
        hunter_username=_optional_str((hunter or {}).get("username")),
    )


def _topic_names(topics: Any) -> list[str]:
    if not topics:
        return []
    if isinstance(topics, dict):
        names: list[str] = []
        for edge in topics.get("edges") or []:
            name = ((edge or {}).get("node") or {}).get("name")
            if name:
                names.append(str(name))
        if not names:
            for node in topics.get("nodes") or []:
                name = (node or {}).get("name")
                if name:
                    names.append(str(name))
        return names
    if isinstance(topics, list):
        return [str(item) for item in topics if item]
    return []


def _parse_maker(item: dict[str, Any]) -> Maker:
    return Maker(
        name=str(item.get("name") or "").strip() or "Unknown maker",
        username=_optional_str(item.get("username")),
        headline=_optional_str(item.get("headline")),
        url=_optional_str(item.get("url")),
    )


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _optional_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
