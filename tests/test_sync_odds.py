import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from scripts import sync_odds


class OddsSyncTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 28, 8, 0, tzinfo=dt.timezone.utc)
        sync_odds.TODAY = self.now.astimezone(ZoneInfo("Europe/Lisbon")).date().isoformat()
        self.match = {
            "id": "p1-1", "league": "P1", "date": "2026-12-28T18:00:00Z",
            "home": "CS Marítimo", "away": "Sporting Clube de Braga", "status": "TIMED",
        }

    def event(self):
        return {
            "id": "odds-event-1",
            "sport_key": "soccer_portugal_primeira_liga",
            "commence_time": "2026-12-28T18:00:00Z",
            "home_team": "Maritimo",
            "away_team": "Braga",
            "bookmakers": [{
                "key": "book-a", "title": "Book A", "last_update": "2026-12-28T07:55:00Z",
                "markets": [
                    {"key": "h2h", "last_update": "2026-12-28T07:55:00Z", "outcomes": [
                        {"name": "Maritimo", "price": 2.4},
                        {"name": "Draw", "price": 3.2},
                        {"name": "Braga", "price": 2.9},
                    ]},
                    {"key": "totals", "last_update": "2026-12-28T07:55:00Z", "outcomes": [
                        {"name": "Over", "price": 1.95, "point": 2.5},
                        {"name": "Under", "price": 1.9, "point": 2.5},
                        {"name": "Over", "price": 1.6, "point": 1.5},
                    ]},
                ],
            }],
        }

    def test_only_one_league_call_is_made_per_run_and_market_data_is_attached(self):
        data = {"matches": [self.match.copy()]}
        cache = {"quotaDate": "2026-12-28", "calls": [], "creditsUsed": 0}
        calls = []

        def fetcher(sport):
            calls.append(sport)
            return [self.event()], {"x-requests-last": "2", "x-requests-remaining": "498", "x-requests-used": "2"}

        updated, next_cache = sync_odds.run(data, cache, self.now, fetcher)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(next_cache["calls"]), 1)
        self.assertEqual(next_cache["creditsUsed"], 2)
        odds = updated["matches"][0]["odds"]
        self.assertEqual(odds["eventId"], "odds-event-1")
        self.assertEqual(len(odds["bookmakers"]), 1)
        self.assertEqual(len(odds["bookmakers"][0]["markets"]["h2h"]["outcomes"]), 3)
        self.assertEqual(
            [x["point"] for x in odds["bookmakers"][0]["markets"]["totals"]["outcomes"]],
            [2.5, 2.5],
        )

    def test_no_games_for_today_means_zero_calls(self):
        data = {"matches": [{
            **self.match, "date": "2026-12-29T18:00:00Z",
        }]}
        called = []
        result, cache = sync_odds.run(
            data, {"quotaDate": "2026-12-28", "calls": [], "creditsUsed": 0},
            self.now, lambda sport: called.append(sport),
        )
        self.assertEqual(called, [])
        self.assertEqual(cache["calls"], [])

    def test_three_call_daily_cap_is_hard(self):
        data = {"matches": [self.match.copy()]}
        cache = {
            "quotaDate": "2026-12-28",
            "calls": [{"league": "E0"}, {"league": "D1"}, {"league": "P1"}],
            "creditsUsed": 6,
        }
        called = []
        _, result = sync_odds.run(data, cache, self.now, lambda sport: called.append(sport))
        self.assertEqual(called, [])
        self.assertEqual(len(result["calls"]), 3)

    def test_match_mapping_checks_both_teams_and_date(self):
        event = self.event()
        self.assertIs(sync_odds.match_event(event, [self.match], "P1"), self.match)
        wrong = {**self.match, "away": "FC Porto"}
        self.assertIsNone(sync_odds.match_event(event, [wrong], "P1"))

    def test_matches_fc_porto_and_porto_alias(self):
        match = {
            "id": "p1-porto", "league": "P1", "date": "2026-12-28T18:00:00Z",
            "home": "FC Porto", "away": "CD Nacional", "status": "TIMED",
        }
        event = self.event()
        event["home_team"] = "Porto"
        event["away_team"] = "Nacional"
        self.assertIs(sync_odds.match_event(event, [match], "P1"), match)

    def test_recovers_legacy_successful_call_without_attached_odds_metadata(self):
        match = {
            "id": "p1-porto", "league": "P1", "date": "2026-12-28T18:00:00Z",
            "home": "FC Porto", "away": "CD Nacional", "status": "TIMED",
        }
        event = self.event()
        event["home_team"] = "Porto"
        event["away_team"] = "Nacional"
        cache = {
            "quotaDate": "2026-12-28",
            "calls": [{"league": "P1", "sportKey": "soccer_portugal_primeira_liga",
                       "at": "2026-12-28T00:04:26Z", "status": "success", "credits": 2}],
            "creditsUsed": 2,
        }
        calls = []
        def fetcher(sport):
            calls.append(sport)
            return [event], {
                "x-requests-last": "2",
                "x-requests-remaining": "496",
                "x-requests-used": "4",
            }

        updated, next_cache = sync_odds.run({"matches": [match]}, cache, self.now, fetcher)
        self.assertEqual(calls, ["soccer_portugal_primeira_liga"])
        self.assertEqual(len(next_cache["calls"]), 2)
        self.assertTrue(next_cache["calls"][-1]["recovery"])
        self.assertEqual(next_cache["calls"][-1]["matchesUpdated"], 1)
        self.assertEqual(next_cache["creditsUsed"], 2)
        self.assertIn("odds", updated["matches"][0])
        self.assertEqual(updated["oddsToday"]["matchesUpdated"], 1)

    def test_recovery_attempt_is_not_repeated(self):
        data = {"matches": [self.match.copy()]}
        cache = {
            "quotaDate": "2026-12-28",
            "calls": [
                {"league": "P1", "status": "success", "credits": 2},
                {"league": "P1", "status": "success", "credits": 2,
                 "recovery": True, "matchesUpdated": 0},
            ],
            "creditsUsed": 4,
        }
        called = []
        _, result = sync_odds.run(data, cache, self.now, lambda sport: called.append(sport))
        self.assertEqual(called, [])
        self.assertEqual(len(result["calls"]), 2)

    def test_rotation_distributes_coverage_over_league_set(self):
        active = {code: 1 for code in sync_odds.SUPPORTED}
        called = set()
        day = "2026-12-28"
        first = sync_odds.select_league(active, called, day)
        called.add(first)
        second = sync_odds.select_league(active, called, day)
        called.add(second)
        third = sync_odds.select_league(active, called, day)
        self.assertEqual(len({first, second, third}), 3)
        self.assertIsNone(sync_odds.select_league(active, set(active), day))


if __name__ == "__main__":
    unittest.main()
