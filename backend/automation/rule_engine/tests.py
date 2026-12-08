from datetime import date, datetime, timezone as datetime_timezone

from django.test import SimpleTestCase

from .views import _day_range_filter, _period_start, _server_time


class ServerTimeTests(SimpleTestCase):
    """Times are shown exactly as stored (server local time), never converted."""

    def test_naive_value_is_shown_as_stored(self):
        value = datetime(2026, 12, 7, 21, 44, 12)
        self.assertEqual(_server_time(value), "2026-12-07 21:44:12")

    def test_offset_label_from_database_is_ignored(self):
        # SQL Server may return the stored wall clock labelled +00:00.
        value = datetime(2026, 12, 8, 10, 21, 12, tzinfo=datetime_timezone.utc)
        self.assertEqual(_server_time(value), "2026-12-08 10:21:12")

    def test_period_start_uses_stored_date(self):
        value = datetime(2026, 12, 7, 23, 59)
        self.assertEqual(_period_start(value, "day"), date(2026, 12, 7))
        self.assertEqual(_period_start(value, "week"), date(2026, 12, 7))
        self.assertEqual(_period_start(value, "month"), date(2026, 12, 1))

    def test_day_range_filter_covers_whole_day(self):
        f = _day_range_filter("processed_at", "2026-12-07", "2026-12-07")
        self.assertEqual(f["processed_at__gte"], datetime(2026, 12, 7, 0, 0))
        self.assertEqual(f["processed_at__lt"], datetime(2026, 12, 8, 0, 0))
