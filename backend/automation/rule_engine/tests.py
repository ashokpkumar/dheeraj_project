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
