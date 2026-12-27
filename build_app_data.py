#!/usr/bin/env python3
"""Build the compact PitchAPI snapshot consumed by the FutLab frontend."""
import json
from pathlib import Path


UPCOMING_STATUSES = {"not_started", "scheduled", "upcoming"}


def build_app_data(data):
    matches = {}
    for key, match in (data.get("matches") or {}).items():
        if str(match.get("status") or "").lower() not in UPCOMING_STATUSES:
            continue
        context = dict(match.get("context") or {})
        # Keep the application snapshot limited to the active, supported sources.
        context.pop("apiFootball", None)
        context.pop("weather", None)
        slim = {
            "status": match.get("status"),
            "league": match.get("league"),
            "time_utc": match.get("time_utc"),
            "home_team": match.get("home_team"),
            "away_team": match.get("away_team"),
            "context": context,
            "details": {"lineups": (match.get("details") or {}).get("lineups")},
        }
        matches[key] = slim

    app = {key: data.get(key) for key in ("source", "updatedAt", "teams", "playerProfiles")}
    # Expose provider quota pauses so the frontend never presents cached data as live.
    app["quotaPauseUntil"] = data.get("quotaPauseUntil")
    app["matches"] = matches
    return app


if __name__ == "__main__":
    data = json.loads(Path("pitchapi-data.json").read_text(encoding="utf-8"))
    app = build_app_data(data)
    text = json.dumps(app, ensure_ascii=False, separators=(",", ":"))
    Path("pitchapi-app.json").write_text(text, encoding="utf-8")
    print(f"pitchapi-app.json: {len(text.encode()) / 1e6:.1f} MB, {len(app['matches'])} jogos por disputar")
