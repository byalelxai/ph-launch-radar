"""Shared data models for launches and Grok analyses."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Maker:
    name: str
    username: str | None = None
    headline: str | None = None
    url: str | None = None

    @property
    def handle(self) -> str | None:
        return f"@{self.username}" if self.username else None

    @property
    def first_name(self) -> str | None:
        if not self.name:
            return None
        return self.name.split()[0]


@dataclass(frozen=True)
class Launch:
    id: str
    name: str
    tagline: str
    url: str
    slug: str = ""
    description: str | None = None
    website: str | None = None
    votes_count: int = 0
    comments_count: int = 0
    created_at: str | None = None
    topics: tuple[str, ...] = ()
    makers: tuple[Maker, ...] = ()
    hunter_name: str | None = None
    hunter_username: str | None = None

    def primary_maker(self) -> Maker | None:
        return self.makers[0] if self.makers else None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        return data


@dataclass(frozen=True)
class Analysis:
    category: str
    interest_score: int
    interest_reason: str
    summary: str
    outreach_note: str
    model: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AnalyzedLaunch:
    launch: Launch
    analysis: Analysis

    def to_dict(self) -> dict[str, Any]:
        return {"launch": self.launch.to_dict(), "analysis": self.analysis.to_dict()}


@dataclass
class RadarReport:
    date: str
    timezone: str
    posted_after: str
    posted_before: str
    limit: int
    model: str
    dry_run: bool
    sample_data: bool
    launches: list[AnalyzedLaunch] = field(default_factory=list)
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "timezone": self.timezone,
            "posted_after": self.posted_after,
            "posted_before": self.posted_before,
            "limit": self.limit,
            "model": self.model,
            "dry_run": self.dry_run,
            "sample_data": self.sample_data,
            "notes": list(self.notes),
            "count": len(self.launches),
            "launches": [item.to_dict() for item in self.launches],
        }
