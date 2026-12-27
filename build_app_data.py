#!/usr/bin/env python3
"""Build the compact PitchAPI snapshot consumed by the FutLab frontend."""
import json
from pathlib import Path


UPCOMING_STATUSES = {"not_started", "scheduled", "upcoming"}


def build_app_data(data, lineups_data=None):
    matches = {}
    lineup_matches = (lineups_data or {}).get("matches") or {}
    for key, match in (data.get("matches") or {}).items():
        if str(match.get("status") or "").lower() not in UPCOMING_STATUSES:
            continue
        context = dict(match.get("context") or {})
        # Keep the application snapshot limited to the active, supported sources.
        for obsolete in ("apiFootball", "weather", "summary", "h2h", "refereeProfile"):
            context.pop(obsolete, None)
        context.pop("summary", None)
        context.pop("h2h", None)
        context.pop("refereeProfile", None)
        # Reuse the dedicated onzes.yml cache instead of requesting the
        # same PitchAPI lineup endpoint again in the statistics workflow.
        lineup_entry = lineup_matches.get(str(key))
        lineup_details = None
        if isinstance(lineup_entry, dict):
            lineup_details = {
                "home": lineup_entry.get("home"),
                "away": lineup_entry.get("away"),
            }
        slim = {
            "status": match.get("status"),
            "league": match.get("league"),
            "time_utc": match.get("time_utc"),
            "home_team": match.get("home_team"),
            "away_team": match.get("away_team"),
            "context": context,
            "details": {"lineups": lineup_details},
        }
        matches[key] = slim

    app = {key: data.get(key) for key in ("source", "updatedAt")}
    # "sample" é o histórico jogo a jogo usado só para calcular as médias (~5 MB); a app não o lê.
    app["teams"] = {
        key: {field: value for field, value in (team or {}).items() if field != "sample"}
        for key, team in (data.get("teams") or {}).items()
    }
    # Expose provider quota pauses so the frontend never presents cached data as live.
    app["quotaPauseUntil"] = data.get("quotaPauseUntil")
    app["matches"] = matches
    return app


if __name__ == "__main__":
    data = json.loads(Path("pitchapi-data.json").read_text(encoding="utf-8"))
    try:
        lineups_data = json.loads(Path("lineups.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        lineups_data = {}
    app = build_app_data(data, lineups_data)
    text = json.dumps(app, ensure_ascii=False, separators=(",", ":"))
    Path("pitchapi-app.json").write_text(text, encoding="utf-8")
    print(f"pitchapi-app.json: {len(text.encode()) / 1e6:.1f} MB, {len(app['matches'])} jogos por disputar")
