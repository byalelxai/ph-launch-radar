"""Minimal JSON HTTP helper (stdlib only)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Protocol


class HttpError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status = status
        self.body = body


class JsonPoster(Protocol):
    def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        timeout: float,
    ) -> dict[str, Any]:
        ...


class UrllibPoster:
    def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        headers: dict[str, str],
        timeout: float,
    ) -> dict[str, Any]:
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            url,
            data=data,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                raw = response.read().decode("utf-8")
                status = getattr(response, "status", None)
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", errors="replace")
            raise HttpError(
                f"HTTP {exc.code} from {url}: {_preview(body)}",
                status=exc.code,
                body=body,
            ) from exc
        except urllib.error.URLError as exc:
            raise HttpError(f"Failed to reach {url}: {exc.reason}") from exc

        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise HttpError(
                f"Non-JSON response from {url} (HTTP {status}): {_preview(raw)}",
                status=status,
                body=raw,
            ) from exc
        if not isinstance(parsed, dict):
            raise HttpError(f"Expected a JSON object from {url}, got {type(parsed).__name__}")
        return parsed


def _preview(text: str, limit: int = 400) -> str:
    compact = " ".join(text.split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 1] + "…"
