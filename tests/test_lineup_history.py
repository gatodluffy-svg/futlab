import unittest

from datetime import datetime

from scripts.sync_lineups import (
    lineup_entry_from_cache,
    publication_due,
    quota_pause_active,
    signature,
    validate_pitchapi_cache,
)


class PitchApiCacheValidationTests(unittest.TestCase):
    def test_core_cache_is_accepted_without_player_profiles(self):
        cache = {
            "matches": {str(i): {} for i in range(500)},
            "teams": {str(i): {} for i in range(100)},
        }
        self.assertIs(validate_pitchapi_cache(cache), cache)

    def test_incomplete_cache_is_rejected(self):
        with self.assertRaises(RuntimeError):
            validate_pitchapi_cache({"matches": {}, "teams": {}})


class UpcomingLineupCacheTests(unittest.TestCase):
    def test_cached_predicted_and_confirmed_lineups_are_available(self):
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


class LineupPublicationTests(unittest.TestCase):
    def test_signature_ignores_only_volatile_checked_timestamp(self):
        base = {"matches": {"m1": {
            "checkedAt": "old",
            "home": {"starters": [{"id": "p1"}]},
            "away": {"starters": [{"id": "p2"}]},
        }}}
        refreshed = {"matches": {"m1": {
            "checkedAt": "new",
            "home": {"starters": [{"id": "p1"}]},
            "away": {"starters": [{"id": "p2"}]},
        }}}
        changed_lineup = {"matches": {"m1": {
            "checkedAt": "new",
            "home": {"starters": [{"id": "p3"}]},
            "away": {"starters": [{"id": "p2"}]},
        }}}
        self.assertEqual(signature(base), signature(refreshed))
        self.assertNotEqual(signature(base), signature(changed_lineup))

    def test_heartbeat_alone_requires_publication(self):
        self.assertTrue(publication_due(False, True))
        self.assertFalse(publication_due(False, False))
        self.assertTrue(publication_due(True, False))


class PitchApiQuotaLineupTests(unittest.TestCase):
    def test_quota_pause_is_active_until_reset_timestamp(self):
        cache = {"quotaPauseUntil": "2026-12-28T00:00:00+00:00"}
        before = datetime.fromisoformat("2026-12-27T23:59:00+00:00")
        after = datetime.fromisoformat("2026-12-28T00:01:00+00:00")
        self.assertTrue(quota_pause_active(cache, before))
        self.assertFalse(quota_pause_active(cache, after))

    def test_invalid_quota_pause_timestamp_is_ignored(self):
        self.assertFalse(quota_pause_active({"quotaPauseUntil": "not-a-date"}))


if __name__ == "__main__":
    unittest.main()
