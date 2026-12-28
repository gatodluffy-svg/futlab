import datetime as dt
import unittest

from scripts import build_model_context as context


class ModelContextTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {
                "match_id": "1", "league_code": "P1", "kickoff": "2026-12-10T18:00:00Z",
                "home_team": "FC Porto", "away_team": "CD Nacional",
                "home_score": 2, "away_score": 0,
                "statistics": [
                    {"team": "FC Porto", "shotsOnTarget": 7, "possession": 63},
                    {"team": "CD Nacional", "shotsOnTarget": 2, "possession": 37},
                ],
            },
            {
                "match_id": "2", "league_code": "P1", "kickoff": "2026-12-15T18:00:00Z",
                "home_team": "FC Porto", "away_team": "Gil Vicente FC",
                "home_score": 1, "away_score": 1,
                "statistics": [
                    {"team": "FC Porto", "shotsOnTarget": 5, "possession": 58},
                    {"team": "Gil Vicente FC", "shotsOnTarget": 4, "possession": 42},
                ],
            },
            {
                "match_id": "3", "league_code": "P1", "kickoff": "2026-12-20T18:00:00Z",
                "home_team": "Gil Vicente FC", "away_team": "FC Porto",
                "home_score": 0, "away_score": 1,
                "statistics": [
                    {"team": "Gil Vicente FC", "shotsOnTarget": 3, "possession": 45},
                    {"team": "FC Porto", "shotsOnTarget": 6, "possession": 55},
                ],
            },
        ]

    def test_aggregate_history_separates_home_and_away_performance(self):
        teams, league = context.aggregate_history(self.rows)
        porto = teams["P1|FC Porto"]
        self.assertEqual(porto["home"]["matches"], 2)
        self.assertEqual(porto["away"]["matches"], 1)
        self.assertEqual(porto["home"]["avgShotsOnTargetFor"], 6)
        self.assertEqual(porto["away"]["avgShotsOnTargetFor"], 6)
        self.assertEqual(porto["home"]["avgGoalsFor"], 1.5)
        self.assertEqual(porto["away"]["avgGoalsFor"], 1)
        self.assertEqual(porto["home"]["scoredAtLeastOneMatches"], 2)
        self.assertEqual(porto["home"]["wonOrDrewMatches"], 2)
        self.assertEqual(porto["home"]["over15Matches"], 2)
        self.assertEqual(porto["away"]["over15Matches"], 0)
        self.assertGreater(league["P1"]["home"]["avgSotFor"], 0)

    def test_missing_stats_do_not_become_zero(self):
        teams, _ = context.aggregate_history([{
            "league_code": "P1", "kickoff": "2026-12-21T18:00:00Z",
            "home_team": "FC Porto", "away_team": "CD Nacional",
            "home_score": 1, "away_score": 0, "statistics": [],
        }])
        porto = teams["P1|FC Porto"]["home"]
        self.assertIsNone(porto["avgShotsOnTargetFor"])
        self.assertEqual(porto["matches"], 1)
        self.assertEqual(porto["scoredAtLeastOneMatches"], 1)
        self.assertEqual(porto["wonOrDrewMatches"], 1)
        self.assertEqual(porto["over15Matches"], 0)
        self.assertEqual(porto["shotsOnTargetForSamples"], 0)

    def test_weather_only_uses_known_stadium_city_and_near_kickoff_hour(self):
        now = dt.datetime(2026, 12, 28, 8, 0, tzinfo=dt.timezone.utc)
        matches = [{
            "id": "p1-1", "home": "FC Porto", "date": "2026-12-28T18:00:00Z",
        }]
        class Response:
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self):
                return b'{"latitude":41.16,"longitude":-8.63,"hourly":{"time":["2026-12-28T17:00","2026-12-28T18:00"],"temperature_2m":[12,11],"precipitation_probability":[70,80],"precipitation":[0.5,2.1],"wind_speed_10m":[20,43],"weather_code":[3,65]}}'
        calls = []
        def opener(request, timeout=30):
            calls.append(request.full_url)
            return Response()
        weather = context.weather_for_matches(matches, now, opener)
        self.assertEqual(len(calls), 1)
        self.assertEqual(weather["p1-1"]["temperatureC"], 11)
        self.assertEqual(weather["p1-1"]["precipitationMm"], 2.1)
        self.assertEqual(weather["p1-1"]["weatherCode"], 65)

    def test_supabase_204_empty_body_returns_empty_and_sends_required_headers(self):
        class Response:
            status = 204
            headers = {"Content-Type": "application/json"}
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b""

        captured = []
        def opener(request, timeout=30):
            captured.append(request)
            return Response()

        self.assertEqual(context.get_supabase_history("https://example.supabase.co", "secret", opener), [])
        self.assertEqual(len(captured), 1)
        request = captured[0]
        self.assertEqual(request.get_header("Apikey"), "secret")
        self.assertEqual(request.get_header("Authorization"), "Bearer secret")
        self.assertEqual(request.get_header("Accept"), "application/json")

    def test_supabase_empty_whitespace_body_is_safe(self):
        class Response:
            status = 200
            headers = {"Content-Type": "application/json"}
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return bytes([32, 9, 10])

        opener = lambda request, timeout=30: Response()
        self.assertEqual(context.get_supabase_history("https://example.supabase.co", "secret", opener), [])

    def test_supabase_non_json_response_has_actionable_error(self):
        class Response:
            status = 200
            headers = {"Content-Type": "text/html"}
            def __enter__(self): return self
            def __exit__(self, *args): return False
            def read(self): return b"<html>not json</html>"

        opener = lambda request, timeout=30: Response()
        with self.assertRaisesRegex(RuntimeError, "não-JSON.*HTTP 200"):
            context.get_supabase_history("https://example.supabase.co", "secret", opener)

    def test_build_context_keeps_compact_supabase_and_weather_data(self):
        now = dt.datetime(2026, 12, 28, 8, 0, tzinfo=dt.timezone.utc)
        output = context.build_context(
            {"matches": []}, self.rows, now,
            weather_fetcher=lambda matches, current: {"m1": {"temperatureC": 11}},
        )
        self.assertEqual(output["supabaseHistoryMatches"], 3)
        self.assertIn("P1|FC Porto", output["teams"])
        self.assertEqual(output["weather"]["m1"]["temperatureC"], 11)
        self.assertIn("Open-Meteo", output["weatherAttribution"])


if __name__ == "__main__":
    unittest.main()
