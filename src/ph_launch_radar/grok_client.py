"""Grok (xAI) client — OpenAI-compatible Chat Completions with structured JSON."""

from __future__ import annotations

import json
import re
from typing import Any

from ph_launch_radar import __version__
from ph_launch_radar.config import DEFAULT_CATEGORIES, DEFAULT_MODEL, DEFAULT_XAI_API_BASE
from ph_launch_radar.http import HttpError, JsonPoster, UrllibPoster
from ph_launch_radar.models import Classification, Launch

CLASSIFICATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["category", "blurb"],
    "properties": {
        "category": {
            "type": "string",
            "description": "The single best-fitting category from the allowed list.",
        },
        "blurb": {
            "type": "string",
            "description": (
                "One short line: what the product is, and why it belongs in that category."
            ),
        },
    },
}

SYSTEM_PROMPT = """You are Grok, assigning a Product Hunt launch to exactly one category for a daily digest.

Return a JSON object that matches the provided schema.

Rules:
- category: pick the single best fit from this list: {categories}. Use Other only if none of the other labels fit.
- blurb: one short line (roughly 15-35 words). First say what the product is, then why that category is the right bucket. Base this only on the provided fields. Do not invent traction, users, rankings, or facts that are not in the input. Do not add a sales pitch or a message to the maker.
"""

REQUEST_TIMEOUT = 180.0


class GrokError(RuntimeError):
    """Raised when the Grok API returns an error or invalid output."""


class GrokClient:
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        api_base: str = DEFAULT_XAI_API_BASE,
        categories: tuple[str, ...] = DEFAULT_CATEGORIES,
        poster: JsonPoster | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("An xAI API key is required.")
        self.api_key = api_key
        self.model = model
        self.api_base = api_base.rstrip("/")
        self.categories = categories or DEFAULT_CATEGORIES
        self.poster = poster or UrllibPoster()

    @property
    def chat_completions_url(self) -> str:
        return f"{self.api_base}/chat/completions"

    def classify_launch(self, launch: Launch) -> Classification:
        prompt = SYSTEM_PROMPT.format(categories=", ".join(self.categories))
        messages = [
            {"role": "system", "content": prompt},
            {"role": "user", "content": build_user_prompt(launch)},
        ]
        raw = self._complete(messages)
        return parse_classification(raw, categories=self.categories, model=self.model)

    def _complete(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.2,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "launch_classification",
                    "strict": True,
                    "schema": CLASSIFICATION_SCHEMA,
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


def build_user_prompt(launch: Launch) -> str:
    makers = ", ".join(
        f"{item.name}" + (f" ({item.handle})" if item.handle else "")
        for item in launch.makers
    ) or "Unknown"
    lines = [
        f"Product name: {launch.name}",
        f"Tagline: {launch.tagline or '(none)'}",
        f"Description: {launch.description or '(none)'}",
        f"Topics: {', '.join(launch.topics) or '(none)'}",
        f"Makers: {makers}",
        f"Product Hunt URL: {launch.url or '(none)'}",
        f"Website: {launch.website or '(none)'}",
        f"Votes so far: {launch.votes_count}",
        f"Daily rank: {launch.daily_rank if launch.daily_rank is not None else '(unknown)'}",
    ]
    return "\n".join(lines)


def parse_classification(
    raw: str,
    categories: tuple[str, ...] = DEFAULT_CATEGORIES,
    model: str = "",
) -> Classification:
    data = extract_json_object(raw)
    category = normalize_category(data.get("category"), categories)
    blurb = str(data.get("blurb") or "").strip()
    if not blurb:
        raise GrokError("Grok JSON is missing a blurb.")
    return Classification(category=category, blurb=blurb, model=model)


def normalize_category(value: Any, categories: tuple[str, ...]) -> str:
    text = str(value or "").strip()
    lookup = {item.casefold(): item for item in categories}
    if text.casefold() in lookup:
        return lookup[text.casefold()]
    fallback = lookup.get("other")
    return fallback or "Other"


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


def _should_fallback_to_json_object(exc: GrokError) -> bool:
    message = str(exc).lower()
    if "http 400" not in message:
        return False
    tokens = ("response_format", "json_schema", "unrecognized", "invalid", "unsupported")
    return any(token in message for token in tokens)
