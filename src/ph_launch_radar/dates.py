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


def now_in_ph_tz(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(PH_ZONE)
    if now.tzinfo is None:
        return now.replace(tzinfo=PH_ZONE)
    return now.astimezone(PH_ZONE)


def day_is_complete(day: date, now: datetime | None = None) -> bool:
    """True when the Product Hunt calendar day has already ended in Pacific Time."""
    current = now_in_ph_tz(now)
    _, end = ph_day_window(day)
    return current >= end


def format_snapshot_pt(moment: datetime) -> str:
    """Human-readable Pacific Time, e.g. '3:16 PM PT on 5 December 2026'."""
    local = now_in_ph_tz(moment)
    clock = local.strftime("%I:%M %p").lstrip("0")
    return f"{clock} PT on {local.day} {local.strftime('%B %Y')}"
