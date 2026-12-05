"""Grok (xAI) client — OpenAI-compatible Chat Completions with structured JSON."""

from __future__ import annotations

import json
import re
from typing import Any

from ph_launch_radar import __version__
from ph_launch_radar.config import DEFAULT_MODEL, DEFAULT_XAI_API_BASE
from ph_launch_radar.http import HttpError, JsonPoster, UrllibPoster
from ph_launch_radar.models import Analysis, Launch

CATEGORIES = (
    "AI",
    "Developer Tools",
    "Productivity",
    "Design",
    "Marketing",
    "SaaS",
    "Consumer",
    "Infrastructure",
    "Health",
    "Finance",
    "Education",
    "Other",
)

ANALYSIS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "category",
        "interest_score",
        "interest_reason",
        "summary",
        "outreach_note",
    ],
    "properties": {
        "category": {
            "type": "string",
            "description": "One of: " + ", ".join(CATEGORIES),
        },
        "interest_score": {
            "type": "integer",
            "minimum": 0,
            "maximum": 10,
            "description": "How interesting this launch is for a launch marketer, 0-10.",
        },
        "interest_reason": {
            "type": "string",
            "description": "One or two sentences explaining the score.",
        },
        "summary": {
            "type": "string",
            "description": "A short, concrete summary of the product in 1-3 sentences.",
        },
        "outreach_note": {
            "type": "string",
            "description": "A short, friendly note the user could send to the maker.",
        },
    },
}

SYSTEM_PROMPT = """You are Grok, helping a launch marketer review a Product Hunt launch.

Return a JSON object that matches the provided schema.

Rules:
- category: pick the single best fit from: {categories}. Use Other only if none fit.
- interest_score: integer 0-10 for how noteworthy the launch is (novelty, craft, usefulness, clarity of the pitch). Be honest, not inflated.
- interest_reason: one or two sentences that justify the score. Do not invent traction, users, or facts that are not in the input.
- summary: 1-3 sentences on what the product is and who it is for, based only on the provided fields.
- outreach_note: 2-4 short sentences a person could send to the maker. Be specific, warm, and human. Do not claim you used the product. Do not pitch services, ask for money, or invent a relationship. If a maker first name is provided, use it once.
""".format(categories=", ".join(CATEGORIES))

REQUEST_TIMEOUT = 180.0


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

    @property
    def chat_completions_url(self) -> str:
        return f"{self.api_base}/chat/completions"

    def analyze_launch(self, launch: Launch) -> Analysis:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_user_prompt(launch)},
        ]
        raw = self._complete(messages)
        return parse_analysis(raw, model=self.model)

    def _complete(self, messages: list[dict[str, str]]) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.4,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "launch_analysis",
                    "strict": True,
                    "schema": ANALYSIS_SCHEMA,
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
    maker = launch.primary_maker()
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
        f"Maker first name: {maker.first_name if maker and maker.first_name else '(unknown)'}",
        f"Product Hunt URL: {launch.url or '(none)'}",
        f"Website: {launch.website or '(none)'}",
        f"Votes so far: {launch.votes_count}",
        f"Comments so far: {launch.comments_count}",
    ]
    return "\n".join(lines)


def parse_analysis(raw: str, model: str = "") -> Analysis:
    data = extract_json_object(raw)
    score = data.get("interest_score")
    try:
        score_int = int(score)
    except (TypeError, ValueError) as exc:
        raise GrokError(f"Invalid interest_score: {score!r}") from exc
    score_int = max(0, min(10, score_int))

    category = str(data.get("category") or "Other").strip() or "Other"
    if category not in CATEGORIES:
        category = "Other"

    reason = str(data.get("interest_reason") or "").strip()
    summary = str(data.get("summary") or "").strip()
    outreach = str(data.get("outreach_note") or "").strip()
    if not reason or not summary or not outreach:
        raise GrokError("Grok JSON is missing one of: interest_reason, summary, outreach_note.")

    return Analysis(
        category=category,
        interest_score=score_int,
        interest_reason=reason,
        summary=summary,
        outreach_note=outreach,
        model=model,
    )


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
