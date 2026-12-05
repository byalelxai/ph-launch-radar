"""Grok (xAI) client — OpenAI-compatible Chat Completions with structured JSON."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Iterable

from ph_launch_radar import __version__
from ph_launch_radar.config import (
    DEFAULT_MAX_CATEGORIES,
    DEFAULT_MODEL,
    DEFAULT_XAI_API_BASE,
    UNCATEGORIZED,
)
from ph_launch_radar.http import HttpError, JsonPoster, UrllibPoster
from ph_launch_radar.models import Classification, Launch, TopicGroup

DAY_CLASSIFICATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["groups", "products"],
    "properties": {
        "groups": {
            "type": "array",
            "description": "Readable category groups, each made from Product Hunt topics.",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["category", "topics"],
                "properties": {
                    "category": {"type": "string"},
                    "topics": {"type": "array", "items": {"type": "string"}},
                },
            },
        },
        "products": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "categories", "blurb"],
                "properties": {
                    "id": {"type": "string"},
                    "categories": {"type": "array", "items": {"type": "string"}},
                    "blurb": {"type": "string"},
                },
            },
        },
    },
}

SYSTEM_PROMPT = """You are Grok, building a daily Product Hunt digest from each launch's official Product Hunt topics.

Return a JSON object that matches the provided schema.

Rules:
- groups: merge near-duplicate or overly granular Product Hunt topics from today's list into readable category groups. Example: "Artificial Intelligence" and "AI Agents" can become a group named "AI". Prefer short, recognizable names.
- Do not invent topics. Every topic listed in a group must appear in the input topic list. Place every input topic in exactly one group.
- {override_rule}
- products: for each launch, choose categories only from groups that contain at least one of that launch's own Product Hunt topics. The first category is the primary one.
- Assign at most {max_categories} categor{category_noun} per product. Only add a second category when the product's topics clearly belong to two different groups.
- blurb: one short line (roughly 15-35 words) about what the product is and why the primary category fits, based only on the provided fields and topics. Do not invent traction, users, rankings, or facts that are not in the input. Do not add a sales pitch or a message to the maker.
"""

OVERRIDE_RULE = (
    'Map the Product Hunt topics onto this fixed category list, and use only these labels: {categories}. '
    'Use Other only when none of the other labels fit a topic.'
)
DERIVED_RULE = (
    "Derive category names from the Product Hunt topics themselves. Do not use a pre-set list."
)

REQUEST_TIMEOUT = 180.0


@dataclass(frozen=True)
class DayClassification:
    groups: tuple[TopicGroup, ...]
    products: dict[str, Classification]
    model: str = ""


class GrokError(RuntimeError):
    """Raised when the Grok API returns an error or invalid output."""


class GrokClient:
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        api_base: str = DEFAULT_XAI_API_BASE,
        poster: JsonPoster | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("An xAI API key is required.")
        self.api_key = api_key
        self.model = model
        self.api_base = api_base.rstrip("/")
        self.poster = poster or UrllibPoster()
        self.last_usage: dict[str, Any] | None = None

    @property
    def chat_completions_url(self) -> str:
        return f"{self.api_base}/chat/completions"

    def classify_day(
        self,
        launches: list[Launch],
        *,
        max_categories: int = DEFAULT_MAX_CATEGORIES,
        override_categories: tuple[str, ...] | None = None,
    ) -> DayClassification:
        if max_categories < 1:
            raise ValueError("max_categories must be at least 1")
        messages = [
            {"role": "system", "content": build_system_prompt(max_categories, override_categories)},
            {"role": "user", "content": build_day_prompt(launches, max_categories, override_categories)},
        ]
        raw = self._complete(messages)
        return parse_day_classification(
            raw,
            launches,
            max_categories=max_categories,
            override_categories=override_categories,
            model=self.model,
        )

    def _complete(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "day_classification",
                    "strict": True,
                    "schema": DAY_CLASSIFICATION_SCHEMA,
                },
            },
        }
        try:
            body = self._post(payload)
        except GrokError as exc:
            if _should_fallback_to_json_object(exc):
                payload["response_format"] = {"type": "json_object"}
                body = self._post(payload)
            else:
                raise

        self.last_usage = sanitize_usage(body.get("usage"))
        try:
            content = body["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise GrokError("Unexpected Grok Chat Completions response shape.") from exc
        if not isinstance(content, str) or not content.strip():
            raise GrokError("Grok returned an empty message.")
        return content

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"ph-launch-radar/{__version__}",
        }
        try:
            return self.poster.post_json(
                self.chat_completions_url,
                payload,
                headers,
                timeout=REQUEST_TIMEOUT,
            )
        except HttpError as exc:
            raise GrokError(str(exc)) from exc


def build_system_prompt(
    max_categories: int,
    override_categories: tuple[str, ...] | None,
) -> str:
    if override_categories:
        override_rule = OVERRIDE_RULE.format(categories=", ".join(override_categories))
    else:
        override_rule = DERIVED_RULE
    noun = "y" if max_categories == 1 else "ies"
    return SYSTEM_PROMPT.format(
        override_rule=override_rule,
        max_categories=max_categories,
        category_noun=noun,
    )


def build_day_prompt(
    launches: list[Launch],
    max_categories: int = DEFAULT_MAX_CATEGORIES,
    override_categories: tuple[str, ...] | None = None,
) -> str:
    topics = collect_topics(launches)
    lines = [
        f"Max categories per product: {max_categories}",
        "Product Hunt topics in today's list: " + (", ".join(topics) if topics else "(none)"),
    ]
    if override_categories:
        lines.append("Override category list: " + ", ".join(override_categories))
    lines.append("")
    for launch in launches:
        lines.extend(
            [
                f"ID: {launch.id}",
                f"Product name: {launch.name}",
                f"Tagline: {launch.tagline or '(none)'}",
                f"Description: {launch.description or '(none)'}",
                f"Product Hunt topics: {', '.join(launch.topics) or '(none)'}",
                "",
            ]
        )
    return "\n".join(lines).strip()


def collect_topics(launches: Iterable[Launch]) -> tuple[str, ...]:
    seen: dict[str, str] = {}
    for launch in launches:
        for topic in launch.topics:
            name = str(topic).strip()
            if not name:
                continue
            key = name.casefold()
            if key not in seen:
                seen[key] = name
    return tuple(seen.values())


def parse_day_classification(
    raw: str,
    launches: list[Launch],
    *,
    max_categories: int = DEFAULT_MAX_CATEGORIES,
    override_categories: tuple[str, ...] | None = None,
    model: str = "",
) -> DayClassification:
    data = extract_json_object(raw)
    allowed_topics = collect_topics(launches)
    groups = parse_groups(data.get("groups"), allowed_topics, override_categories)
    if not groups:
        groups = fallback_groups(allowed_topics, override_categories)
    assignments = parse_product_assignments(data.get("products"))
    products = apply_assignments(
        launches,
        groups,
        assignments,
        max_categories=max_categories,
        override_categories=override_categories,
        model=model,
    )
    return DayClassification(groups=groups, products=products, model=model)


def parse_groups(
    raw_groups: Any,
    allowed_topics: tuple[str, ...],
    override_categories: tuple[str, ...] | None,
) -> tuple[TopicGroup, ...]:
    if not isinstance(raw_groups, list):
        return ()
    allowed_lookup = {topic.casefold(): topic for topic in allowed_topics}
    override_lookup = _name_lookup(override_categories or ())
    groups: list[TopicGroup] = []
    seen_categories: set[str] = set()
    claimed_topics: set[str] = set()
    for raw in raw_groups:
        if not isinstance(raw, dict):
            continue
        category = str(raw.get("category") or "").strip()
        if not category:
            continue
        if override_lookup:
            category = override_lookup.get(category.casefold(), category)
            if category.casefold() not in override_lookup:
                continue
        key = category.casefold()
        if key in seen_categories:
            continue
        topics: list[str] = []
        for item in raw.get("topics") or []:
            name = str(item or "").strip()
            if not name:
                continue
            canonical = allowed_lookup.get(name.casefold())
            if not canonical or canonical.casefold() in claimed_topics:
                continue
            topics.append(canonical)
            claimed_topics.add(canonical.casefold())
        if not topics:
            continue
        seen_categories.add(key)
        groups.append(TopicGroup(category=category, topics=tuple(topics)))
    return tuple(groups)


def fallback_groups(
    allowed_topics: tuple[str, ...],
    override_categories: tuple[str, ...] | None,
) -> tuple[TopicGroup, ...]:
    if override_categories:
        other = next((name for name in override_categories if name.casefold() == "other"), "Other")
        if allowed_topics:
            return (TopicGroup(category=other, topics=allowed_topics),)
        return ()
    return tuple(TopicGroup(category=topic, topics=(topic,)) for topic in allowed_topics)


def parse_product_assignments(raw_products: Any) -> dict[str, dict[str, Any]]:
    items: list[Any]
    if isinstance(raw_products, dict):
        items = [{"id": key, **value} for key, value in raw_products.items() if isinstance(value, dict)]
    elif isinstance(raw_products, list):
        items = raw_products
    else:
        items = []
    assignments: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        product_id = str(item.get("id") or "").strip()
        if not product_id:
            continue
        raw_cats = item.get("categories")
        if not isinstance(raw_cats, (list, tuple)):
            raw_cats = [item["category"]] if item.get("category") else []
        categories = tuple(str(name).strip() for name in raw_cats if str(name).strip())
        assignments[product_id] = {
            "categories": categories,
            "blurb": str(item.get("blurb") or "").strip(),
        }
    return assignments


def apply_assignments(
    launches: list[Launch],
    groups: tuple[TopicGroup, ...],
    assignments: dict[str, dict[str, Any]],
    *,
    max_categories: int,
    override_categories: tuple[str, ...] | None,
    model: str = "",
) -> dict[str, Classification]:
    results: dict[str, Classification] = {}
    for launch in launches:
        raw = assignments.get(launch.id) or {}
        categories = grounded_categories(
            launch,
            raw.get("categories") or (),
            groups,
            max_categories=max_categories,
            override_categories=override_categories,
        )
        blurb = str(raw.get("blurb") or "").strip()
        if not blurb:
            blurb = fallback_blurb(launch, categories)
        results[launch.id] = Classification(categories=categories, blurb=blurb, model=model)
    return results


def grounded_categories(
    launch: Launch,
    requested: Iterable[str],
    groups: tuple[TopicGroup, ...],
    *,
    max_categories: int,
    override_categories: tuple[str, ...] | None,
) -> tuple[str, ...]:
    topic_map = topic_to_category(groups)
    group_lookup = _name_lookup(group.category for group in groups)
    override_lookup = _name_lookup(override_categories or ())
    eligible = categories_from_topics(launch, groups, max_categories=max(max_categories, 8))

    chosen: list[str] = []
    seen: set[str] = set()

    def add(name: str) -> None:
        label = group_lookup.get(name.casefold()) or override_lookup.get(name.casefold()) or name
        if override_lookup and label.casefold() not in override_lookup:
            return
        key = label.casefold()
        if key in seen:
            return
        if key not in {item.casefold() for item in eligible} and key != UNCATEGORIZED.casefold():
            return
        seen.add(key)
        chosen.append(label)

    for name in requested:
        text = str(name or "").strip()
        if text:
            add(text)
        if len(chosen) >= max_categories:
            return tuple(chosen)

    for name in eligible:
        add(name)
        if len(chosen) >= max_categories:
            return tuple(chosen)

    if chosen:
        return tuple(chosen[:max_categories])
    if override_lookup:
        other = next((name for name in (override_categories or ()) if name.casefold() == "other"), "Other")
        return (other,)
    if launch.topics:
        # Last resort: use the first original PH topic as its own category.
        return (launch.topics[0],)
    return (UNCATEGORIZED,)


def categories_from_topics(
    launch: Launch,
    groups: tuple[TopicGroup, ...],
    *,
    max_categories: int,
) -> tuple[str, ...]:
    topic_map = topic_to_category(groups)
    found: list[str] = []
    seen: set[str] = set()
    for topic in launch.topics:
        category = topic_map.get(topic.casefold())
        if not category:
            continue
        key = category.casefold()
        if key in seen:
            continue
        seen.add(key)
        found.append(category)
        if len(found) >= max_categories:
            break
    return tuple(found)


def topic_to_category(groups: tuple[TopicGroup, ...]) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for group in groups:
        mapping[group.category.casefold()] = group.category
        for topic in group.topics:
            mapping[topic.casefold()] = group.category
    return mapping



def fallback_blurb(launch: Launch, categories: tuple[str, ...]) -> str:
    topic_list = ", ".join(launch.topics) or "no Product Hunt topics"
    primary = categories[0] if categories else UNCATEGORIZED
    what = launch.tagline or launch.name
    return f"{what} — filed under {primary} from Product Hunt topics: {topic_list}."



def sanitize_usage(raw: Any) -> dict[str, Any] | None:
    """Keep numeric token counts only; never store request headers or payloads."""
    if not isinstance(raw, dict):
        return None
    allowed = {
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "reasoning_tokens",
        "cached_tokens",
        "prompt_tokens_details",
        "completion_tokens_details",
    }
    cleaned: dict[str, Any] = {}
    for key, value in raw.items():
        if key not in allowed:
            continue
        if isinstance(value, (int, float)):
            cleaned[key] = value
        elif isinstance(value, dict):
            details = {
                inner_key: inner_val
                for inner_key, inner_val in value.items()
                if isinstance(inner_val, (int, float))
            }
            if details:
                cleaned[key] = details
    return cleaned or None


def extract_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    fenced = re.match(r"^```(?:json)?\s*(.*?)\s*```$", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        text = fenced.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise GrokError("Grok did not return a JSON object.")
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise GrokError("Failed to parse Grok JSON output.") from exc
    if not isinstance(parsed, dict):
        raise GrokError("Grok JSON root must be an object.")
    return parsed


def _name_lookup(names: Iterable[str]) -> dict[str, str]:
    return {name.casefold(): name for name in names if name}


def _should_fallback_to_json_object(exc: GrokError) -> bool:
    message = str(exc).lower()
    if "http 400" not in message:
        return False
    tokens = ("response_format", "json_schema", "unrecognized", "invalid", "unsupported")
    return any(token in message for token in tokens)
