import unittest
from scripts.live_utils import mark_missing_live_matches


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
    EXTERNAL_DAILY_REQUESTS, MAX_DAILY_REQUESTS,
)

class ApiQuotaTests(unittest.TestCase):
    def test_api_sports_budget_has_headroom(self):
        self.assertEqual(LIVE_FIXTURE_REQUESTS, 48)
        self.assertEqual(LIVE_STATS_REQUESTS, 8)
        self.assertEqual(EXTERNAL_DAILY_REQUESTS, 39)
        self.assertEqual(MAX_DAILY_REQUESTS, 95)
        self.assertLessEqual(MAX_DAILY_REQUESTS, PROVIDER_DAILY_LIMIT)


if __name__ == "__main__":
    unittest.main()
