import json, os, time, datetime, urllib.request, urllib.parse, urllib.error, tempfile
from pathlib import Path

BASE = "https://api.pitchapi.dev/v1"
KEY = os.environ.get("PITCHAPI", "").strip()
if not KEY:
    raise SystemExit("Secret PITCHAPI em falta.")

LEAGUES = {
    "l_4WFCIZ": "Premier League",
    "l_0ErfuF": "La Liga",
    "l_0ALvwF": "Serie A",
    "l_1Isor4": "Bundesliga",
    "l_3FJFUl": "Ligue 1",
    "l_4QexZg": "Liga Portugal",
}
HEADERS = {"X-API-KEY": KEY, "Accept": "application/json", "User-Agent": "FutLab/1.0"}
TODAY = datetime.datetime.now(datetime.timezone.utc)
CUTOFF = TODAY - datetime.timedelta(days=240)
MAX_ENRICH = 10
MAX_LINEUPS = 12
DELAY = 0.13
CACHE_PATH = Path("pitchapi-data.json")
CATALOG_PATH = Path("pitchapi-leagues.json")

def api(path, params=None, optional=False):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=35) as response:
                payload = json.loads(response.read())
                if "data" not in payload:
                    raise RuntimeError("Envelope PitchAPI sem data")
                time.sleep(DELAY)
                return payload["data"]
        except urllib.error.HTTPError as exc:
            if optional and exc.code in (404, 422):
                return None
            if exc.code == 429 or 500 <= exc.code < 600:
                wait = int(exc.headers.get("Retry-After", "20"))
                time.sleep(max(wait, 10) * (attempt + 1))
                continue
            if optional and exc.code in (400, 403):
                print(f"Endpoint opcional indisponível: {path} HTTP {exc.code}")
                return None
            raise RuntimeError(f"PitchAPI {path}: HTTP {exc.code}") from exc
    raise RuntimeError(f"PitchAPI {path}: excedeu tentativas")

def unwrap_list(obj, key):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        val = obj.get(key)
        if isinstance(val, list):
            return val
    return []

def atomic_json(path, obj):
    fd, tmp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

catalog_data = api("/leagues")
catalog = unwrap_list(catalog_data, "leagues")
if not catalog:
    raise SystemExit("Catálogo PitchAPI vazio; não alterar dados anteriores.")
atomic_json(CATALOG_PATH, {
    "source": "PitchAPI", "updatedAt": TODAY.isoformat(),
    "leagueCount": len(catalog), "leagues": catalog
})
catalog_by_id = {x.get("id"): x for x in catalog if x.get("id")}
for lid in LEAGUES:
    if lid not in catalog_by_id:
        raise SystemExit(f"Liga PitchAPI não encontrada no catálogo: {lid}")

cache = {"source":"PitchAPI","updatedAt":None,"matches":{}}
if CACHE_PATH.exists():
    try:
        loaded = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(loaded.get("matches"), dict):
            cache = loaded
    except Exception as exc:
        print(f"Cache anterior inválido; será reconstruído com cautela: {exc}")
records = cache["matches"]

fixtures = {}
for lid, label in LEAGUES.items():
    league = catalog_by_id[lid]
    seasons = league.get("seasons") or []
    for season in seasons[-2:]:
        data = api(f"/leagues/{lid}/matches", {"season": season, "status": "all"})
        for m in unwrap_list(data, "matches"):
            mid = m.get("id")
            if not mid:
                continue
            m["_futlab_league"] = label
            m["_futlab_season"] = season
            fixtures[mid] = m

def parse_dt(m):
    raw = m.get("time_utc") or m.get("date") or ""
    try:
        d = datetime.datetime.fromisoformat(raw.replace("Z","+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=datetime.timezone.utc)
        return d.astimezone(datetime.timezone.utc)
    except Exception:
        return None

finished = []
upcoming = []
for m in fixtures.values():
    dt = parse_dt(m)
    status = str(m.get("status","")).lower()
    if status == "finished" and dt and dt >= CUTOFF:
        finished.append((dt,m))
    elif status in ("not_started","scheduled","upcoming") and dt and TODAY <= dt <= TODAY + datetime.timedelta(days=7):
        upcoming.append((dt,m))
finished.sort(reverse=True, key=lambda x:x[0])
upcoming.sort(key=lambda x:x[0])

updated = 0
errors = 0
for dt, m in finished:
    mid = m["id"]
    old = records.get(mid, {})
    last = old.get("lastFetched")
    retry = True
    if last:
        try:
            retry = (TODAY - datetime.datetime.fromisoformat(last.replace("Z","+00:00"))).total_seconds() > 86400
        except Exception:
            retry = True
    if last and not retry:
        continue
    if all(old.get("details", {}).get(k) is not None for k in ("shots","stats","advanced")):
        continue
    if updated >= MAX_ENRICH:
        break
    details = old.get("details", {})
    for key, suffix in [
        ("shots","shots"), ("stats","stats"), ("advanced","advanced")
    ]:
        if details.get(key):
            continue
        try:
            details[key] = api(f"/matches/{mid}/{suffix}", optional=True)
        except Exception as exc:
            errors += 1
            print(f"Falha opcional {mid}/{suffix}: {exc}")
            details[key] = None
    records[mid] = {
        "id": mid, "league": m.get("_futlab_league"),
        "season": m.get("_futlab_season"), "time_utc": m.get("time_utc"),
        "home_team": m.get("home_team"), "away_team": m.get("away_team"),
        "status": m.get("status"), "score_home": m.get("score_home"),
        "score_away": m.get("score_away"), "details": details,
        "lastFetched": TODAY.isoformat()
    }
    updated += 1

# Confirmed/predicted lineups for near-term fixtures; keep the API's confirmed flag.
lineup_updates = 0
for dt, m in upcoming[:MAX_LINEUPS]:
    mid = m["id"]
    old = records.get(mid, {})
    last = old.get("lineupFetched")
    if last:
        try:
            if (TODAY - datetime.datetime.fromisoformat(last.replace("Z","+00:00"))).total_seconds() < 21600:
                continue
        except Exception:
            pass
    try:
        lineup = api(f"/matches/{mid}/lineups", optional=True)
        records[mid] = {
            "id": mid, "league": m.get("_futlab_league"),
            "season": m.get("_futlab_season"), "time_utc": m.get("time_utc"),
            "home_team": m.get("home_team"), "away_team": m.get("away_team"),
            "status": m.get("status"), "score_home": None, "score_away": None,
            "details": {**old.get("details", {}), "lineups": lineup},
            "lastFetched": old.get("lastFetched"), "lineupFetched": TODAY.isoformat()
        }
        lineup_updates += 1
    except Exception as exc:
        errors += 1
        print(f"Falha alinhamentos {mid}: {exc}")

# Build rolling team indicators from shot-level xG, retaining the ten latest matches.
team_games = {}
for rec in records.values():
    if str(rec.get("status","")).lower() not in ("finished","ft","full_time"):
        continue
    home = rec.get("home_team") or {}
    away = rec.get("away_team") or {}
    if not home.get("id") or not away.get("id"):
        continue
    try:
        hg, ag = int(rec.get("score_home")), int(rec.get("score_away"))
    except (TypeError, ValueError):
        hg = ag = None
    shots_data = (rec.get("details") or {}).get("shots") or {}
    periods = unwrap_list(shots_data, "periods")
    sums = {home["id"]: {"xg":0.0,"xgot":0.0,"shots":0,"xg_n":0,"xgot_n":0},
            away["id"]: {"xg":0.0,"xgot":0.0,"shots":0,"xg_n":0,"xgot_n":0}}
    has_shot_feed = bool(periods)
    for period in periods:
        for shot in period.get("shots", []):
            tid = shot.get("team_id")
            if tid not in sums:
                continue
            sums[tid]["shots"] += 1
            if isinstance(shot.get("expected_goals"), (int,float)):
                sums[tid]["xg"] += shot["expected_goals"]
                sums[tid]["xg_n"] += 1
            if isinstance(shot.get("expected_goals_on_target"), (int,float)):
                sums[tid]["xgot"] += shot["expected_goals_on_target"]
                sums[tid]["xgot_n"] += 1
    stamp = rec.get("time_utc") or ""
    for team, opp, gf, ga, is_home in (
        (home,away,hg,ag,True),(away,home,ag,hg,False)
    ):
        v, o = sums[team["id"]], sums[opp["id"]]
        team_games.setdefault(team["id"], {"name":team.get("name"),"games":[]})["games"].append({
            "date":stamp, "home":is_home, "goalsFor":gf, "goalsAgainst":ga,
            "xgFor":v["xg"] if v["xg_n"] else None,
            "xgAgainst":o["xg"] if o["xg_n"] else None,
            "shotsFor":v["shots"] if has_shot_feed else None,
            "shotsAgainst":o["shots"] if has_shot_feed else None,
            "xgotFor":v["xgot"] if v["xgot_n"] else None
        })

teams = {}
for tid, obj in team_games.items():
    games = sorted(obj["games"], key=lambda x:x["date"])[-10:]
    if not games:
        continue
    valid = [g for g in games if g["goalsFor"] is not None and g["goalsAgainst"] is not None]
    def outcome(g):
        return "V" if g["goalsFor"] > g["goalsAgainst"] else "E" if g["goalsFor"] == g["goalsAgainst"] else "D"
    def average(items, key):
        vals = [g[key] for g in items if isinstance(g.get(key),(int,float))]
        return round(sum(vals)/len(vals),2) if vals else None
    home_games = [g for g in games if g["home"]]
    away_games = [g for g in games if not g["home"]]
    last5 = valid[-5:]
    teams[tid] = {
        "name": obj.get("name"), "matches": len(games),
        "xgFor": average(games,"xgFor"), "xgAgainst": average(games,"xgAgainst"),
        "shotsFor": average(games,"shotsFor"), "shotsAgainst": average(games,"shotsAgainst"),
        "xgotFor": average(games,"xgotFor"),
        "goalsFor": average(valid,"goalsFor"), "goalsAgainst": average(valid,"goalsAgainst"),
        "form": "".join(outcome(g) for g in last5),
        "wins": sum(1 for g in last5 if outcome(g)=="V"),
        "draws": sum(1 for g in last5 if outcome(g)=="E"),
        "losses": sum(1 for g in last5 if outcome(g)=="D"),
        "home": {"matches":len(home_games),"xgFor":average(home_games,"xgFor"),
                 "xgAgainst":average(home_games,"xgAgainst"),
                 "goalsFor":average(home_games,"goalsFor"),
                 "goalsAgainst":average(home_games,"goalsAgainst")},
        "away": {"matches":len(away_games),"xgFor":average(away_games,"xgFor"),
                 "xgAgainst":average(away_games,"xgAgainst"),
                 "goalsFor":average(away_games,"goalsFor"),
                 "goalsAgainst":average(away_games,"goalsAgainst")},
        "sample": games
    }

out = {
    "source":"PitchAPI", "updatedAt":TODAY.isoformat(),
    "leagueCount":len(LEAGUES), "fixtureCount":len(fixtures),
    "enrichedMatches":sum(1 for x in records.values() if (x.get("details") or {}).get("shots")),
    "teamCount":len(teams), "teams":teams, "matches":records,
    "lastRun":{"enriched":updated,"lineups":lineup_updates,"optionalErrors":errors,
               "finishedCandidates":len(finished),"upcomingCandidates":len(upcoming),"lineupLimit":MAX_LINEUPS,"enrichLimit":MAX_ENRICH}
}
atomic_json(CACHE_PATH, out)
print(json.dumps(out["lastRun"], ensure_ascii=False))
print(f"PitchAPI sincronizada: {len(records)} jogos guardados, {len(teams)} equipas com métricas xG.")
