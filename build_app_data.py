#!/usr/bin/env python3
"""Gera pitchapi-app.json: só os dados de pitchapi-data.json que a app lê."""
import json
from pathlib import Path

data = json.loads(Path("pitchapi-data.json").read_text(encoding="utf-8"))
matches = {}
for key, m in data["matches"].items():
    if str(m.get("status") or "").lower() not in ("not_started", "scheduled", "upcoming"):
        continue
    slim = {k: m.get(k) for k in ("status", "time_utc", "home_team", "away_team", "context")}
    slim["details"] = {"lineups": (m.get("details") or {}).get("lineups")}
    matches[key] = slim
app = {k: data.get(k) for k in ("source", "updatedAt", "teams", "playerProfiles")}
app["matches"] = matches
text = json.dumps(app, ensure_ascii=False, separators=(",", ":"))
Path("pitchapi-app.json").write_text(text, encoding="utf-8")
print(f"pitchapi-app.json: {len(text.encode()) / 1e6:.1f} MB, {len(matches)} jogos por disputar")
