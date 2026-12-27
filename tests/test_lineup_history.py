import unittest

from scripts.sync_lineups import (\n    publication_due, retain_history_for_window, signature, validate_pitchapi_cache,\n)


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


if __name__ == "__main__":
    unittest.main()
