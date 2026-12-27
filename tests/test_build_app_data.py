import unittest

from build_app_data import build_app_data


class BuildAppDataQuotaTests(unittest.TestCase):
    def test_quota_pause_is_forwarded_to_frontend_snapshot(self):
        pause_until = "2026-12-28T00:00:00+00:00"
        data = {
            "source": "PitchAPI",
            "updatedAt": "2026-12-27T18:41:50+00:00",
            "quotaPauseUntil": pause_until,
            "teams": {"team-1": {"name": "Home"}},
            "playerProfiles": {"player-1": {"name": "Player"}},
            "matches": {
                "match-1": {
                    "status": "not_started",
                    "league": "Premier League",
                    "time_utc": "2026-12-28T19:00:00+00:00",
                    "home_team": {"id": "team-1", "name": "Home"},
                    "away_team": {"id": "team-2", "name": "Away"},
                }
            },
        }

        app = build_app_data(data)

        self.assertEqual(app["quotaPauseUntil"], pause_until)
        self.assertIn("match-1", app["matches"])
        self.assertNotIn("playerProfiles", app)

    def test_lineups_are_reused_from_the_dedicated_cache(self):
        lineups = {
            "matches": {
                "match-1": {
                    "home": {"starters": [{"id": "p1"}], "confirmed": True},
                    "away": {"starters": [{"id": "p2"}], "confirmed": True},
                }
            }
        }
        app = build_app_data({
            "source": "PitchAPI",
            "updatedAt": "2026-12-27T18:41:50+00:00",
            "teams": {},
            "playerProfiles": {},
            "matches": {"match-1": {"status": "scheduled"}},
        }, lineups)

        self.assertEqual(
            app["matches"]["match-1"]["details"]["lineups"]["home"]["starters"][0]["id"],
            "p1",
        )
        self.assertTrue(app["matches"]["match-1"]["details"]["lineups"]["away"]["confirmed"])

    def test_raw_team_history_is_not_shipped_to_the_phone(self):
        app = build_app_data({"teams": {"t": {"name": "Casa", "xgFor": 1.2, "sample": [{"xgFor": 1}]}}, "matches": {}})
        self.assertEqual(app["teams"]["t"], {"name": "Casa", "xgFor": 1.2})

    def test_missing_quota_pause_is_safe(self):
        app = build_app_data({
            "source": "PitchAPI",
            "updatedAt": "2026-12-27T18:41:50+00:00",
            "teams": {},
            "playerProfiles": {},
            "matches": {},
        })

        self.assertIsNone(app["quotaPauseUntil"])


if __name__ == "__main__":
    unittest.main()
