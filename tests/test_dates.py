import unittest
from datetime import date, datetime
from zoneinfo import ZoneInfo

from ph_launch_radar.dates import (
    day_is_complete,
    format_snapshot_pt,

    date_range_ending,
    parse_iso_date,
    ph_day_window,
    ph_day_window_iso,
    today_in_ph_tz,
)


class DateWindowTests(unittest.TestCase):
    def test_parse_iso_date(self) -> None:
        self.assertEqual(parse_iso_date("2026-01-15"), date(2026, 1, 15))

    def test_parse_iso_date_rejects_bad_values(self) -> None:
        with self.assertRaises(ValueError):
            parse_iso_date("15-01-2026")

    def test_pacific_standard_window_uses_minus_eight(self) -> None:
        start, end = ph_day_window(date(2026, 1, 15))
        self.assertEqual(start.utcoffset().total_seconds(), -8 * 3600)
        self.assertEqual(start.isoformat(), "2026-01-15T00:00:00-08:00")
        self.assertEqual(end.isoformat(), "2026-01-16T00:00:00-08:00")

    def test_pacific_daylight_window_uses_minus_seven(self) -> None:
        start, end = ph_day_window_iso(date(2026, 7, 4))
        self.assertTrue(start.endswith("-07:00"))
        self.assertTrue(end.endswith("-07:00"))
        self.assertEqual(start[:10], "2026-07-04")
        self.assertEqual(end[:10], "2026-07-05")

    def test_today_follows_pacific_time(self) -> None:
        now = datetime(2026, 1, 16, 1, 0, tzinfo=ZoneInfo("UTC"))
        self.assertEqual(today_in_ph_tz(now), date(2026, 1, 15))

    def test_date_range_ending_is_oldest_first(self) -> None:
        days = date_range_ending(date(2026, 1, 15), 3)
        self.assertEqual(days, [date(2026, 1, 13), date(2026, 1, 14), date(2026, 1, 15)])

    def test_date_range_rejects_zero(self) -> None:
        with self.assertRaises(ValueError):
            date_range_ending(date(2026, 1, 15), 0)

    def test_in_progress_day_is_not_complete(self) -> None:
        now = datetime(2026, 12, 5, 15, 16, tzinfo=ZoneInfo("America/Los_Angeles"))
        self.assertFalse(day_is_complete(date(2026, 12, 5), now))
        self.assertTrue(day_is_complete(date(2026, 12, 4), now))
        self.assertEqual(format_snapshot_pt(now), "3:16 PM PT on 5 December 2026")


if __name__ == "__main__":
    unittest.main()
