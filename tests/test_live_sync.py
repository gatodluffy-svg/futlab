import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.live_utils import mark_missing_live_matches, store_fixture_stats
from merge_live import merge_live_data


class FixtureStatsCacheTests(unittest.TestCase):
    def test_successful_refresh_returns_the_new_timestamp_and_data(self):
        cache = {"fixtureStats": {"101": {
            "attemptedAt": "2026-12-27T16:00:00+00:00",
            "fetchedAt": "2026-12-27T16:00:00+00:00",
            "data": [{"corners": 1}],
        }}}
        fetched_at = "2026-12-27T17:06:03+00:00"
        record = store_fixture_stats(cache, 101, [{"corners": 4}], fetched_at)
        self.assertEqual(record["fetchedAt"], fetched_at)
        self.assertEqual(cache["fixtureStats"]["101"]["fetchedAt"], fetched_at)
        self.assertEqual(record["data"], [{"corners": 4}])


class LiveStateTests(unittest.TestCase):
    def test_only_missing_active_matches_are_marked_stale(self):
        data = {"matches": [
            {"id": "1", "live": {"fixtureId": 100, "status": "1H", "homeScore": 1, "awayScore": 0}},
            {"id": "2", "live": {"fixtureId": 200, "status": "2H", "homeScore": 0, "awayScore": 2}},
            {"id": "3", "live": {"fixtureId": 300, "status": "FT", "homeScore": 3, "awayScore": 1}},
        ]}
        retired = mark_missing_live_matches(data, {100}, "2026-12-27T18:00:00+00:00")
        self.assertEqual(retired, 1)
        self.assertEqual(data["matches"][0]["live"]["status"], "1H")
        self.assertEqual(data["matches"][1]["live"]["status"], "STALE")
        self.assertEqual(data["matches"][1]["live"]["homeScore"], 0)
        self.assertIn("não confirmado", data["matches"][1]["live"]["statusLong"])
        self.assertEqual(data["matches"][2]["live"]["status"], "FT")

    def test_does_not_create_live_state_for_matches_without_a_fixture_id(self):
        data = {"matches": [{"id": "1", "live": {"status": "1H"}}]}
        self.assertEqual(mark_missing_live_matches(data, set(), "now"), 0)
        self.assertEqual(data["matches"][0]["live"]["status"], "1H")


from scripts.api_quota import (
    PROVIDER_DAILY_LIMIT, LIVE_FIXTURE_REQUESTS, LIVE_STATS_REQUESTS,
    EXTERNAL_DAILY_REQUESTS, MAX_DAILY_REQUESTS, should_refresh_fixture_cache,
    is_plan_access_error,
)

class ApiQuotaTests(unittest.TestCase):
    def test_detects_free_plan_season_restriction(self):
        self.assertTrue(is_plan_access_error({
            "plan": "Free plans do not have access to this season, try from 2022 to 2024."
        }))

    def test_does_not_classify_unrelated_provider_errors_as_plan_limits(self):
        self.assertFalse(is_plan_access_error({"token": "Invalid API key"}))

    def test_api_sports_budget_has_headroom(self):
        self.assertEqual(LIVE_FIXTURE_REQUESTS, 48)
        self.assertEqual(LIVE_STATS_REQUESTS, 18)
        self.assertEqual(EXTERNAL_DAILY_REQUESTS, 29)
        self.assertEqual(MAX_DAILY_REQUESTS, 95)
        self.assertLessEqual(MAX_DAILY_REQUESTS, PROVIDER_DAILY_LIMIT)



class LiveMergeTests(unittest.TestCase):
    def test_preserves_live_score_and_official_result_in_new_calendar(self):
        target = {"matches": [{"id": "42", "hg": 2, "ag": 1}]}
        source = {
            "liveUpdatedAt": "2026-12-27T18:00:00+00:00",
            "liveSource": "API-Sports",
            "matches": [{"id": "42", "live": {
                "fixtureId": 4242, "status": "STALE", "homeScore": 3, "awayScore": 1,
                "updatedAt": "2026-12-27T17:55:00+00:00"
            }}]
        }
        merged = merge_live_data(target, source)
        self.assertEqual(merged, 1)
        self.assertEqual(target["matches"][0]["hg"], 2)
        self.assertEqual(target["matches"][0]["ag"], 1)
        self.assertEqual(target["matches"][0]["live"]["homeScore"], 3)
        self.assertEqual(target["liveUpdatedAt"], source["liveUpdatedAt"])

    def test_does_not_replace_a_newer_live_snapshot_with_an_older_one(self):
        target = {"matches": [{"id": "42", "live": {
            "status": "2H", "homeScore": 4, "awayScore": 2,
            "updatedAt": "2026-12-27T18:00:00+00:00"
        }}]}
        source = {"matches": [{"id": "42", "live": {
            "status": "1H", "homeScore": 1, "awayScore": 0,
            "updatedAt": "2026-12-27T17:00:00+00:00"
        }}]}
        self.assertEqual(merge_live_data(target, source), 0)
        self.assertEqual(target["matches"][0]["live"]["homeScore"], 4)


if __name__ == "__main__":
    unittest.main()



class ExternalFixtureCacheTests(unittest.TestCase):
    def setUp(self):
        from datetime import datetime, timezone
        self.now = datetime(2026, 12, 27, 18, 30, tzinfo=timezone.utc)
        self.today = "2026-12-27"

    def test_retries_uninitialised_empty_same_day_cache_when_matches_are_upcoming(self):
        self.assertTrue(should_refresh_fixture_cache(
            self.today, self.today, 12, [], "not_checked", None, None, self.now
        ))

    def test_does_not_repeat_a_valid_recent_empty_provider_response(self):
        self.assertFalse(should_refresh_fixture_cache(
            self.today, self.today, 12, [], "success",
            "2026-12-27T17:00:00Z", None, self.now
        ))

    def test_retries_empty_success_after_six_hours(self):
        self.assertTrue(should_refresh_fixture_cache(
            self.today, self.today, 12, [], "success",
            "2026-12-27T10:00:00Z", None, self.now
        ))

    def test_retry_after_backoff_wins(self):
        self.assertFalse(should_refresh_fixture_cache(
            self.today, self.today, 12, [], "not_checked", None,
            "2026-12-27T19:00:00Z", self.now
        ))

    def test_reuses_nonempty_cache_for_the_same_day(self):
        self.assertFalse(should_refresh_fixture_cache(
            self.today, self.today, 12, [{"fixture": 1}], "success",
            "2026-12-27T10:00:00Z", None, self.now
        ))


