from datetime import datetime, timedelta, timezone as datetime_timezone

from django.test import SimpleTestCase

from .views import _utc_isoformat


class UtcIsoformatTests(SimpleTestCase):
    def test_naive_database_datetime_is_serialized_as_utc(self):
        value = datetime(2026, 12, 7, 12, 30)

        self.assertEqual(_utc_isoformat(value), "2026-12-07T12:30:00Z")

    def test_aware_datetime_is_normalized_to_utc(self):
        value = datetime(
            2026, 12, 7, 18, 0, tzinfo=datetime_timezone(
                timedelta(hours=5, minutes=30)
            )
        )

        self.assertEqual(_utc_isoformat(value), "2026-12-07T12:30:00Z")


from datetime import date
from zoneinfo import ZoneInfo

from .views import _local_day_range_filter, _local_period_start


class LocalDayTests(SimpleTestCase):
    chicago = ZoneInfo("America/Chicago")

    def test_late_evening_utc_next_day_belongs_to_local_day(self):
        # 2026-12-08 03:44Z is 2026-12-07 21:44 in Chicago.
        value = datetime(2026, 12, 8, 3, 44, tzinfo=datetime_timezone.utc)
        self.assertEqual(_local_period_start(value, "day", self.chicago), date(2026, 12, 7))
        self.assertEqual(_local_period_start(value, "week", self.chicago), date(2026, 12, 7))
        self.assertEqual(_local_period_start(value, "month", self.chicago), date(2026, 12, 1))

    def test_day_range_filter_covers_whole_local_day(self):
        f = _local_day_range_filter("processed_at", "2026-12-07", "2026-12-07", self.chicago)
        self.assertEqual(f["processed_at__gte"].astimezone(datetime_timezone.utc),
                         datetime(2026, 12, 7, 6, 0, tzinfo=datetime_timezone.utc))
        self.assertEqual(f["processed_at__lt"].astimezone(datetime_timezone.utc),
                         datetime(2026, 12, 8, 6, 0, tzinfo=datetime_timezone.utc))
