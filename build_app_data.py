#!/usr/bin/env python3
"""Gera pitchapi-app.json: só os dados de pitchapi-data.json que a app lê."""
import json
from pathlib import Path

data = json.loads(Path("pitchapi-data.json").read_text(encoding="utf-8"))
matches = {}
for key, m in data["matches"].items():
    if str(m.get("status") or "").lower() not in ("not_started", "scheduled", "upcoming"):
        continue
    slim = {k: m.get(k) for k in ("status", "league", "time_utc", "home_team", "away_team", "context")}
    slim["details"] = {"lineups": (m.get("details") or {}).get("lineups")}
    matches[key] = slim
app = {k: data.get(k) for k in ("source", "updatedAt", "teams", "playerProfiles")}
app["matches"] = matches
providers = data.get("providers") or {}
api_status = providers.get("apiFootball") or {}
weather_status = providers.get("openMeteo") or {}
mapped_upcoming = sum(
    1 for match in matches.values()
    if ((match.get("context") or {}).get("apiFootball") or {}).get("fixtureId")
)
api_contexts = [
    (match.get("context") or {}).get("apiFootball") or {}
    for match in matches.values()
]
odds_fixtures = sum(1 for item in api_contexts if "odds" in item)
prediction_fixtures = sum(1 for item in api_contexts if "prediction" in item)
injury_fixtures = sum(1 for item in api_contexts if "injuries" in item)
app["providerStatus"] = {
    "apiFootball": {
        "fixturesStatus": api_status.get("fixturesStatus", "not_checked"),
        "fixturesFetchedDate": api_status.get("fixturesFetchedDate"),
        "fixturesAttemptedAt": api_status.get("fixturesAttemptedAt"),
        "lastSuccessAt": api_status.get("lastSuccessAt"),
        "lastError": api_status.get("lastError"),
        "lastErrorAt": api_status.get("lastErrorAt"),
        "fixturesRetryAfter": api_status.get("fixturesRetryAfter"),
        "teamsStatus": api_status.get("teamsStatus", "not_checked"),
        "callsToday": api_status.get("apiCallsToday", 0),
        "quotaDate": api_status.get("quotaDate"),
        "mappedUpcoming": mapped_upcoming,
        "oddsFixtures": odds_fixtures,
        "predictionFixtures": prediction_fixtures,
        "injuryFixtures": injury_fixtures,
        "injuriesStatus": api_status.get("injuriesStatus", "not_checked"),
    },
    "openMeteo": {
        "geocodedPlaces": len(weather_status.get("places") or {}),
        "forecastPlaces": len(weather_status.get("forecasts") or {}),
    },
}
text = json.dumps(app, ensure_ascii=False, separators=(",", ":"))
Path("pitchapi-app.json").write_text(text, encoding="utf-8")
print(f"pitchapi-app.json: {len(text.encode()) / 1e6:.1f} MB, {len(matches)} jogos por disputar")
