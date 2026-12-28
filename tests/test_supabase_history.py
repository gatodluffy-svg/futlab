import datetime as dt
import unittest
from unittest.mock import patch

from scripts import publish_finished_to_supabase as history


class SupabaseHistoryTests(unittest.TestCase):
    def setUp(self):
        self.now = dt.datetime(2026, 12, 28, 12, 0, tzinfo=dt.timezone.utc)
        self.match = {
            "id": "p1-123",
            "league": "P1",
            "date": "2026-12-28T10:00:00Z",
            "home": "FC Porto",
            "away": "CD Nacional",
            "status": "FINISHED",
            "hg": 3,
            "ag": 0,
            "live": {
                "status": "FT",
                "updatedAt": "2026-12-28T11:55:00Z",
                "events": [{"minute": 12, "type": "Goal"}],
                "stats": [{"team": "FC Porto", "shotsOnTarget": 8}],
                "lineups": [{"side": "home", "startXI": [{"id": 5, "rating": 7.5}]}],
                "playerRatings": [{"id": 5, "rating": 7.5}],
            },
            "odds": {"source": "The Odds API", "eventId": "event-1"},
        }

    def test_only_final_matches_with_a_score_are_eligible(self):
        self.assertTrue(history.finished(self.match))
        pending = {**self.match, "status": "TIMED", "live": {"status": "1H"}}
        self.assertFalse(history.finished(pending))
        no_score = {**self.match, "hg": None, "ag": None, "live": {"status": "FT"}}
        self.assertFalse(history.finished(no_score))

    def test_history_row_keeps_result_stats_events_odds_lineups_and_ratings(self):
        row = history.history_row(self.match)
        self.assertEqual(row["match_id"], "p1-123")
        self.assertEqual(row["home_score"], 3)
        self.assertEqual(row["away_score"], 0)
        self.assertEqual(len(row["events"]), 1)
        self.assertEqual(row["statistics"][0]["shotsOnTarget"], 8)
        self.assertTrue(row["closing_odds"]["eventId"])
        self.assertEqual(row["lineups"][0]["startXI"][0]["id"], 5)
        self.assertEqual(row["player_ratings"][0]["rating"], 7.5)

    def test_anon_key_alone_never_enables_public_inserts(self):
        state = {"sent": {}}
        count, next_state, message = history.run(
            {"matches": [self.match]}, state, self.now, "https://example.supabase.co", ""
        )
        self.assertEqual(count, 0)
        self.assertIs(next_state, state)
        self.assertIn("SUPABASE_SERVICE_ROLE_KEY", message)

    def test_recent_finished_matches_are_upserted_once_by_fingerprint(self):
        state = {"sent": {}}
        with patch.object(history, "request_upsert", return_value=201) as upsert:
            count, state, message = history.run(
                {"matches": [self.match]}, state, self.now,
                "https://example.supabase.co", "server-secret",
            )
            self.assertEqual(count, 1)
            upsert.assert_called_once()
            count2, state2, _ = history.run(
                {"matches": [self.match]}, state, self.now + dt.timedelta(minutes=1),
                "https://example.supabase.co", "server-secret",
            )
            self.assertEqual(count2, 0)
            self.assertEqual(len(state2["sent"]), 1)
        self.assertIn("1 registos", message)

    def test_old_finished_matches_are_not_backfilled_by_first_run(self):
        old = {**self.match, "date": "2026-12-20T10:00:00Z"}
        with patch.object(history, "request_upsert") as upsert:
            count, _, _ = history.run(
                {"matches": [old]}, {"sent": {}}, self.now,
                "https://example.supabase.co", "server-secret",
            )
        self.assertEqual(count, 0)
        upsert.assert_not_called()


if __name__ == "__main__":
    unittest.main()
