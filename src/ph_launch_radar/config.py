"""Environment and runtime configuration."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODEL = "grok-4.7"
DEFAULT_XAI_API_BASE = "https://api.x.ai/v1"
DEFAULT_PH_API_URL = "https://api.producthunt.com/v2/api/graphql"
PH_TIMEZONE = "America/Los_Angeles"
DEFAULT_LIMIT = 10
DEFAULT_PER_CATEGORY = 3
DEFAULT_ORDER = "VOTES"
DEFAULT_MAX_CATEGORIES = 1
UNCATEGORIZED = "Uncategorized"
PRODUCT_HUNT_HOME = "https://www.producthunt.com/"
ATTRIBUTION_LINE = (
    "Launch data from Product Hunt (https://www.producthunt.com/). "
    "This project is for personal, non-commercial use and is not affiliated with Product Hunt."
)
ATTRIBUTION_MARKDOWN = (
    "Launch data from [Product Hunt](https://www.producthunt.com/). "
    "This project is for personal, non-commercial use and is not affiliated with Product Hunt."
)


def load_dotenv(path: Path | None = None) -> Path | None:
    """Load KEY=VALUE pairs from a .env file if present.

    Existing environment variables are not overwritten. This helper avoids
    a python-dotenv dependency.
    """
    candidates: list[Path] = []
    if path is not None:
        candidates.append(path)
    else:
        candidates.append(Path.cwd() / ".env")
        candidates.append(Path(__file__).resolve().parents[2] / ".env")

    env_path = next((p for p in candidates if p.is_file()), None)
    if env_path is None:
        return None

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export ") :].strip()
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value
    return env_path


def parse_category_list(value: str | None) -> tuple[str, ...] | None:
    """Parse an optional comma-separated override list.

    Returns None when the value is empty, meaning categories should be
    derived from Product Hunt topics. If a list is provided and it does
    not include Other, Other is appended as a fallback bucket.
    """
    if value is None or not str(value).strip():
        return None
    parts = [item.strip() for item in str(value).split(",")]
    ordered: list[str] = []
    seen: set[str] = set()
    for part in parts:
        if not part:
            continue
        key = part.casefold()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(part)
    if not ordered:
        return None
    if "other" not in seen:
        ordered.append("Other")
    return tuple(ordered)


def parse_max_categories(value: str | int | None) -> int:
    if value is None or value == "":
        return DEFAULT_MAX_CATEGORIES
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("max categories must be an integer of at least 1") from exc
    if number < 1:
        raise ValueError("max categories must be at least 1")
    return number


@dataclass(frozen=True)
class Settings:
    xai_api_key: str | None
    product_hunt_token: str | None
    xai_model: str
    xai_api_base: str
    ph_api_url: str
    categories: tuple[str, ...] | None
    max_categories: int

    @classmethod
    def from_env(cls, env_file: Path | None = None) -> Settings:
        load_dotenv(env_file)
        return cls(
            xai_api_key=_optional_env("XAI_API_KEY"),
            product_hunt_token=_optional_env("PRODUCT_HUNT_TOKEN"),
            xai_model=os.environ.get("XAI_MODEL") or DEFAULT_MODEL,
            xai_api_base=(os.environ.get("XAI_API_BASE") or DEFAULT_XAI_API_BASE).rstrip(
                "/"
            ),
            ph_api_url=os.environ.get("PRODUCT_HUNT_API_URL") or DEFAULT_PH_API_URL,
            categories=parse_category_list(os.environ.get("PH_RADAR_CATEGORIES")),
            max_categories=parse_max_categories(os.environ.get("PH_RADAR_MAX_CATEGORIES")),
        )

    def missing_live_keys(self) -> list[str]:
        missing: list[str] = []
        if not self.product_hunt_token:
            missing.append("PRODUCT_HUNT_TOKEN")
        if not self.xai_api_key:
            missing.append("XAI_API_KEY")
        return missing


def _optional_env(name: str) -> str | None:
    value = os.environ.get(name, "").strip()
    return value or None


def missing_keys_message(missing: list[str]) -> str:
    listed = ", ".join(missing)
    return (
        f"Missing required environment variable(s): {listed}.\n"
        "Copy .env.example to .env and add your keys, or export them in your shell.\n"
        "Use your own Product Hunt developer token; do not share tokens.\n"
        "For an offline demo that does not call any API, use --dry-run."
    )
