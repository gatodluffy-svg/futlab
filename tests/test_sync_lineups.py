import unittest
from datetime import datetime, timedelta, timezone

from scripts.sync_lineups import (
    lineup_refresh_interval,
    should_refresh_lineup,
    validate_pitchapi_cache,
)


class PitchApiCacheValidationTests(unittest.TestCase):
    def test_core_cache_does_not_require_player_profiles(self):
        cache = {
            "matches": {str(i): {} for i in range(500)},
            "teams": {str(i): {} for i in range(100)},
        }
        self.assertIs(validate_pitchapi_cache(cache), cache)

    def test_incomplete_core_cache_is_rejected(self):
        with self.assertRaises(RuntimeError):
            validate_pitchapi_cache({"matches": {}, "teams": {}})


class LineupRefreshRateLimitTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 27, 12, 0, tzinfo=timezone.utc)

    def entry(self, checked_ago, confirmed=False):
        stamp = self.now - checked_ago
        return {
            "checkedAt": stamp.isoformat(),
            "home": {"confirmed": confirmed},
            "away": {"confirmed": confirmed},
        }

    def test_refresh_interval_slows_down_for_distant_matches(self):
        self.assertEqual(
            lineup_refresh_interval(timedelta(hours=3)),
            timedelta(minutes=30),
        )
        self.assertEqual(
            lineup_refresh_interval(timedelta(minutes=60)),
            timedelta(minutes=10),
        )
        self.assertEqual(
            lineup_refresh_interval(timedelta(minutes=10)),
            timedelta(minutes=5),
        )

    def test_missing_or_invalid_check_timestamp_is_refreshed(self):
        start = self.now + timedelta(hours=2)
        self.assertTrue(should_refresh_lineup(None, start, self.now))
        invalid = self.entry(timedelta(minutes=10))
        invalid["checkedAt"] = "not-a-date"
        self.assertTrue(should_refresh_lineup(invalid, start, self.now))

    def test_distant_fixture_respects_thirty_minute_cooldown(self):
        start = self.now + timedelta(hours=3)
        self.assertFalse(
            should_refresh_lineup(self.entry(timedelta(minutes=29)), start, self.now)
        )
        self.assertTrue(
            should_refresh_lineup(self.entry(timedelta(minutes=31)), start, self.now)
        )

    def test_near_fixture_respects_ten_minute_cooldown(self):
        start = self.now + timedelta(minutes=60)
        self.assertFalse(
            should_refresh_lineup(self.entry(timedelta(minutes=9)), start, self.now)
        )
        self.assertTrue(
            should_refresh_lineup(self.entry(timedelta(minutes=11)), start, self.now)
        )

    def test_kickoff_window_respects_five_minute_cooldown(self):
        start = self.now + timedelta(minutes=10)
        self.assertFalse(
            should_refresh_lineup(self.entry(timedelta(minutes=4)), start, self.now)
        )
        self.assertTrue(
            should_refresh_lineup(self.entry(timedelta(minutes=6)), start, self.now)
        )

    def test_confirmed_lineups_are_not_refetched(self):
        start = self.now + timedelta(minutes=10)
        confirmed = self.entry(timedelta(days=1), confirmed=True)
        self.assertFalse(should_refresh_lineup(confirmed, start, self.now))

    def test_old_prediction_outside_hot_window_refreshes_only_after_stale_limit(self):
        start = self.now + timedelta(hours=10)
        self.assertFalse(
            should_refresh_lineup(self.entry(timedelta(hours=2, minutes=59)), start, self.now)
        )
        self.assertTrue(
            should_refresh_lineup(self.entry(timedelta(hours=3, minutes=1)), start, self.now)
        )


if __name__ == "__main__":
    unittest.main()
