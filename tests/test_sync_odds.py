import datetime as dt
import unittest
from zoneinfo import ZoneInfo

from scripts import sync_odds
from scripts.merge_odds_publish import merge_odds, merge_cache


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
        self.assertEqual(next_cache["creditsUsed"], 4)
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

    def test_merge_odds_preserves_real_1x2_and_totals_markets(self):
        target = {"matches": [{"id": "p1-porto"}]}
        snapshot = {
            "oddsUpdatedAt": "2026-12-28T08:00:00Z",
            "oddsSource": "The Odds API",
            "oddsToday": {"matchesUpdated": 1},
            "matches": [{
                "id": "p1-porto",
                "odds": {
                    "updatedAt": "2026-12-28T08:00:00Z",
                    "source": "The Odds API",
                    "bookmakers": [{"markets": {
                        "h2h": {"outcomes": [
                            {"name": "Porto", "price": 1.8},
                            {"name": "Draw", "price": 3.4},
                            {"name": "Nacional", "price": 4.5},
                        ]},
                        "totals": {"outcomes": [
                            {"name": "Over", "point": 2.5, "price": 1.9},
                            {"name": "Under", "point": 2.5, "price": 1.95},
                        ]},
                    }}],
                },
            }],
        }
        self.assertEqual(merge_odds(target, snapshot), 1)
        self.assertIn("h2h", target["matches"][0]["odds"]["bookmakers"][0]["markets"])
        self.assertIn("totals", target["matches"][0]["odds"]["bookmakers"][0]["markets"])
        self.assertEqual(target["oddsUpdatedAt"], snapshot["oddsUpdatedAt"])

    def test_merge_odds_does_not_replace_newer_prices(self):
        target = {"matches": [{"id": "p1-porto", "odds": {
            "updatedAt": "2026-12-28T09:00:00Z", "source": "new",
            "bookmakers": [{"markets": {"h2h": {"outcomes": []}}}],
        }}]}
        snapshot = {"matches": [{"id": "p1-porto", "odds": {
            "updatedAt": "2026-12-28T08:00:00Z", "source": "old",
            "bookmakers": [{"markets": {"h2h": {"outcomes": []}}}],
        }}]}
        self.assertEqual(merge_odds(target, snapshot), 0)
        self.assertEqual(target["matches"][0]["odds"]["source"], "new")

    def test_merge_odds_cache_rejects_more_than_three_calls_or_six_credits(self):
        with self.assertRaisesRegex(RuntimeError, "3 chamadas"):
            merge_cache({}, {"quotaDate": "2026-12-28", "calls": [{}, {}, {}, {}], "creditsUsed": 0})
        with self.assertRaisesRegex(RuntimeError, "6 créditos"):
            merge_cache({}, {"quotaDate": "2026-12-28", "calls": [], "creditsUsed": 7})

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


class OddsPriorityTests(unittest.TestCase):
    def test_compact_event_keeps_betclic_first_even_when_provider_returns_it_late(self):
        event = {
            "id": "event-with-betclic",
            "commence_time": "2026-12-28T19:30:00Z",
            "bookmakers": [
                {
                    "key": f"book_{index}",
                    "title": f"Book {index}",
                    "markets": [{"key": "h2h", "outcomes": [
                        {"name": "Maritimo", "price": 2.4},
                        {"name": "Draw", "price": 3.2},
                        {"name": "Braga", "price": 2.9},
                    ]}],
                }
                for index in range(12)
            ] + [{
                "key": "betclic_pt",
                "title": "Betclic PT",
                "markets": [{"key": "h2h", "outcomes": [
                    {"name": "Maritimo", "price": 2.2},
                    {"name": "Draw", "price": 3.1},
                    {"name": "Braga", "price": 3.4},
                ]}],
            }],
        }
        compact = sync_odds.compact_event(event, "soccer_portugal_primeira_liga", "2026-12-28T19:10:00Z")
        self.assertEqual(len(compact["bookmakers"]), 12)
        self.assertEqual(compact["bookmakers"][0]["key"], "betclic_pt")
        self.assertIn("betclic_pt", [book["key"] for book in compact["bookmakers"]])

    def test_evening_refresh_rechecks_the_most_imminent_league_even_if_already_queried(self):
        now = dt.datetime(2026, 12, 28, 19, 10, tzinfo=dt.timezone.utc)
        p1_match = {
            "id": "p1-evening", "league": "P1", "date": "2026-12-28T19:30:00Z",
            "home": "CS Marítimo", "away": "Sporting Clube de Braga", "status": "TIMED",
        }
        e0_match = {
            "id": "e0-evening", "league": "E0", "date": "2026-12-28T20:15:00Z",
            "home": "Hull City AFC", "away": "Leeds United FC", "status": "TIMED",
        }
        data = {"matches": [p1_match, e0_match]}
        cache = {
            "quotaDate": "2026-12-28",
            "calls": [
                {"league": "P1", "status": "success", "matchesUpdated": 1},
                {"league": "E0", "status": "success", "matchesUpdated": 1},
            ],
            "creditsUsed": 4,
        }
        payload_event = {
            **OddsSyncTests().event(),
            "commence_time": "2026-12-28T19:30:00Z",
        }
        calls = []

        def fetcher(sport):
            calls.append(sport)
            return [payload_event], {
                "x-requests-last": "2",
                "x-requests-remaining": "494",
                "x-requests-used": "6",
            }

        updated, next_cache = sync_odds.run(data, cache, now, fetcher)
        self.assertEqual(calls, ["soccer_portugal_primeira_liga"])
        self.assertEqual(len(next_cache["calls"]), 3)
        self.assertEqual(next_cache["calls"][-1]["slot"], "evening-refresh")
        self.assertEqual(next_cache["calls"][-1]["league"], "P1")
        self.assertEqual(next_cache["calls"][-1]["matchesUpdated"], 1)
