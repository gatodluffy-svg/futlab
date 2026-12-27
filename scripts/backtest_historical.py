#!/usr/bin/env python3
"""Historical walk-forward diagnostics from result-only fixture history.

This is an independently reproducible goals-based baseline, NOT the live FutLab
TOP 3 model. Each fixture is predicted before its result is added to team history.
"""
import json
import math
from collections import defaultdict
from pathlib import Path

SOURCE = Path("data.json")
OUTPUT = Path("pitchapi-backtest.json")
MIN_HISTORY = 3
WINDOW = 10
MAX_GOALS = 10
BINS = 10


def poisson(lam):
    p = [math.exp(-lam)]
    for k in range(1, MAX_GOALS + 1):
        p.append(p[-1] * lam / k)
    total = sum(p)
    return [v / total for v in p]


def mean(values, default):
    return sum(values) / len(values) if values else default


def score_metrics(rows, key, multiclass=False):
    if not rows:
        return {"n": 0, "brier": None, "logLoss": None, "calibration": []}
    briers, losses, bins = [], [], [[] for _ in range(BINS)]
    for row in rows:
        p, actual = row["p"], row["actual"]
        if multiclass:
            briers.append(sum((p[i] - (1.0 if i == actual else 0.0)) ** 2 for i in range(len(p))))
            chosen = p[actual]
        else:
            briers.append((p - actual) ** 2)
            chosen = p if actual else 1 - p
        losses.append(-math.log(max(1e-12, min(1.0, chosen))))
        if not multiclass:
            bucket = min(BINS - 1, int(p * BINS))
            bins[bucket].append(row)
    calibration = []
    if not multiclass:
        for i, group in enumerate(bins):
            if group:
                calibration.append({
                    "range": f"{i / BINS:.1f}-{(i + 1) / BINS:.1f}",
                    "count": len(group),
                    "meanPredicted": round(mean([x["p"] for x in group], 0), 4),
                    "observedRate": round(mean([x["actual"] for x in group], 0), 4)
                })
    return {"n": len(rows), "brier": round(mean(briers, 0), 5),
            "logLoss": round(mean(losses, 0), 5), "calibration": calibration}


def probabilities(home_lambda, away_lambda):
    hp, ap = poisson(home_lambda), poisson(away_lambda)
    win = draw = loss = over = btts = 0.0
    for h, ph in enumerate(hp):
        for a, pa in enumerate(ap):
            joint = ph * pa
            if h > a:
                win += joint
            elif h == a:
                draw += joint
            else:
                loss += joint
            if h + a >= 3:
                over += joint
            if h > 0 and a > 0:
                btts += joint
    total = win + draw + loss
    return [win / total, draw / total, loss / total], over, btts


def safe_score(value):
    try:
        n = int(value)
        return n if n >= 0 else None
    except (TypeError, ValueError):
        return None


if not SOURCE.exists():
    raise SystemExit("data.json em falta; backtest não executado.")
dataset = json.loads(SOURCE.read_text(encoding="utf-8"))
fixtures = dataset.get("matches", [])
fixtures = sorted(fixtures, key=lambda x: x.get("date") or "")
history = defaultdict(list)
results = {"1x2": [], "over25": [], "btts": []}
total_completed = 0
skipped = 0

for match in fixtures:
    date = match.get("date")
    home, away = match.get("home"), match.get("away")
    hg, ag = safe_score(match.get("hg")), safe_score(match.get("ag"))
    if not date or not home or not away or hg is None or ag is None:
        continue
    total_completed += 1
    hkey = (match.get("league"), home)
    akey = (match.get("league"), away)
    hh, ah = history[hkey][-WINDOW:], history[akey][-WINDOW:]
    # Use only earlier results; current fixture is added below, after prediction.
    if len(hh) >= MIN_HISTORY and len(ah) >= MIN_HISTORY:
        league_games = [g for team_games in history.values() for g in team_games[-WINDOW:]]
        home_avg = mean([g["gf"] for g in league_games if g["home"]], 1.45)
        away_avg = mean([g["gf"] for g in league_games if not g["home"]], 1.15)
        hhome = [g for g in hh if g["home"]]
        aaway = [g for g in ah if not g["home"]]
        h_for = mean([g["gf"] for g in hhome], mean([g["gf"] for g in hh], home_avg))
        h_against = mean([g["ga"] for g in hhome], mean([g["ga"] for g in hh], away_avg))
        a_for = mean([g["gf"] for g in aaway], mean([g["gf"] for g in ah], away_avg))
        a_against = mean([g["ga"] for g in aaway], mean([g["ga"] for g in ah], home_avg))
        # Shrink team rates toward league rates to limit noise from small samples.
        h_attack = 0.75 * h_for / max(0.1, home_avg) + 0.25
        a_defense = 0.75 * a_against / max(0.1, home_avg) + 0.25
        a_attack = 0.75 * a_for / max(0.1, away_avg) + 0.25
        h_defense = 0.75 * h_against / max(0.1, away_avg) + 0.25
        lh = max(0.15, min(4.5, home_avg * (h_attack + a_defense) / 2))
        la = max(0.15, min(4.5, away_avg * (a_attack + h_defense) / 2))
        p1x2, over, btts = probabilities(lh, la)
        actual = 0 if hg > ag else 1 if hg == ag else 2
        results["1x2"].append({"p": p1x2, "actual": actual})
        results["over25"].append({"p": over, "actual": int(hg + ag >= 3)})
        results["btts"].append({"p": btts, "actual": int(hg > 0 and ag > 0)})
    else:
        skipped += 1
    history[hkey].append({"date": date, "home": True, "gf": hg, "ga": ag})
    history[akey].append({"date": date, "home": False, "gf": ag, "ga": hg})

report = {
    "source": "data.json (result history only)",
    "method": "strict chronological walk-forward; rolling 10 previous matches per team; minimum 3 per team; venue split where available; goal-rate shrinkage toward league average; independent Poisson baseline",
    "totalCompletedFixtures": total_completed,
    "predictions": len(results["1x2"]),
    "skippedForInsufficientHistory": skipped,
    "minimumForInterpretation": 500,
    "status": "insufficient_sample" if len(results["1x2"]) < 500 else "diagnostic_only",
    "markets": {
        "1x2": score_metrics(results["1x2"], "1x2", True),
        "over25": score_metrics(results["over25"], "over25"),
        "btts": score_metrics(results["btts"], "btts")
    },
    "note": "Este é um baseline de golos com walk-forward, não o modelo live nem o TOP 3 completo. Brier/Log Loss e calibração são diagnósticos; não provam rentabilidade. Só previsões geradas antes do resultado entram na avaliação."
}
OUTPUT.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
