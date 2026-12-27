import unittest
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.live_utils import mark_missing_live_matches, store_fixture_stats
from merge_live import merge_live_data
from build_app_data import build_app_data


class AppSnapshotTests(unittest.TestCase):
    def test_snapshot_keeps_active_pitchapi_context_and_drops_disabled_sources(self):
        source = {
            "source": "PitchAPI",
            "updatedAt": "2026-12-27T18:00:00Z",
            "teams": {"home": {"name": "Casa"}},
            "playerProfiles": {},
            "matches": {
                "fixture": {
                    "status": "not_started",
                    "league": "Liga Portugal",
                    "time_utc": "2026-12-28T18:00:00Z",
                    "home_team": {"name": "Casa"},
                    "away_team": {"name": "Fora"},
                    "context": {
                        "standings": {"league": "Liga Portugal"},
                        "h2h": {"total_matches": 2},
                        "apiFootball": {"fixtureId": 123, "odds": []},
                        "weather": {"city": "Porto"},
                    },
                    "details": {"lineups": {"confirmed": False}},
                }
            },
        }
        snapshot = build_app_data(source)
        context = snapshot["matches"]["fixture"]["context"]
        self.assertIn("standings", context)
        self.assertNotIn("h2h", context)
        self.assertNotIn("apiFootball", context)
        self.assertNotIn("weather", context)
        self.assertIsNone(snapshot["matches"]["fixture"]["details"]["lineups"])
        self.assertNotIn("providerStatus", snapshot)
        self.assertNotIn("playerProfiles", snapshot)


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
    MAX_DAILY_REQUESTS, REQUESTS_HEADROOM,
)

class ApiQuotaTests(unittest.TestCase):
    def test_live_only_budget_has_clear_headroom(self):
        self.assertEqual(LIVE_FIXTURE_REQUESTS, 48)
        self.assertEqual(LIVE_STATS_REQUESTS, 34)
        self.assertEqual(MAX_DAILY_REQUESTS, 82)
        self.assertEqual(REQUESTS_HEADROOM, 18)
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
