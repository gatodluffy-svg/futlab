#!/usr/bin/env python3
"""Fail-fast integrity checks for FutLab's published football data."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(".")
MAX_AGE_HOURS = 36
errors, warnings = [], []

def read_json(name):
    try:
        return json.loads((ROOT / name).read_text(encoding="utf-8"))
    except Exception as exc:
        errors.append(f"{name}: JSON inválido/indisponível ({exc})")
        return {}

def timestamp(value, label):
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        age = (datetime.now(timezone.utc) - d.astimezone(timezone.utc)).total_seconds() / 3600
        if age < -2:
            errors.append(f"{label}: timestamp no futuro ({value})")
        elif age > MAX_AGE_HOURS:
            errors.append(f"{label}: dados com {age:.1f} horas (limite {MAX_AGE_HOURS}h)")
        return d
    except Exception:
        errors.append(f"{label}: timestamp ausente/inválido ({value})")
        return None

data = read_json("data.json")
pitch = read_json("pitchapi-data.json")
lineups = read_json("lineups.json")
report = read_json("pitchapi-backtest.json")
app_data = read_json("pitchapi-app.json")

matches = data.get("matches")
if data.get("source") != "sync":
    errors.append("data.json não identifica fonte sync real")
if not isinstance(matches, list) or len(matches) < 1000:
    errors.append(f"data.json tem poucos jogos ou estrutura inválida: {len(matches) if isinstance(matches,list) else 'não-lista'}")
else:
    ids, missing, duplicates, bad_scores = set(), 0, 0, 0
    leagues, future, scheduled = set(), 0, 0
    now = datetime.now(timezone.utc)
    for m in matches:
        mid = str(m.get("id", ""))
        if not mid or mid in ids:
            duplicates += 1
        ids.add(mid)
        if not m.get("home") or not m.get("away") or not m.get("date"):
            missing += 1
        if m.get("league"):
            leagues.add(m["league"])
        try:
            dt = datetime.fromisoformat(str(m["date"]).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            if dt > now:
                future += 1
                if m.get("hg") is None and m.get("ag") is None:
                    scheduled += 1
            if (m.get("hg") is None) != (m.get("ag") is None):
                bad_scores += 1
        except Exception:
            missing += 1
    if duplicates:
        errors.append(f"{duplicates} IDs de jogo duplicados")
    if missing:
        errors.append(f"{missing} jogos sem equipa/data válidas")
    if bad_scores:
        errors.append(f"{bad_scores} jogos com resultado incompleto")
    if len(leagues) < 6:
        errors.append(f"menos de 6 competições no feed: {sorted(leagues)}")
    if future == 0 or scheduled == 0:
        errors.append("não existem jogos futuros agendados no feed")
    print(f"data.json: {len(matches)} jogos, {len(leagues)} ligas, {future} futuros, {scheduled} agendados")

timestamp(data.get("updatedAt"), "data.json")
timestamp(pitch.get("updatedAt"), "pitchapi-data.json")
timestamp(app_data.get("updatedAt"), "pitchapi-app.json")
if not isinstance(app_data.get("teams"), dict) or not app_data.get("teams"):
    errors.append("pitchapi-app.json: equipas em falta/estrutura inválida")
if not isinstance(app_data.get("matches"), dict):
    errors.append("pitchapi-app.json: jogos em falta/estrutura inválida")
else:
    print(f"PitchAPI app: {len(app_data['matches'])} jogos futuros, {len(app_data.get('teams') or {})} equipas")
if pitch.get("source") != "PitchAPI":
    errors.append("pitchapi-data.json não identifica PitchAPI")
if pitch.get("leagueCount", 0) < 6:
    errors.append("PitchAPI: menos de 6 ligas")
if pitch.get("teamCount", 0) < 80:
    errors.append(f"PitchAPI: poucas equipas ({pitch.get('teamCount')})")
if len(pitch.get("playerProfiles", {})) < 100:
    errors.append("PitchAPI: poucos perfis de jogadores")
if len(pitch.get("matches", {})) < 100:
    errors.append("PitchAPI: poucos jogos enriquecidos")
print(f"PitchAPI: {pitch.get('teamCount')} equipas, {len(pitch.get('matches', {}))} jogos enriquecidos, {len(pitch.get('playerProfiles', {}))} perfis")

lineup_matches = lineups.get("matches", {})
if not isinstance(lineup_matches, dict):
    errors.append("lineups.json: matches não é objeto")
else:
    malformed = 0
    for mid, entry in lineup_matches.items():
        for side in ("home", "away"):
            obj = entry.get(side) or {}
            starters = obj.get("starters") or []
            if starters and len(starters) != 11:
                malformed += 1
            if obj.get("confirmed") and len(starters) != 11:
                malformed += 1
    if malformed:
        errors.append(f"lineups.json: {malformed} lados com onze incompleto ou confirmação inválida")
    timestamp(lineups.get("updatedAt"), "lineups.json")
print(f"Onzes: {len(lineup_matches)} jogos em cache")

if report.get("predictions", 0) < 500:
    warnings.append(f"Backtest histórico ainda tem amostra pequena: {report.get('predictions', 0)} previsões")
for market, metrics in report.get("markets", {}).items():
    n, brier, loss = metrics.get("n", 0), metrics.get("brier"), metrics.get("logLoss")
    if n < 500 or brier is None or loss is None or not (0 <= brier <= 2 and 0 <= loss <= 20):
        warnings.append(f"Backtest {market}: métricas incompletas/fora do intervalo")
print(f"Backtest: {report.get('predictions')} previsões · estado {report.get('status')}")

for warning in warnings:
    print("AVISO: " + warning)
if errors:
    for error in errors:
        print("ERRO: " + error)
    sys.exit(1)
print("FUTLAB DATA QUALITY: PASS")
