import json, math
from pathlib import Path

SOURCE = Path("pitchapi-data.json")
OUTPUT = Path("pitchapi-backtest.json")

def metric(stats, period_name, key, side):
    for period in (stats or {}).get("periods", []):
        if str(period.get("period", "")).lower() != period_name.lower():
            continue
        for group in period.get("groups", []):
            for item in group.get("items", []):
                if item.get("key") == key:
                    try:
                        return float(str(item.get(side, "")).split()[0])
                    except (TypeError, ValueError):
                        return None
    return None

def poisson(lam):
    values = [math.exp(-lam)]
    for i in range(1, 10):
        values.append(values[-1] * lam / i)
    total = sum(values)
    return [v / total for v in values]

def avg(rows, key):
    vals = [r[key] for r in rows if isinstance(r.get(key), (int, float))]
    return sum(vals) / len(vals) if vals else None

if not SOURCE.exists():
    raise SystemExit("pitchapi-data.json em falta; backtest não executado.")
data = json.loads(SOURCE.read_text(encoding="utf-8"))
records = list((data.get("matches") or {}).values())
records.sort(key=lambda m: m.get("time_utc") or "")

history = {}
scores = {"brier1x2": [], "logLoss1x2": [], "brierOver25": [], "logLossOver25": []}
predictions = 0

for match in records:
    if str(match.get("status", "")).lower() not in ("finished", "ft", "full_time"):
        continue
    home, away = match.get("home_team") or {}, match.get("away_team") or {}
    hid, aid = home.get("id"), away.get("id")
    if not hid or not aid:
        continue
    try:
        hg, ag = int(match.get("score_home")), int(match.get("score_away"))
    except (TypeError, ValueError):
        continue
    stats = (match.get("details") or {}).get("stats") or {}
    hxg = metric(stats, "All", "expected_goals", "home")
    axg = metric(stats, "All", "expected_goals", "away")
    if hxg is None or axg is None:
        continue
    league = match.get("league") or "unknown"
    hkey, akey = (league, hid), (league, aid)
    hhist, ahist = history.get(hkey, []), history.get(akey, [])
    # Walk-forward: predict only from matches played before this fixture.
    if len(hhist) >= 3 and len(ahist) >= 3:
        hrecent, arecent = hhist[-5:], ahist[-5:]
        hhome = [r for r in hrecent if r["home"]]
        aaway = [r for r in arecent if not r["home"]]
        h_attack = avg(hhome, "xgFor") if len(hhome) >= 2 else avg(hrecent, "xgFor")
        a_def = avg(aaway, "xgAgainst") if len(aaway) >= 2 else avg(arecent, "xgAgainst")
        a_attack = avg(aaway, "xgFor") if len(aaway) >= 2 else avg(arecent, "xgFor")
        h_def = avg(hhome, "xgAgainst") if len(hhome) >= 2 else avg(hrecent, "xgAgainst")
        if all(isinstance(v, (int, float)) for v in (h_attack, a_def, a_attack, h_def)):
            lh = max(.15, min(4.2, (h_attack + a_def) / 2))
            la = max(.15, min(4.2, (a_attack + h_def) / 2))
            ph, pa = poisson(lh), poisson(la)
            probs = [0.0, 0.0, 0.0]
            over = 0.0
            for i, hp in enumerate(ph):
                for j, ap in enumerate(pa):
                    p = hp * ap
                    probs[0 if i > j else 1 if i == j else 2] += p
                    if i + j > 2:
                        over += p
            actual = 0 if hg > ag else 1 if hg == ag else 2
            scores["brier1x2"].append(sum((probs[i] - (1.0 if i == actual else 0.0)) ** 2 for i in range(3)))
            scores["logLoss1x2"].append(-math.log(max(1e-12, probs[actual])))
            actual_over = 1.0 if hg + ag > 2 else 0.0
            scores["brierOver25"].append((over - actual_over) ** 2)
            scores["logLossOver25"].append(-math.log(max(1e-12, over if actual_over else 1 - over)))
            predictions += 1
    history.setdefault(hkey, []).append({"date": match.get("time_utc"), "home": True, "xgFor": hxg, "xgAgainst": axg})
    history.setdefault(akey, []).append({"date": match.get("time_utc"), "home": False, "xgFor": axg, "xgAgainst": hxg})

def mean(values):
    return round(sum(values) / len(values), 5) if values else None

result = {
    "source": "PitchAPI",
    "method": "walk-forward chronological xG Poisson baseline; minimum 3 prior matches per team; last 5 matches; venue split when >=2",
    "predictions": predictions,
    "brier1x2": mean(scores["brier1x2"]),
    "logLoss1x2": mean(scores["logLoss1x2"]),
    "brierOver25": mean(scores["brierOver25"]),
    "logLossOver25": mean(scores["logLossOver25"]),
    "minimumForInterpretation": 100,
    "status": "insufficient_sample" if predictions < 100 else "diagnostic",
    "note": "Este diagnóstico avalia apenas uma referência Poisson baseada em xG. Não é uma calibração do modelo completo TOP 3 nem uma garantia de desempenho."
}
OUTPUT.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(json.dumps(result, ensure_ascii=False))
