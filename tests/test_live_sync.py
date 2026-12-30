import unittest
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.live_utils import find_calendar_fixture, in_match_window, lineup_checkpoint, mark_missing_live_matches, normalize_fixture_details, normalize_injuries, same_team, store_fixture_stats, with_calendar_names
from merge_live import merge_live_data
from scripts.merge_live_publish import merge_live_payload
from scripts import sync_live_scores as live_sync
from scripts.sync_live_scores import needs_stale_reconciliation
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


class LiveMatchingTests(unittest.TestCase):
    def test_provider_names_match_calendar_names(self):
        for calendar, live in [("FC Internazionale Milano", "Inter"), ("Wolverhampton Wanderers FC", "Wolves"),
                               ("Sporting Clube de Portugal", "Sporting CP"), ("SS Lazio", "Lazio"),
                               ("Club Atlético de Madrid", "Atletico Madrid")]:
            self.assertTrue(same_team(calendar, live), (calendar, live))
        self.assertFalse(same_team("FC Porto", "Portimonense"))

    def test_odds_team_aliases_match_calendar_names(self):
        for calendar, provider in [
            ("FC Porto", "Porto"),
            ("CS Marítimo", "Maritimo"),
            ("Sporting Clube de Braga", "Braga"),
        ]:
            self.assertTrue(same_team(calendar, provider), (calendar, provider))

    def test_stats_use_calendar_names(self):
        rows = [{"team": "Inter", "corners": 3}]
        match = {"home": "FC Internazionale Milano", "away": "SS Lazio"}
        self.assertEqual(with_calendar_names(rows, match, "Inter", "Lazio")[0]["team"], "FC Internazionale Milano")
        self.assertEqual(rows[0]["team"], "Inter")

    def test_requests_only_around_matches(self):
        import datetime
        now = datetime.datetime(2026, 12, 27, 12, 0, tzinfo=datetime.timezone.utc)
        self.assertTrue(in_match_window([{"date": "2026-12-27T11:00:00Z"}], now))
        self.assertFalse(in_match_window([{"date": "2026-12-27T20:00:00Z"}], now))

    def test_lineup_checkpoints_run_once_at_40_and_15_minutes(self):
        import datetime
        now = datetime.datetime(2026, 12, 27, 12, 0, tzinfo=datetime.timezone.utc)
        start = now + datetime.timedelta(minutes=40)
        checks = {}
        self.assertEqual(lineup_checkpoint(start, now, checks), "40")
        checks["40"] = {"at": now.isoformat()}
        self.assertIsNone(lineup_checkpoint(start, now, checks))
        fifteen = start - datetime.timedelta(minutes=15)
        self.assertEqual(lineup_checkpoint(start, fifteen, checks), "15")
        checks["15"] = {"at": fifteen.isoformat()}
        self.assertIsNone(lineup_checkpoint(start, fifteen, checks))

    def test_api_fixture_matching_checks_league_teams_and_kickoff(self):
        fixture = {
            "fixture": {"id": 123, "date": "2026-12-27T12:00:00Z"},
            "league": {"id": 94},
            "teams": {"home": {"name": "Santa Clara"}, "away": {"name": "Estrela da Amadora"}},
        }
        match = {"date": "2026-12-27T12:00:00Z", "home": "CD Santa Clara", "away": "CF Estrela da Amadora"}
        self.assertEqual(find_calendar_fixture(match, [fixture], {94})["fixture"]["id"], 123)
        self.assertIsNone(find_calendar_fixture(match, [fixture], {39}))
        bad_time = {**match, "date": "2026-12-27T13:00:00Z"}
        self.assertIsNone(find_calendar_fixture(bad_time, [fixture], {94}))


class FixtureDetailsTests(unittest.TestCase):
    def test_lineups_and_player_ratings_are_normalized(self):
        details = {
            "statistics": [{
                "team": {"name": "Manchester City"},
                "statistics": [{"type": "Corner Kicks", "value": 7}, {"type": "Ball Possession", "value": "61%"}],
            }],
            "lineups": [{
                "team": {"id": 50, "name": "Manchester City", "colors": {"player": {"primary": "5badff"}}},
                "formation": "4-3-3",
                "coach": {"name": "Coach"},
                "startXI": [{"player": {"id": 617, "name": "Ederson", "number": 31, "pos": "G", "grid": "1:1"}}],
                "substitutes": [],
            }],
            "players": [{
                "team": {"id": 50, "name": "Manchester City"},
                "players": [{"player": {"id": 617, "name": "Ederson"}, "statistics": [{
                    "games": {"minutes": 90, "number": 31, "position": "G", "rating": "7.2", "substitute": False}
                }]}],
            }],
        }
        match = {"home": "Manchester City FC", "away": "Chelsea FC"}
        normalized = normalize_fixture_details(details, match, "Manchester City", "Chelsea")
        self.assertEqual(normalized["stats"][0]["team"], "Manchester City FC")
        self.assertEqual(normalized["stats"][0]["corners"], 7.0)
        self.assertEqual(normalized["lineups"][0]["formation"], "4-3-3")
        self.assertEqual(normalized["lineups"][0]["startXI"][0]["number"], 31)
        self.assertEqual(normalized["lineups"][0]["startXI"][0]["rating"], 7.2)
        self.assertEqual(normalized["players"][0]["rating"], 7.2)

    def test_unavailable_ratings_remain_empty_not_zero(self):
        normalized = normalize_fixture_details(
            {"players": [{"team": {"name": "Manchester City"}, "players": [
                {"player": {"id": 617, "name": "Ederson"}, "statistics": [{"games": {"rating": None}}]}
            ]}]},
            {"home": "Manchester City FC", "away": "Chelsea FC"},
            "Manchester City", "Chelsea",
        )
        self.assertIsNone(normalized["players"][0]["rating"])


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
    PROVIDER_DAILY_LIMIT, AUTOMATION_DAILY_LIMIT, LIVE_FIXTURE_REQUESTS,
    LINEUP_REQUESTS, SCHEDULE_REQUESTS, TEST_REQUESTS, INJURIES_REQUESTS, MAX_DAILY_REQUESTS,
    REQUESTS_HEADROOM, LIVE_INTERVAL_SECONDS,
)

class ApiQuotaTests(unittest.TestCase):
    def test_hard_daily_budget_stays_below_provider_limit(self):
        self.assertEqual(PROVIDER_DAILY_LIMIT, 100)
        self.assertEqual(AUTOMATION_DAILY_LIMIT, 90)
        self.assertEqual(LIVE_FIXTURE_REQUESTS, 50)
        self.assertEqual(LINEUP_REQUESTS, 35)
        self.assertEqual(SCHEDULE_REQUESTS, 2)
        self.assertEqual(TEST_REQUESTS, 1)
        self.assertEqual(INJURIES_REQUESTS, 2)
        self.assertEqual(MAX_DAILY_REQUESTS, 90)
        self.assertEqual(REQUESTS_HEADROOM, 10)
        self.assertEqual(LIVE_INTERVAL_SECONDS, 300)
        self.assertLessEqual(MAX_DAILY_REQUESTS, AUTOMATION_DAILY_LIMIT)
        self.assertLessEqual(AUTOMATION_DAILY_LIMIT, PROVIDER_DAILY_LIMIT)



class InjuriesIntegrationTests(unittest.TestCase):
    def test_normalize_injuries_groups_by_fixture_and_keeps_real_fields(self):
        grouped = normalize_injuries([
            {"fixture": {"id": 101}, "player": {"id": 7, "name": "Player One", "type": "Missing Fixture", "reason": "Knee injury"}, "team": {"name": "FC Porto"}},
            {"fixture": {"id": 101}, "player": {"id": 8, "name": "Player Two", "type": "Questionable", "reason": "Muscle issue"}, "team": {"name": "FC Porto"}},
            {"fixture": {"id": 102}, "player": {"id": 9}, "team": {"name": "CD Nacional"}},
            {"player": {"name": "No Fixture ID"}},
        ])
        self.assertEqual(len(grouped["101"]), 2)
        self.assertEqual(grouped["101"][0]["reason"], "Knee injury")
        self.assertEqual(grouped["101"][1]["type"], "Questionable")
        self.assertNotIn("102", grouped)
        self.assertNotIn("103", grouped)

    def test_daily_injuries_query_at_real_t15_checkpoints_and_attaches_mapped_fixtures(self):
        import datetime
        first_now = datetime.datetime(2026, 12, 29, 12, 0, tzinfo=datetime.timezone.utc)
        old_now, old_today, old_cache = live_sync.NOW, live_sync.TODAY, live_sync.cache
        try:
            live_sync.NOW = first_now
            live_sync.TODAY = "2026-12-29"
            live_sync.cache = {
                "requestCounts": {"injuries": 0}, "dailyRequests": 0,
                "fixtureMap": {
                    "m1": {"fixtureId": 101},
                    "m2": {"fixtureId": 102},
                },
                "injuriesMatchMap": {}, "injuriesByFixture": {},
            }
            data = {"matches": [
                {"id": "m1", "date": "2026-12-29T12:15:00Z", "home": "Team A", "away": "Team X", "league": "P1", "status": "TIMED"},
                {"id": "m2", "date": "2026-12-29T15:45:00Z", "home": "Team B", "away": "Team C", "league": "P1", "status": "TIMED"},
            ]}
            first_response = [{
                "fixture": {"id": 101, "date": "2026-12-29T12:15:00+00:00"},
                "league": {"id": 94},
                "player": {"id": 7, "name": "Player One", "type": "Missing Fixture", "reason": "Knee injury"},
                "team": {"name": "Team A"},
            }]
            with patch.object(live_sync, "request_json", return_value=first_response) as request:
                self.assertEqual(live_sync.fetch_daily_injuries(data), 1)
                request.assert_called_once_with(
                    "injuries", {"date": "2026-12-29", "timezone": "Europe/Lisbon"}, bucket="injuries"
                )
            self.assertEqual(live_sync.cache["injuriesFetchedSlots"], ["1"])
            self.assertEqual(live_sync.attach_cached_injuries(data), 2)
            self.assertEqual(data["matches"][0]["absences"][0]["player"], "Player One")

            live_sync.NOW = datetime.datetime(2026, 12, 29, 15, 30, tzinfo=datetime.timezone.utc)
            second_response = [{
                "fixture": {"id": 102, "date": "2026-12-29T15:45:00+00:00"},
                "league": {"id": 94},
                "player": {"id": 8, "name": "Player Two", "type": "Questionable", "reason": "Muscle issue"},
                "team": {"name": "Team B"},
            }]
            with patch.object(live_sync, "request_json", return_value=second_response) as request:
                self.assertEqual(live_sync.fetch_daily_injuries(data), 1)
                request.assert_called_once()
            self.assertEqual(live_sync.cache["injuriesFetchedSlots"], ["1", "2"])
            self.assertEqual(live_sync.attach_cached_injuries(data), 2)
            self.assertEqual(data["matches"][1]["absences"][0]["player"], "Player Two")

            with patch.object(live_sync, "request_json") as request:
                self.assertEqual(live_sync.fetch_daily_injuries(data), 0)
                request.assert_not_called()
        finally:
            live_sync.NOW, live_sync.TODAY, live_sync.cache = old_now, old_today, old_cache

    def test_injury_slots_are_only_open_five_to_fifteen_minutes_before_kickoff(self):
        import datetime
        data = {"matches": [
            {"id": "early", "date": "2026-12-29T19:30:00Z", "league": "P1", "status": "TIMED"},
            {"id": "later", "date": "2026-12-29T20:15:00Z", "league": "E0", "status": "TIMED"},
        ]}
        cases = [
            (datetime.datetime(2026, 12, 29, 19, 14, 59, tzinfo=datetime.timezone.utc), [], None),
            (datetime.datetime(2026, 12, 29, 19, 15, tzinfo=datetime.timezone.utc), [], "1"),
            (datetime.datetime(2026, 12, 29, 19, 25, tzinfo=datetime.timezone.utc), [], "1"),
            (datetime.datetime(2026, 12, 29, 19, 25, 1, tzinfo=datetime.timezone.utc), [], None),
            (datetime.datetime(2026, 12, 29, 20, 0, tzinfo=datetime.timezone.utc), ["1"], "2"),
            (datetime.datetime(2026, 12, 29, 20, 10, tzinfo=datetime.timezone.utc), ["1"], "2"),
            (datetime.datetime(2026, 12, 29, 20, 10, 1, tzinfo=datetime.timezone.utc), ["1"], None),
        ]
        for moment, fetched, expected in cases:
            with self.subTest(moment=moment, fetched=fetched):
                self.assertEqual(live_sync.injury_query_slot(moment, data, fetched), expected)

    def test_injuries_do_not_query_outside_a_real_pre_match_window(self):
        import datetime
        now = datetime.datetime(2026, 12, 29, 19, 10, tzinfo=datetime.timezone.utc)
        old_now, old_cache = live_sync.NOW, live_sync.cache
        try:
            live_sync.NOW = now
            live_sync.cache = {"requestCounts": {"injuries": 0}, "dailyRequests": 0, "injuriesFetchedSlots": []}
            data = {"matches": [
                {"id": "later", "date": "2026-12-29T20:15:00Z", "league": "E0", "status": "TIMED"}
            ]}
            with patch.object(live_sync, "request_json") as request:
                self.assertEqual(live_sync.fetch_daily_injuries(data), 0)
                request.assert_not_called()
        finally:
            live_sync.NOW, live_sync.cache = old_now, old_cache

    def test_live_poll_only_selects_fixtures_after_kickoff(self):
        now_match = {"id": "started", "status": "TIMED"}
        future_match = {"id": "not-started", "status": "TIMED"}
        finished_match = {"id": "finished", "status": "FINISHED"}
        window = [
            (now_match, None, -60),
            (future_match, None, 300),
            (finished_match, None, -120),
        ]
        self.assertEqual(live_sync.live_matches(window), [now_match])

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
        merged, lineups_merged = merge_live_data(target, source)
        self.assertEqual(merged, 1)
        self.assertEqual(lineups_merged, 0)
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
        self.assertEqual(merge_live_data(target, source), (0, 0))
        self.assertEqual(target["matches"][0]["live"]["homeScore"], 4)



class KeepFinalResultTest(unittest.TestCase):
    def test_calendar_refresh_does_not_erase_final_result(self):
        new = {"matches": [{"id": "1", "status": "TIMED", "hg": None, "ag": None},
                           {"id": "2", "status": "POSTPONED", "hg": None, "ag": None}]}
        old = {"matches": [{"id": "1", "status": "FINISHED", "hg": 1, "ag": 3},
                           {"id": "2", "status": "FINISHED", "hg": 0, "ag": 0}]}
        merge_live_data(new, old)
        self.assertEqual((new["matches"][0]["status"], new["matches"][0]["hg"], new["matches"][0]["ag"]), ("FINISHED", 1, 3))
        self.assertEqual(new["matches"][1]["status"], "POSTPONED")

if __name__ == "__main__":
    unittest.main()

class OddsMergeTests(unittest.TestCase):
    def test_preserves_odds_when_hourly_calendar_refresh_replaces_data(self):
        target = {"matches": [{"id": "p1-1", "home": "FC Porto", "away": "CD Nacional"}]}
        source = {
            "oddsUpdatedAt": "2026-12-28T07:17:00+00:00",
            "oddsSource": "The Odds API",
            "oddsToday": {"league": "P1", "matchesUpdated": 1},
            "matches": [{
                "id": "p1-1",
                "odds": {
                    "source": "The Odds API",
                    "updatedAt": "2026-12-28T07:17:00+00:00",
                    "bookmakers": [{"markets": {"h2h": {"outcomes": []}, "totals": {"outcomes": []}}}],
                },
            }],
        }
        merge_live_data(target, source)
        self.assertEqual(target["matches"][0]["odds"]["source"], "The Odds API")
        self.assertEqual(target["oddsUpdatedAt"], source["oddsUpdatedAt"])
        self.assertEqual(target["oddsToday"]["matchesUpdated"], 1)

    def test_does_not_replace_newer_odds_with_older_snapshot(self):
        target = {"matches": [{"id": "p1-1", "odds": {"updatedAt": "2026-12-28T08:00:00Z", "source": "new"}}]}
        source = {"matches": [{"id": "p1-1", "odds": {"updatedAt": "2026-12-28T07:00:00Z", "source": "old"}}]}
        merge_live_data(target, source)
        self.assertEqual(target["matches"][0]["odds"]["source"], "new")


class LineupMergeTests(unittest.TestCase):

    def test_preserves_absences_across_calendar_refresh(self):
        target = {"matches": [{"id": "42", "status": "TIMED"}]}
        source = {"matches": [{
            "id": "42", "absencesUpdatedAt": "2026-12-27T17:20:00+00:00",
            "absencesSource": "API-Football",
            "absences": [{"player": "Player One", "reason": "Injury"}],
        }]}
        merge_live_data(target, source)
        self.assertEqual(target["matches"][0]["absences"][0]["player"], "Player One")

    def test_preserves_absences_in_live_publish_merge(self):
        snapshot = {"matches": [{
            "id": "42", "absencesUpdatedAt": "2026-12-27T17:20:00+00:00",
            "absencesSource": "API-Football",
            "absences": [{"player": "Player One", "reason": "Injury"}],
        }]}
        latest = {"matches": [{"id": "42", "status": "TIMED"}]}
        merge_live_payload(snapshot, latest)
        self.assertEqual(latest["matches"][0]["absences"][0]["player"], "Player One")

    def test_preserves_new_pre_match_lineups_across_calendar_refresh(self):
        target = {"matches": [{"id": "42", "status": "TIMED"}]}
        source = {"matches": [{
            "id": "42",
            "lineupsUpdatedAt": "2026-12-27T17:20:00+00:00",
            "lineups": [{"side": "home", "formation": "4-3-3"}],
        }]}
        merged, lineups_merged = merge_live_data(target, source)
        self.assertEqual((merged, lineups_merged), (0, 1))
        self.assertEqual(target["matches"][0]["lineups"][0]["formation"], "4-3-3")

    def test_does_not_replace_newer_lineups_with_older_data(self):
        target = {"matches": [{
            "id": "42",
            "lineupsUpdatedAt": "2026-12-27T17:30:00+00:00",
            "lineups": [{"side": "home", "formation": "4-2-3-1"}],
        }]}
        source = {"matches": [{
            "id": "42",
            "lineupsUpdatedAt": "2026-12-27T17:20:00+00:00",
            "lineups": [{"side": "home", "formation": "4-3-3"}],
        }]}
        merged, lineups_merged = merge_live_data(target, source)
        self.assertEqual((merged, lineups_merged), (0, 0))
        self.assertEqual(target["matches"][0]["lineups"][0]["formation"], "4-2-3-1")


class StaleResultReconciliationTests(unittest.TestCase):
    def setUp(self):
        import datetime
        self.now = datetime.datetime(2026, 12, 28, 0, 30, tzinfo=datetime.timezone.utc)

    def test_past_unconfirmed_fixture_is_reconciled_after_150_minutes(self):
        match = {
            "date": "2026-12-27T16:30:00Z",
            "status": "TIMED",
            "hg": None,
            "ag": None,
            "live": {"status": "STALE", "updatedAt": "2026-12-27T17:38:00Z"},
        }
        self.assertTrue(needs_stale_reconciliation(match, self.now))

    def test_recent_fixture_is_not_reconciled_before_grace_window(self):
        match = {
            "date": "2026-12-27T23:00:00Z",
            "status": "TIMED",
            "hg": None,
            "ag": None,
        }
        self.assertFalse(needs_stale_reconciliation(match, self.now))

    def test_already_confirmed_final_is_not_reconciled(self):
        match = {
            "date": "2026-12-27T16:30:00Z",
            "status": "FINISHED",
            "hg": 2,
            "ag": 1,
            "live": {"status": "FT", "homeScore": 2, "awayScore": 1},
        }
        self.assertFalse(needs_stale_reconciliation(match, self.now))

    def test_suspended_fixture_is_not_auto_reconciled_as_final(self):
        match = {
            "date": "2026-12-27T16:30:00Z",
            "status": "TIMED",
            "live": {"status": "SUSP", "updatedAt": "2026-12-27T17:00:00Z"},
        }
        self.assertFalse(needs_stale_reconciliation(match, self.now))


class FinalLivePublishTests(unittest.TestCase):
    def test_api_football_final_updates_calendar_score(self):
        target = {
            "matches": [{
                "id": "560703",
                "status": "TIMED",
                "hg": None,
                "ag": None,
                "live": {"status": "STALE", "updatedAt": "2026-12-27T17:38:00Z"},
            }]
        }
        snapshot = {
            "liveUpdatedAt": "2026-12-28T00:25:00Z",
            "matches": [{
                "id": "560703",
                "live": {
                    "status": "FT",
                    "homeScore": 2,
                    "awayScore": 0,
                    "updatedAt": "2026-12-28T00:25:00Z",
                },
            }],
        }
        result = merge_live_payload(snapshot, target)
        self.assertEqual(result, (1, 1, 0))
        match = target["matches"][0]
        self.assertEqual(match["status"], "FINISHED")
        self.assertEqual((match["hg"], match["ag"]), (2, 0))

    def test_non_final_api_status_does_not_close_calendar_match(self):
        target = {"matches": [{"id": "1", "status": "TIMED", "hg": None, "ag": None}]}
        snapshot = {"matches": [{
            "id": "1",
            "live": {"status": "2H", "homeScore": 1, "awayScore": 0, "updatedAt": "2026-12-28T00:20:00Z"},
        }]}
        result = merge_live_payload(snapshot, target)
        self.assertEqual(result, (1, 0, 0))
        self.assertEqual(target["matches"][0]["status"], "TIMED")


class ApiFootballAllCompetitionsRestTests(unittest.TestCase):
    def setUp(self):
        import datetime
        self.now = datetime.datetime(2026, 12, 30, 9, 0, tzinfo=datetime.timezone.utc)
        self.old_now, self.old_today, self.old_cache = live_sync.NOW, live_sync.TODAY, live_sync.cache
        live_sync.NOW = self.now
        live_sync.TODAY = "2026-12-30"
        live_sync.cache = {
            "scheduleByDate": {},
            "fixtureHistoryFetchedDate": None,
            "fixtureHistoryRange": {},
            "teamLastPlayed": {},
            "recentFinishedFixtures": [],
        }

    def tearDown(self):
        live_sync.NOW, live_sync.TODAY, live_sync.cache = self.old_now, self.old_today, self.old_cache

    def test_one_seven_day_fixtures_request_collects_cup_history_and_keeps_live_mapping_leagues(self):
        target = {
            "id": "p1-match", "league": "P1",
            "date": "2026-12-30T20:00:00Z",
            "home": "Sporting Clube de Portugal", "away": "FC Porto", "status": "TIMED",
        }
        def row(fixture_id, date, status, league_id, home, away, home_goals=None, away_goals=None):
            return {
                "fixture": {"id": fixture_id, "date": date, "status": {"short": status}},
                "league": {"id": league_id, "name": "Competition " + str(league_id)},
                "teams": {"home": {"name": home}, "away": {"name": away}},
                "goals": {"home": home_goals, "away": away_goals},
            }
        response = [
            row(501, "2026-12-29T20:00:00Z", "FT", 2, "Sporting CP", "Benfica", 2, 1),
            row(502, "2026-12-28T19:00:00Z", "FT", 3, "Porto", "Rangers", 1, 0),
            row(503, "2026-12-30T20:00:00Z", "NS", 94, "Sporting", "Porto"),
        ]
        data = {"matches": [target]}
        window = [(target, live_sync.parse_dt(target["date"]), 11 * 60 * 60)]
        with patch.object(live_sync, "request_json", return_value=response) as request:
            live_sync.fetch_schedules(window, data)
            request.assert_called_once_with(
                "fixtures",
                {"from": "2026-12-24", "to": "2026-12-30", "timezone": "Europe/Lisbon"},
                bucket="schedule",
            )
            live_sync.fetch_schedules(window, data)
            request.assert_called_once()

        self.assertEqual(
            [x["fixture"]["id"] for x in live_sync.cache["scheduleByDate"]["2026-12-30"]],
            [503],
            "the live fixture mapper remains restricted to monitored league IDs",
        )
        self.assertEqual(len(data["apiFootballRecentFixtures"]), 2)
        rest = data["apiFootballLastPlayedByMatch"]["p1-match"]
        self.assertEqual(rest["home"][:10], "2026-12-29")
        self.assertEqual(rest["away"][:10], "2026-12-28")
        self.assertEqual(data["apiFootballRestRange"], {"from": "2026-12-24", "to": "2026-12-30"})

    def test_calendar_merge_preserves_all_competition_rest_context(self):
        target = {"matches": []}
        source = {
            "matches": [],
            "apiFootballRestUpdatedAt": "2026-12-30T09:00:00+00:00",
            "apiFootballRestRange": {"from": "2026-12-24", "to": "2026-12-30"},
            "apiFootballRecentFixtures": [{"id": "api-cup-1", "leagueId": 2}],
            "apiFootballLastPlayedByMatch": {"m1": {"home": "2026-12-29T20:00:00+00:00"}},
        }
        merge_live_data(target, source)
        self.assertEqual(target["apiFootballRecentFixtures"], source["apiFootballRecentFixtures"])
        self.assertEqual(target["apiFootballLastPlayedByMatch"], source["apiFootballLastPlayedByMatch"])
        self.assertEqual(target["apiFootballRestRange"], source["apiFootballRestRange"])

    def test_live_publish_merge_preserves_all_competition_rest_context(self):
        snapshot = {
            "matches": [],
            "apiFootballRestUpdatedAt": "2026-12-30T09:00:00+00:00",
            "apiFootballRestRange": {"from": "2026-12-24", "to": "2026-12-30"},
            "apiFootballRecentFixtures": [{"id": "api-cup-2", "leagueId": 3}],
            "apiFootballLastPlayedByMatch": {"m2": {"away": "2026-12-29T20:00:00+00:00"}},
        }
        latest = {"matches": []}
        merge_live_payload(snapshot, latest)
        self.assertEqual(latest["apiFootballRecentFixtures"], snapshot["apiFootballRecentFixtures"])
        self.assertEqual(latest["apiFootballLastPlayedByMatch"], snapshot["apiFootballLastPlayedByMatch"])
        self.assertEqual(latest["apiFootballRestRange"], snapshot["apiFootballRestRange"])
