"""Shared data models for launches and category classifications."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ph_launch_radar.config import (
    ATTRIBUTION_LINE,
    DEFAULT_CATEGORIES,
    DEFAULT_LIMIT,
    DEFAULT_ORDER,
    DEFAULT_PER_CATEGORY,
    PRODUCT_HUNT_HOME,
)


@dataclass(frozen=True)
class Maker:
    name: str
    username: str | None = None
    headline: str | None = None
    url: str | None = None

    @property
    def handle(self) -> str | None:
        return f"@{self.username}" if self.username else None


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
    daily_rank: int | None = None
    created_at: str | None = None
    topics: tuple[str, ...] = ()
    makers: tuple[Maker, ...] = ()
    hunter_name: str | None = None
    hunter_username: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Classification:
    category: str
    blurb: str
    model: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ClassifiedLaunch:
    position: int
    launch: Launch
    classification: Classification

    def to_dict(self) -> dict[str, Any]:
        return {
            "position": self.position,
            "launch": self.launch.to_dict(),
            "classification": self.classification.to_dict(),
        }


@dataclass
class RadarReport:
    date: str
    timezone: str
    posted_after: str
    posted_before: str
    limit: int = DEFAULT_LIMIT
    order: str = DEFAULT_ORDER
    model: str = ""
    dry_run: bool = False
    sample_data: bool = False
    categories: tuple[str, ...] = DEFAULT_CATEGORIES
    per_category: int = DEFAULT_PER_CATEGORY
    launches: list[ClassifiedLaunch] = field(default_factory=list)
    notes: tuple[str, ...] = ()

    def ranked(self) -> list[ClassifiedLaunch]:
        return sorted(self.launches, key=lambda item: item.position)

    def by_category(self) -> list[tuple[str, list[ClassifiedLaunch]]]:
        groups: list[tuple[str, list[ClassifiedLaunch]]] = []
        for category in self.categories:
            items = [item for item in self.ranked() if item.classification.category == category]
            if items:
                groups.append((category, items[: self.per_category]))
        return groups

    def category_counts(self) -> dict[str, int]:
        counts = {category: 0 for category in self.categories}
        for item in self.launches:
            category = item.classification.category
            counts[category] = counts.get(category, 0) + 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "date": self.date,
            "timezone": self.timezone,
            "posted_after": self.posted_after,
            "posted_before": self.posted_before,
            "limit": self.limit,
            "order": self.order,
            "model": self.model,
            "dry_run": self.dry_run,
            "sample_data": self.sample_data,
            "categories": list(self.categories),
            "per_category": self.per_category,
            "notes": list(self.notes),
            "count": len(self.launches),
            "launches": [item.to_dict() for item in self.ranked()],
            "by_category": {
                category: [item.to_dict() for item in items]
                for category, items in self.by_category()
            },
            "category_counts": self.category_counts(),
            "attribution": ATTRIBUTION_LINE,
            "attribution_url": PRODUCT_HUNT_HOME,
        }
