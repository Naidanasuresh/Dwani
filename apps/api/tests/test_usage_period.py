from __future__ import annotations

import unittest
from datetime import date, timedelta

from main import resolve_usage_period


class UsagePeriodTests(unittest.TestCase):
    def test_defaults_to_current_calendar_month(self) -> None:
        start, end = resolve_usage_period(None, None, today=date(2026, 12, 8))
        self.assertEqual(start, date(2026, 12, 1))
        self.assertEqual(end, date(2026, 12, 8))

    def test_accepts_exactly_367_calendar_days(self) -> None:
        end = date(2026, 12, 8)
        start = end - timedelta(days=366)
        self.assertEqual(resolve_usage_period(start, end), (start, end))

    def test_rejects_ranges_longer_than_367_calendar_days(self) -> None:
        end = date(2026, 12, 8)
        start = end - timedelta(days=367)
        with self.assertRaisesRegex(ValueError, "367 calendar days"):
            resolve_usage_period(start, end)

    def test_rejects_start_after_end(self) -> None:
        with self.assertRaisesRegex(ValueError, "on or before"):
            resolve_usage_period(date(2026, 12, 9), date(2026, 12, 8))


if __name__ == "__main__":
    unittest.main()
