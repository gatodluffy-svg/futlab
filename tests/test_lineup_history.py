import json
import unittest

from scripts.sync_lineups import (
    lineup_entry_from_cache, publication_due, quota_pause_active,
    retain_history_for_window, signature, update_history, validate_pitchapi_cache,
)


class LineupHistoryRetentionTests(unittest.TestCase):
    def test_empty_window_preserves_previous_history(self):
        history = {
            "team-a": {"checked": "2026-12-27", "games": [{"id": "m1"}]},
            "team-b": {"checked": "2026-12-27", "games": [{"id": "m2"}]},
        }
        self.assertEqual(retain_history_for_window(history, []), history)

    def test_nonempty_window_keeps_only_teams_in_upcoming_fixtures(self):
        history = {
            "team-a": {"games": [{"id": "m1"}]},
            "team-b": {"games": [{"id": "m2"}]},
            "team-c": {"games": [{"id": "m3"}]},
        }
        fixtures = [
            {"home_team": {"id": "team-a"}, "away_team": {"id": "team-b"}},
        ]
        self.assertEqual(
            retain_history_for_window(history, fixtures),
            {"team-a": history["team-a"], "team-b": history["team-b"]},
        )

    def test_missing_team_ids_are_ignored(self):
        history = {"team-a": {"games": []}}
        fixtures = [{"home_team": {}, "away_team": None}]
        self.assertEqual(retain_history_for_window(history, fixtures), {})


class LineupPublicationTests(unittest.TestCase):
    def test_signature_includes_team_history_updates(self):
        base = {
            "matches": {"m1": {"checkedAt": "old", "home": {"confirmed": False}}},
            "history": {"team-a": {"checked": "2026-12-27", "games": []}},
        }
        changed = {
            "matches": {"m1": {"checkedAt": "new", "home": {"confirmed": False}}},
            "history": {"team-a": {"checked": "2026-12-27", "games": [{"id": "m1"}]}},
        }
        self.assertNotEqual(signature(base), signature(changed))

    def test_signature_ignores_volatile_fixture_checked_at(self):
        base = {"matches": {"m1": {"checkedAt": "old", "home": {}}}, "history": {}}
        changed = {"matches": {"m1": {"checkedAt": "new", "home": {}}}, "history": {}}
        self.assertEqual(signature(base), signature(changed))

    def test_heartbeat_alone_requires_publication(self):
        self.assertTrue(publication_due(False, True))
        self.assertFalse(publication_due(False, False))
        self.assertTrue(publication_due(True, False))

    def test_incomplete_pitchapi_cache_fails_closed(self):
        with self.assertRaises(RuntimeError):
            validate_pitchapi_cache({"matches": {}, "teams": {}, "playerProfiles": {}})

    def test_complete_pitchapi_cache_is_accepted(self):
        cache = {
            "matches": {str(i): {} for i in range(500)},
            "teams": {str(i): {} for i in range(100)},
            "playerProfiles": {str(i): {} for i in range(1000)},
        }
        self.assertIs(validate_pitchapi_cache(cache), cache)



class PitchApiQuotaLineupTests(unittest.TestCase):
    def test_quota_pause_is_active_until_reset_timestamp(self):
        cache = {"quotaPauseUntil": "2026-12-28T00:00:00+00:00"}
        at = __import__("datetime").datetime.fromisoformat("2026-12-27T23:59:00+00:00")
        self.assertTrue(quota_pause_active(cache, at))
        after = __import__("datetime").datetime.fromisoformat("2026-12-28T00:01:00+00:00")
        self.assertFalse(quota_pause_active(cache, after))

    def test_invalid_quota_pause_timestamp_is_ignored(self):
        self.assertFalse(quota_pause_active({"quotaPauseUntil": "not-a-date"}))

    def test_cached_predicted_lineups_are_available_during_quota_pause(self):
        fixture = {
            "league": "Liga Portugal",
            "time_utc": "2026-12-28T18:00:00Z",
            "lineupFetched": "2026-12-27T18:41:50+00:00",
            "home_team": {"id": "home", "name": "Casa"},
            "away_team": {"id": "away", "name": "Fora"},
            "details": {
                "lineups": {
                    "home": {"formation": "4-2-3-1", "confirmed": False, "lineup_type": "predicted",
                             "starters": [{"player_id": "p1", "name": "Jogador Casa", "shirt_number": "1"}]},
                    "away": {"formation": "4-3-3", "confirmed": True, "lineup_type": "confirmed",
                             "starters": [{"player_id": "p2", "name": "Jogador Fora", "shirt_number": "2"}]},
                }
            }
        }
        entry = lineup_entry_from_cache(fixture)
        self.assertEqual(entry["source"], "PitchAPI cache")
        self.assertFalse(entry["home"]["confirmed"])
        self.assertTrue(entry["away"]["confirmed"])
        self.assertEqual(entry["home"]["starters"][0]["id"], "p1")
        self.assertEqual(entry["away"]["starters"][0]["name"], "Jogador Fora")

    def test_missing_cached_lineups_return_none(self):
        self.assertIsNone(lineup_entry_from_cache({"details": {}}))

    def test_history_does_not_change_when_api_is_disallowed(self):
        history = {"team": {"checked": "old", "games": [{"id": "m1"}]}}
        snapshot = json.loads(json.dumps(history))
        update_history(history, [{"league": "Liga Portugal", "home_team": {"id": "team"}}], allow_api=False)
        self.assertEqual(history, snapshot)


if __name__ == "__main__":
    unittest.main()
