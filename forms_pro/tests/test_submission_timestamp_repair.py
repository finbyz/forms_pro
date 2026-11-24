from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import patch
from forms_pro.patches.v16_0 import repair_utc_submission_timestamps as repair


class TimestampRepairTest(TestCase):
    def test_legacy_utc_timestamp_is_corrected_and_repair_is_idempotent(self):
        utc = datetime(2026, 11, 20, 10)
        local = utc + timedelta(hours=5, minutes=30)
        with patch.object(repair, "convert_utc_to_system_timezone", side_effect=lambda value: value + timedelta(hours=5, minutes=30)):
            self.assertEqual(repair.corrected_timestamp(utc, local), local)
            self.assertIsNone(repair.corrected_timestamp(local, local))

    def test_ambiguous_imported_dates_are_not_changed(self):
        with patch.object(repair, "convert_utc_to_system_timezone", side_effect=lambda value: value + timedelta(hours=5, minutes=30)):
            self.assertIsNone(repair.corrected_timestamp(datetime(2026, 10, 1), datetime(2026, 11, 1)))

    def test_missing_timestamp_is_not_invented(self):
        self.assertIsNone(repair.corrected_timestamp(None, datetime(2026, 11, 1)))
