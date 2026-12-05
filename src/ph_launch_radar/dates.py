"""Product Hunt calendar-day windows.

Product Hunt's daily leaderboard runs on Pacific Time
(America/Los_Angeles), not UTC. A YYYY-MM-DD date is interpreted in
that zone so the postedAfter/postedBefore window matches the site.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from ph_launch_radar.config import PH_TIMEZONE

PH_ZONE = ZoneInfo(PH_TIMEZONE)


def parse_iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"Invalid date {value!r}. Use YYYY-MM-DD.") from exc


def today_in_ph_tz(now: datetime | None = None) -> date:
    current = now.astimezone(PH_ZONE) if now is not None else datetime.now(PH_ZONE)
    return current.date()


def ph_day_window(day: date) -> tuple[datetime, datetime]:
    """Return [start, end) for a Product Hunt calendar day in Pacific Time."""
    start = datetime(day.year, day.month, day.day, 0, 0, 0, tzinfo=PH_ZONE)
    end = start + timedelta(days=1)
    return start, end


def ph_day_window_iso(day: date) -> tuple[str, str]:
    start, end = ph_day_window(day)
    return start.isoformat(), end.isoformat()


def date_range_ending(end: date, days: int) -> list[date]:
    """Return `days` consecutive dates ending on `end`, oldest first."""
    if days < 1:
        raise ValueError("days must be at least 1")
    return [end - timedelta(days=offset) for offset in range(days - 1, -1, -1)]
