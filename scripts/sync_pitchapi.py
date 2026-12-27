import json, os, time, datetime, urllib.request, urllib.parse, urllib.error, tempfile
from pitchapi_utils import parse_metric_number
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
MAX_ENRICH = 50
MAX_PLAYER_ENRICH = 15
PLAYER_LOOKBACK_DAYS = 60
MAX_LINEUPS = 20
MAX_CONTEXT = 40
DELAY = 0.35
CACHE_PATH = Path("pitchapi-data.json")
CATALOG_PATH = Path("pitchapi-leagues.json")

def api(path, params=None, optional=False):
    url = BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HEADERS)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=35) as response:
                payload = json.loads(response.read())
                if "data" not in payload:
                    raise RuntimeError("Envelope PitchAPI sem data")
                time.sleep(DELAY)
                return payload["data"]
        except urllib.error.HTTPError as exc:
            if optional and exc.code in (404, 422, 400, 403):
                time.sleep(DELAY)
                print(f"Endpoint opcional indisponível: {path} HTTP {exc.code}")
                return None
            if exc.code == 429:
                try:
                    wait = int(exc.headers.get("Retry-After", "20"))
                except (TypeError, ValueError):
                    wait = 20
                if wait > 120:
                    pause_for_quota(path, wait, exc)
                time.sleep(max(wait, 10))
                continue
            if 500 <= exc.code < 600:
                time.sleep(min(30, 5 * (attempt + 1)))
                continue
            raise RuntimeError(f"PitchAPI {path}: HTTP {exc.code}") from exc
    raise RuntimeError(f"PitchAPI {path}: excedeu 3 tentativas; será tentado no próximo ciclo")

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

# Load the full historical cache before making any API call. If the provider
# reports a daily quota reset several hours away, keep this known-good data,
# mark the pause and let the normal workflow rebuild/publish its compact view.
cache = {"source":"PitchAPI","updatedAt":None,"matches":{}}
if CACHE_PATH.exists():
    try:
        loaded = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(loaded.get("matches"), dict):
            cache = loaded
    except Exception as exc:
        print(f"Cache anterior inválido; será reconstruído com cautela: {exc}")
records = cache["matches"]

def complete_cache():
    return (
        len(records) >= 500
        and len(cache.get("teams") or {}) >= 100
        and len(cache.get("playerProfiles") or {}) >= 1000
    )

def pause_for_quota(path, wait, cause=None):
    if not complete_cache():
        raise RuntimeError(
            f"PitchAPI {path}: limite diário de {wait}s e cache anterior incompleta; "
            "sincronização interrompida para evitar publicar dados incompletos."
        ) from cause
    until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=wait)
    cache["quotaPauseUntil"] = until.isoformat()
    cache["quotaPauseReason"] = "daily_quota"
    atomic_json(CACHE_PATH, cache)
    print(
        f"PitchAPI com quota diária até {until.isoformat()}; "
        f"mantida cache anterior completa ({len(records)} jogos, "
        f"{len(cache.get('teams') or {})} equipas, "
        f"{len(cache.get('playerProfiles') or {})} perfis)."
    )
    raise SystemExit(0)

pause_until = cache.get("quotaPauseUntil")
if pause_until:
    try:
        pause_dt = datetime.datetime.fromisoformat(str(pause_until).replace("Z", "+00:00"))
        if pause_dt.tzinfo is None:
            pause_dt = pause_dt.replace(tzinfo=datetime.timezone.utc)
        if TODAY < pause_dt:
            print(f"PitchAPI em pausa por quota até {pause_dt.isoformat()}; manter cache completa sem chamar a API.")
            raise SystemExit(0)
    except ValueError:
        pass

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
    if isinstance(m,dict):
        raw = m.get("time_utc") or m.get("date") or ""
    else:
        raw = m or ""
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

# Persist the canonical competition/team/date fields for every upcoming match.
# Keep canonical competition/team/date fields available to the app snapshot;
# optional context and lineup request limits must not decide match identification.
for _, fixture in upcoming:
    mid = fixture["id"]
    record = records.setdefault(mid, {})
    record.update({
        "id": mid,
        "league": fixture.get("_futlab_league"),
        "season": fixture.get("_futlab_season"),
        "time_utc": fixture.get("time_utc"),
        "home_team": fixture.get("home_team"),
        "away_team": fixture.get("away_team"),
        "status": fixture.get("status"),
    })
    record.setdefault("details", {})
    record.setdefault("context", {})

# Contexto pré-jogo: resumo oficial (árbitro/estádio) e H2H. Atualiza no máximo
# 40 jogos por execução e reutiliza dados recentes para proteger a quota da API.
context_updates = 0
for dt, m in upcoming:
    if context_updates >= MAX_CONTEXT:
        break
    mid = m["id"]
    old = records.get(mid, {})
    context = old.get("context") or {}
    fetched = context.get("fetchedAt")
    refresh = True
    if fetched:
        try:
            refresh = (TODAY - datetime.datetime.fromisoformat(fetched.replace("Z","+00:00"))).total_seconds() > 43200
        except Exception:
            refresh = True
    if not refresh:
        continue
    try:
        summary = api(f"/matches/{mid}", optional=True)
        h2h = api(f"/matches/{mid}/h2h", optional=True)
        old_context = old.get("context") or {}
        context = {**old_context, "summary": summary, "h2h": h2h, "fetchedAt": TODAY.isoformat()}
        records[mid] = {
            "id": mid, "league": m.get("_futlab_league"),
            "season": m.get("_futlab_season"), "time_utc": m.get("time_utc"),
            "home_team": m.get("home_team"), "away_team": m.get("away_team"),
            "status": m.get("status"), "score_home": None, "score_away": None,
            "details": old.get("details", {}), "context": context,
            "lastFetched": old.get("lastFetched"),
            "lineupFetched": old.get("lineupFetched")
        }
        context_updates += 1
    except Exception as exc:
        print(f"Falha contexto pré-jogo {mid}: {exc}")

# Elo por competição: ajusta a força dos adversários sem comparar ligas diferentes.
elo = {}
elo_before = {}
last_played = {}
for fixture in sorted(fixtures.values(), key=lambda m: parse_dt(m) or TODAY):
    home = fixture.get("home_team") or {}
    away = fixture.get("away_team") or {}
    hid, aid = home.get("id"), away.get("id")
    if not hid or not aid:
        continue
    league = fixture.get("_futlab_league") or "unknown"
    hk, ak = (league, hid), (league, aid)
    rh, ra = elo.get(hk, 1500.0), elo.get(ak, 1500.0)
    elo_before[fixture["id"]] = (rh, ra)
    if str(fixture.get("status", "")).lower() != "finished":
        continue
    try:
        hg, ag = int(fixture.get("score_home")), int(fixture.get("score_away"))
    except (TypeError, ValueError):
        continue
    stamp = parse_dt(fixture)
    if stamp:
        for tid in (hid, aid):
            if tid not in last_played or stamp > last_played[tid]:
                last_played[tid] = stamp
    expected_home = 1 / (1 + 10 ** ((ra - (rh + 62)) / 400))
    actual_home = 1.0 if hg > ag else 0.5 if hg == ag else 0.0
    margin = max(1.0, min(2.2, 1 + 0.18 * abs(hg - ag)))
    delta = 20 * margin * (actual_home - expected_home)
    elo[hk], elo[ak] = rh + delta, ra - delta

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
    if last and not retry and old.get("analysisVersion", 0) >= 2:
        continue
    if old.get("analysisVersion", 0) >= 2 and all(old.get("details", {}).get(k) is not None for k in ("shots","stats","advanced","match","events")):
        continue
    if updated >= MAX_ENRICH:
        break
    details = old.get("details", {})
    for key, suffix in [
        ("shots","shots"), ("stats","stats"), ("advanced","advanced"),
        ("match",""), ("events","events")
    ]:
        if details.get(key):
            continue
        try:
            endpoint = f"/matches/{mid}" if key == "match" else f"/matches/{mid}/{suffix}"
            details[key] = api(endpoint, optional=True)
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
        "context": old.get("context", {}),
        "analysisVersion": 2,
        "lastFetched": TODAY.isoformat()
    }
    updated += 1

# Player-level endpoints add minutes, goals, assists, xG/xA, duels, defensive work,
# per-half contributions, momentum, heatmaps and pass-network structure.
# They are limited to 15 recent matches per run to stay comfortably below the
# documented 15,000-request/day free allowance.
player_updates = 0
for dt, m in finished:
    if dt < TODAY - datetime.timedelta(days=PLAYER_LOOKBACK_DAYS):
        continue
    if player_updates >= MAX_PLAYER_ENRICH:
        break
    mid = m["id"]
    old = records.get(mid, {})
    details = old.get("details") or {}
    fetched = old.get("playerDetailsFetchedAt")
    if fetched:
        try:
            age = (TODAY - datetime.datetime.fromisoformat(fetched.replace("Z","+00:00"))).total_seconds()
            retry_window = 6 * 3600 if old.get("playerDetailsRetry") else 30 * 86400
            if age < retry_window:
                continue
        except Exception:
            pass
    endpoints = [
        ("players", "players"),
        ("advancedPlayers", "advanced/players"),
        ("playerHalves", "players/halves"),
        ("momentum", "momentum"),
        ("heatmaps", "heatmaps"),
        ("passNetwork", "advanced/network"),
        ("passNetworkFull", "advanced/network/full"),
    ]
    player_details_failed = False
    for key, suffix in endpoints:
        if details.get(key) is not None:
            continue
        try:
            details[key] = api(f"/matches/{mid}/{suffix}", optional=True)
        except Exception as exc:
            errors += 1
            player_details_failed = True
            print(f"Falha opcional {mid}/{suffix}: {exc}")
            details[key] = None
    records[mid] = {
        **old,
        "details": details,
        "playerDetailsFetchedAt": TODAY.isoformat(),
        "playerDetailsVersion": 1,
        "playerDetailsRetry": player_details_failed,
    }
    player_updates += 1

# Confirmed/predicted lineups for near-term fixtures; keep the API's confirmed flag.
lineup_updates = 0
for dt, m in upcoming:
    mid = m["id"]
    old = records.get(mid, {})
    last = old.get("lineupFetched")
    if last:
        try:
            if (TODAY - datetime.datetime.fromisoformat(last.replace("Z","+00:00"))).total_seconds() < 21600:
                continue
        except Exception:
            pass
    if lineup_updates >= MAX_LINEUPS:
        break
    try:
        lineup = api(f"/matches/{mid}/lineups", optional=True)
        records[mid] = {
            "id": mid, "league": m.get("_futlab_league"),
            "season": m.get("_futlab_season"), "time_utc": m.get("time_utc"),
            "home_team": m.get("home_team"), "away_team": m.get("away_team"),
            "status": m.get("status"), "score_home": None, "score_away": None,
            "details": {**old.get("details", {}), "lineups": lineup},
            "context": old.get("context", {}),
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
    shot_profiles = {home["id"]: {"insideBox":0,"setPiece":0,"fastBreak":0,"headers":0,"penalties":0,"leftFoot":0,"rightFoot":0},
                     away["id"]: {"insideBox":0,"setPiece":0,"fastBreak":0,"headers":0,"penalties":0,"leftFoot":0,"rightFoot":0}}
    has_shot_feed = bool(periods)
    for period in periods:
        for shot in period.get("shots", []):
            tid = shot.get("team_id")
            if tid not in sums:
                continue
            sums[tid]["shots"] += 1
            if shot.get("is_inside_box") is True:
                shot_profiles[tid]["insideBox"] += 1
            if shot.get("situation") in ("FromCorner","SetPiece","FreeKick","ThrowInSetPiece","Penalty"):
                shot_profiles[tid]["setPiece"] += 1
            if shot.get("situation") == "FastBreak":
                shot_profiles[tid]["fastBreak"] += 1
            if shot.get("shot_type") == "Header":
                shot_profiles[tid]["headers"] += 1
            if shot.get("shot_type") == "LeftFoot":
                shot_profiles[tid]["leftFoot"] += 1
            if shot.get("shot_type") == "RightFoot":
                shot_profiles[tid]["rightFoot"] += 1
            if shot.get("situation") == "Penalty":
                shot_profiles[tid]["penalties"] += 1
            if isinstance(shot.get("expected_goals"), (int,float)):
                sums[tid]["xg"] += shot["expected_goals"]
                sums[tid]["xg_n"] += 1
            if isinstance(shot.get("expected_goals_on_target"), (int,float)):
                sums[tid]["xgot"] += shot["expected_goals_on_target"]
                sums[tid]["xgot_n"] += 1
    stamp = rec.get("time_utc") or ""
    stats_data = (rec.get("details") or {}).get("stats") or {}
    def metric(period_name, key, side):
        for period in unwrap_list(stats_data, "periods"):
            if str(period.get("period", "")).lower() != period_name.lower():
                continue
            for group in period.get("groups", []):
                for item in group.get("items", []):
                    if item.get("key") == key:
                        return parse_metric_number(item, side)
        return None
    all_stats = {
        home["id"]: {"xg":metric("All","expected_goals","home"),
                     "npxg":metric("All","expected_goals_non_penalty","home"),
                     "xgot":metric("All","expected_goals_on_target","home"),
                     "shots":metric("All","total_shots","home")},
        away["id"]: {"xg":metric("All","expected_goals","away"),
                     "npxg":metric("All","expected_goals_non_penalty","away"),
                     "xgot":metric("All","expected_goals_on_target","away"),
                     "shots":metric("All","total_shots","away")}
    }
    first_half = {
        home["id"]: {"xg":metric("FirstHalf","expected_goals","home"),
                     "xgot":metric("FirstHalf","expected_goals_on_target","home"),
                     "shots":metric("FirstHalf","total_shots","home")},
        away["id"]: {"xg":metric("FirstHalf","expected_goals","away"),
                     "xgot":metric("FirstHalf","expected_goals_on_target","away"),
                     "shots":metric("FirstHalf","total_shots","away")}
    }
    second_half = {
        home["id"]: {"xg":metric("SecondHalf","expected_goals","home"),
                     "xgot":metric("SecondHalf","expected_goals_on_target","home"),
                     "shots":metric("SecondHalf","total_shots","home")},
        away["id"]: {"xg":metric("SecondHalf","expected_goals","away"),
                     "xgot":metric("SecondHalf","expected_goals_on_target","away"),
                     "shots":metric("SecondHalf","total_shots","away")}
    }
    advanced_data = (rec.get("details") or {}).get("advanced") or {}
    advanced_by_id = {
        (x.get("team") or {}).get("id"): x
        for x in advanced_data.get("teams", [])
        if isinstance(x, dict)
    }
    def stat_percent(period_name, key, side):
        for period in unwrap_list(stats_data, "periods"):
            if str(period.get("period", "")).lower() != period_name.lower():
                continue
            for group in period.get("groups", []):
                for item in group.get("items", []):
                    if item.get("key") == key:
                        raw = str(item.get(side, ""))
                        if "(" in raw and "%" in raw:
                            try:
                                return float(raw.split("(", 1)[1].split("%", 1)[0])
                            except (TypeError, ValueError):
                                return None
        return None
    rating_pair = elo_before.get(rec.get("id"), (None, None))
    for idx, (team, opp, gf, ga, is_home) in enumerate((
        (home,away,hg,ag,True),(away,home,ag,hg,False)
    )):
        v, o = sums[team["id"]], sums[opp["id"]]
        adv = advanced_by_id.get(team["id"], {})
        territory = adv.get("territory") or {}
        passing = adv.get("passing") or {}
        carrying = adv.get("carrying") or {}
        creation = adv.get("creation") or {}
        sca_breakdown = creation.get("sca_breakdown") or {}
        possession_value = adv.get("possession_value") or {}
        defending = adv.get("defending") or {}
        tempo = adv.get("tempo") or {}
        side = "home" if is_home else "away"
        opp_side = "away" if is_home else "home"
        team_games.setdefault(team["id"], {"name":team.get("name"),"games":[]})["games"].append({
            "date":stamp, "home":is_home, "goalsFor":gf, "goalsAgainst":ga,
            "xgFor":v["xg"] if v["xg_n"] else all_stats[team["id"]]["xg"],
            "xgAgainst":o["xg"] if o["xg_n"] else all_stats[opp["id"]]["xg"],
            "npxgFor":all_stats[team["id"]].get("npxg"),
            "npxgAgainst":all_stats[opp["id"]].get("npxg"),
            "shotsFor":v["shots"] if has_shot_feed else all_stats[team["id"]]["shots"],
            "shotsAgainst":o["shots"] if has_shot_feed else all_stats[opp["id"]]["shots"],
            "xgotFor":v["xgot"] if v["xgot_n"] else all_stats[team["id"]]["xgot"],
            "xgotAgainst":o["xgot"] if o["xgot_n"] else all_stats[opp["id"]]["xgot"],
            "xgFirstHalfFor":first_half[team["id"]]["xg"],
            "xgFirstHalfAgainst":first_half[opp["id"]]["xg"],
            "xgSecondHalfFor":second_half[team["id"]]["xg"],
            "xgSecondHalfAgainst":second_half[opp["id"]]["xg"],
            "xgotFirstHalfFor":first_half[team["id"]]["xgot"],
            "shotsFirstHalfFor":first_half[team["id"]]["shots"],
            "possession": territory.get("possession_pct") if isinstance(territory.get("possession_pct"), (int,float)) else metric("All","BallPossesion",side),
            "fieldTilt": territory.get("field_tilt"),
            "finalThirdEntries": territory.get("final_third_entries"),
            "boxEntries": territory.get("box_entries"),
            "passAccuracy": passing.get("pass_accuracy") if isinstance(passing.get("pass_accuracy"), (int,float)) else stat_percent("All","accurate_passes",side),
            "passes": passing.get("passes"),
            "passesIntoBox": passing.get("passes_into_box"),
            "progressivePasses": passing.get("progressive_passes"),
            "progressivePassDistance": passing.get("progressive_pass_distance"),
            "keyPasses": passing.get("key_passes"),
            "passesInOppHalf": metric("All","opposition_half_passes",side),
            "ppda": defending.get("ppda"),
            "directSpeed": tempo.get("direct_speed"),
            "passesPerSequence": tempo.get("passes_per_sequence"),
            "avgDefensiveActionX": defending.get("avg_defensive_action_x"),
            "directAttacks": tempo.get("direct_attacks"),
            "buildupAttacks": tempo.get("buildup_attacks"),
            "sequenceTime": tempo.get("sequence_time"),
            "avgActionX": territory.get("avg_action_x"),
            "xtTotal": possession_value.get("xt_total"),
            "vaepTotal": possession_value.get("vaep_total"),
            "vaepOffensive": possession_value.get("vaep_offensive"),
            "vaepDefensive": possession_value.get("vaep_defensive"),
            "pvTotal": possession_value.get("pv_total"),
            "pvOffensive": possession_value.get("pv_offensive"),
            "pvDefensive": possession_value.get("pv_defensive"),
            "carries": carrying.get("carries"),
            "carryDistance": carrying.get("carry_distance"),
            "progressiveCarries": carrying.get("progressive_carries"),
            "progressiveCarryDistance": carrying.get("progressive_carry_distance"),
            "miscontrols": carrying.get("miscontrols"),
            "dispossessed": carrying.get("dispossessed"),
            "carriesIntoFinalThird": carrying.get("carries_into_final_third"),
            "carriesIntoBox": carrying.get("carries_into_box"),
            "takeOns": carrying.get("take_ons"),
            "takeOnsWon": carrying.get("take_ons_won"),
            "sca": creation.get("sca"),
            "gca": creation.get("gca"),
            "secondAssists": creation.get("second_assists"),
            "chancesCreated": creation.get("chances_created"),
            "scaDefensive": sca_breakdown.get("defensive"),
            "scaFoulDrawn": sca_breakdown.get("foul_drawn"),
            "scaPassDead": sca_breakdown.get("pass_dead"),
            "scaPassLive": sca_breakdown.get("pass_live"),
            "scaShot": sca_breakdown.get("shot"),
            "scaTakeOn": sca_breakdown.get("take_on"),
            "xag": creation.get("xag"),
            "highTurnovers": defending.get("high_turnovers"),
            "counterpressRegains5s": defending.get("counterpress_regains_5s"),
            "ballRecoveryTime": defending.get("ball_recovery_time"),
            "opponentPasses": defending.get("opponent_passes"),
            "defensiveActions": defending.get("defensive_actions"),
            "tackles": defending.get("tackles"),
            "interceptions": defending.get("interceptions"),
            "aerials": defending.get("aerials"),
            "aerialsWon": defending.get("aerials_won"),
            "challenges": defending.get("challenges"),
            "throughBalls": passing.get("through_balls"),
            "switches": passing.get("switches"),
            "crosses": passing.get("crosses"),
            "assists": passing.get("assists"),
            "xgSetPlay": metric("All","expected_goals_set_play",side),
            "xgAgainstSetPlay": metric("All","expected_goals_set_play",opp_side),
            "xgOpenPlay": metric("All","expected_goals_open_play",side),
            "corners": metric("All","corners",side),
            "touchesOppBox": metric("All","touches_opp_box",side),
            "ownHalfPasses": metric("All","own_half_passes",side),
            "accurateCrosses": metric("All","accurate_crosses",side),
            "playerThrows": metric("All","player_throws",side),
            "offsides": metric("All","Offsides",side),
            "shotsOutsideBox": metric("All","shots_outside_box",side),
            "shotsWoodwork": metric("All","shots_woodwork",side),
            "bigChances": metric("All","big_chance",side),
            "bigChancesMissed": metric("All","big_chance_missed_title",side),
            "shotsOffTarget": metric("All","ShotsOffTarget",side),
            "shotsOnTarget": metric("All","ShotsOnTarget",side),
            "distanceCoveredKm": (metric("All","physical_metrics_distance_covered",side)/1000) if metric("All","physical_metrics_distance_covered",side) is not None else None,
            "runningDistanceKm": (metric("All","physical_metrics_running",side)/1000) if metric("All","physical_metrics_running",side) is not None else None,
            "sprintingDistanceKm": (metric("All","physical_metrics_sprinting",side)/1000) if metric("All","physical_metrics_sprinting",side) is not None else None,
            "sprints": metric("All","physical_metrics_number_of_sprints",side),
            "longBallsAccuracy": stat_percent("All","long_balls_accurate",side),
            "successfulDribbles": metric("All","dribbles_succeeded",side),
            "duelsWon": metric("All","duel_won",side),
            "groundDuelsWon": metric("All","ground_duels_won",side),
            "fouls": metric("All","fouls",side),
            "yellowCards": metric("All","yellow_cards",side),
            "redCards": metric("All","red_cards",side),
            "clearances": metric("All","clearances",side),
            "blocks": metric("All","shot_blocks",side),
            "keeperSaves": metric("All","keeper_saves",side),
            "shotsOnTargetAgainst": metric("All","ShotsOnTarget",opp_side),
            "shotsOnTargetFor": metric("All","ShotsOnTarget",side),
            "totalShots": metric("All","total_shots",side),
            "shotsInsideBox": shot_profiles[team["id"]]["insideBox"] if has_shot_feed else None,
            "setPieceShots": shot_profiles[team["id"]]["setPiece"] if has_shot_feed else None,
            "fastBreakShots": shot_profiles[team["id"]]["fastBreak"] if has_shot_feed else None,
            "headerShots": shot_profiles[team["id"]]["headers"] if has_shot_feed else None,
            "penaltyShots": shot_profiles[team["id"]]["penalties"] if has_shot_feed else None,
            "leftFootShots": shot_profiles[team["id"]]["leftFoot"] if has_shot_feed else None,
            "rightFootShots": shot_profiles[team["id"]]["rightFoot"] if has_shot_feed else None,
            "opponent":opp.get("name"),
            "opponentElo":rating_pair[1-idx],
            "eloBefore":rating_pair[idx],
            "league":rec.get("league")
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
    def weighted_average(items, key):
        vals = [(g.get(key), i + 1) for i, g in enumerate(items)]
        vals = [(v, w) for v, w in vals if isinstance(v, (int,float))]
        return round(sum(v*w for v,w in vals)/sum(w for _,w in vals), 2) if vals else None
    recent5 = games[-5:]
    form_points = {"V":3,"E":1,"D":0}
    weighted_form = [(form_points[outcome(g)], i+1) for i,g in enumerate(recent5) if g["goalsFor"] is not None and g["goalsAgainst"] is not None]
    weighted_form_score = round(sum(v*w for v,w in weighted_form)/sum(w for _,w in weighted_form),2) if weighted_form else None
    recent_cutoff = TODAY - datetime.timedelta(days=14)
    games_last_14 = 0
    for fixture in fixtures.values():
        if str(fixture.get("status", "")).lower() != "finished":
            continue
        stamp = parse_dt(fixture)
        ids = ((fixture.get("home_team") or {}).get("id"), (fixture.get("away_team") or {}).get("id"))
        if stamp and stamp >= recent_cutoff and tid in ids:
            games_last_14 += 1
    home_games = [g for g in games if g["home"]]
    away_games = [g for g in games if not g["home"]]
    last5 = valid[-5:]
    teams[tid] = {
        "name": obj.get("name"), "matches": len(games),
        "xgMatches": sum(1 for g in games if isinstance(g.get("xgFor"),(int,float)) and isinstance(g.get("xgAgainst"),(int,float))),
        "xgFor": average(games,"xgFor"), "xgAgainst": average(games,"xgAgainst"),
        "npxgFor": average(games,"npxgFor"), "npxgAgainst": average(games,"npxgAgainst"),
        "npxgForRecent": weighted_average(recent5,"npxgFor"),
        "npxgAgainstRecent": weighted_average(recent5,"npxgAgainst"),
        "shotsFor": average(games,"shotsFor"), "shotsAgainst": average(games,"shotsAgainst"),
        "xgotFor": average(games,"xgotFor"), "xgotAgainst": average(games,"xgotAgainst"),
        "xgFirstHalfFor": average(games,"xgFirstHalfFor"),
        "xgFirstHalfAgainst": average(games,"xgFirstHalfAgainst"),
        "firstHalfMatches": sum(1 for g in games if isinstance(g.get("xgFirstHalfFor"),(int,float)) and isinstance(g.get("xgFirstHalfAgainst"),(int,float))),
        "xgotFirstHalfFor": average(games,"xgotFirstHalfFor"),
        "shotsFirstHalfFor": average(games,"shotsFirstHalfFor"),
        "elo": round(elo.get((games[-1].get("league"), tid), 1500.0), 1),
        "opponentStrength": round(average(games,"opponentElo") or 1500.0, 1),
        "lastPlayed": last_played.get(tid).isoformat() if tid in last_played else None,
        "goalsFor": average(valid,"goalsFor"), "goalsAgainst": average(valid,"goalsAgainst"),
        "xgForRecent": weighted_average(recent5,"xgFor"),
        "xgAgainstRecent": weighted_average(recent5,"xgAgainst"),
        "goalsForRecent": weighted_average(recent5,"goalsFor"),
        "goalsAgainstRecent": weighted_average(recent5,"goalsAgainst"),
        "formPointsWeighted": weighted_form_score,
        "gamesLast14Days": games_last_14,
        "conversionRate": round(100*sum(g["goalsFor"] for g in valid if isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0)/sum(g["totalShots"] for g in valid if isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in valid) else None,
        "savePct": round(100*sum(g["keeperSaves"] for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"])/sum(g["shotsOnTargetAgainst"] for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"]),2) if sum(1 for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"])>=3 else None,
        "saveMatches": sum(1 for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"]),
        "possession": average(games,"possession"),
        "fieldTilt": average(games,"fieldTilt"),
        "finalThirdEntries": average(games,"finalThirdEntries"),
        "boxEntries": average(games,"boxEntries"),
        "passAccuracy": average(games,"passAccuracy"),
        "passes": average(games,"passes"),
        "passesIntoBox": average(games,"passesIntoBox"),
        "progressivePassDistance": average(games,"progressivePassDistance"),
        "progressivePasses": average(games,"progressivePasses"),
        "keyPasses": average(games,"keyPasses"),
        "passesInOppHalf": average(games,"passesInOppHalf"),
        "ppda": average(games,"ppda"),
        "directSpeed": average(games,"directSpeed"),
        "passesPerSequence": average(games,"passesPerSequence"),
        "avgDefensiveActionX": average(games,"avgDefensiveActionX"),
        "directAttacks": average(games,"directAttacks"),
        "buildupAttacks": average(games,"buildupAttacks"),
        "sequenceTime": average(games,"sequenceTime"),
        "avgActionX": average(games,"avgActionX"),
        "xtTotal": average(games,"xtTotal"),
        "vaepTotal": average(games,"vaepTotal"),
        "vaepOffensive": average(games,"vaepOffensive"),
        "vaepDefensive": average(games,"vaepDefensive"),
        "pvTotal": average(games,"pvTotal"),
        "pvOffensive": average(games,"pvOffensive"),
        "pvDefensive": average(games,"pvDefensive"),
        "carries": average(games,"carries"),
        "carryDistance": average(games,"carryDistance"),
        "progressiveCarries": average(games,"progressiveCarries"),
        "progressiveCarryDistance": average(games,"progressiveCarryDistance"),
        "miscontrols": average(games,"miscontrols"),
        "dispossessed": average(games,"dispossessed"),
        "carriesIntoFinalThird": average(games,"carriesIntoFinalThird"),
        "carriesIntoBox": average(games,"carriesIntoBox"),
        "takeOns": average(games,"takeOns"),
        "takeOnsWon": average(games,"takeOnsWon"),
        "takeOnSuccessPct": round(100*sum(g["takeOnsWon"] for g in games if isinstance(g.get("takeOnsWon"),(int,float)) and isinstance(g.get("takeOns"),(int,float)))/sum(g["takeOns"] for g in games if isinstance(g.get("takeOnsWon"),(int,float)) and isinstance(g.get("takeOns"),(int,float)) and g["takeOns"]>0),2) if any(isinstance(g.get("takeOnsWon"),(int,float)) and isinstance(g.get("takeOns"),(int,float)) and g["takeOns"]>0 for g in games) else None,
        "sca": average(games,"sca"),
        "gca": average(games,"gca"),
        "secondAssists": average(games,"secondAssists"),
        "chancesCreated": average(games,"chancesCreated"),
        "scaDefensive": average(games,"scaDefensive"),
        "scaFoulDrawn": average(games,"scaFoulDrawn"),
        "scaPassDead": average(games,"scaPassDead"),
        "scaPassLive": average(games,"scaPassLive"),
        "scaShot": average(games,"scaShot"),
        "scaTakeOn": average(games,"scaTakeOn"),
        "xag": average(games,"xag"),
        "highTurnovers": average(games,"highTurnovers"),
        "counterpressRegains5s": average(games,"counterpressRegains5s"),
        "ballRecoveryTime": average(games,"ballRecoveryTime"),
        "opponentPasses": average(games,"opponentPasses"),
        "defensiveActions": average(games,"defensiveActions"),
        "tackles": average(games,"tackles"),
        "interceptions": average(games,"interceptions"),
        "aerials": average(games,"aerials"),
        "aerialsWon": average(games,"aerialsWon"),
        "challenges": average(games,"challenges"),
        "throughBalls": average(games,"throughBalls"),
        "switches": average(games,"switches"),
        "crosses": average(games,"crosses"),
        "assists": average(games,"assists"),
        "xgSetPlay": average(games,"xgSetPlay"),
        "xgAgainstSetPlay": average(games,"xgAgainstSetPlay"),
        "xgOpenPlay": average(games,"xgOpenPlay"),
        "corners": average(games,"corners"),
        "touchesOppBox": average(games,"touchesOppBox"),
        "ownHalfPasses": average(games,"ownHalfPasses"),
        "accurateCrosses": average(games,"accurateCrosses"),
        "playerThrows": average(games,"playerThrows"),
        "offsides": average(games,"offsides"),
        "shotsOutsideBox": average(games,"shotsOutsideBox"),
        "shotsWoodwork": average(games,"shotsWoodwork"),
        "bigChances": average(games,"bigChances"),
        "bigChancesMissed": average(games,"bigChancesMissed"),
        "shotsOffTarget": average(games,"shotsOffTarget"),
        "shotsOnTarget": average(games,"shotsOnTarget"),
        "distanceCoveredKm": average(games,"distanceCoveredKm"),
        "runningDistanceKm": average(games,"runningDistanceKm"),
        "sprintingDistanceKm": average(games,"sprintingDistanceKm"),
        "sprints": average(games,"sprints"),
        "longBallsAccuracy": average(games,"longBallsAccuracy"),
        "successfulDribbles": average(games,"successfulDribbles"),
        "duelsWon": average(games,"duelsWon"),
        "groundDuelsWon": average(games,"groundDuelsWon"),
        "fouls": average(games,"fouls"),
        "yellowCards": average(games,"yellowCards"),
        "redCards": average(games,"redCards"),
        "clearances": average(games,"clearances"),
        "blocks": average(games,"blocks"),
        "shotsInsideBoxPerGame": average(games,"shotsInsideBox"),
        "setPieceShotsPerGame": average(games,"setPieceShots"),
        "fastBreakShotsPerGame": average(games,"fastBreakShots"),
        "headerShotsPerGame": average(games,"headerShots"),
        "penaltyShotsPerGame": average(games,"penaltyShots"),
        "leftFootShotsPerGame": average(games,"leftFootShots"),
        "rightFootShotsPerGame": average(games,"rightFootShots"),
        "shotProfileMatches": sum(1 for g in games if isinstance(g.get("shotsInsideBox"),(int,float))),
        "shotsInsideBoxPct": round(100*sum(g["shotsInsideBox"] for g in games if isinstance(g.get("shotsInsideBox"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("shotsInsideBox"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("shotsInsideBox"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "setPieceShotPct": round(100*sum(g["setPieceShots"] for g in games if isinstance(g.get("setPieceShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("setPieceShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("setPieceShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "fastBreakShotPct": round(100*sum(g["fastBreakShots"] for g in games if isinstance(g.get("fastBreakShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("fastBreakShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("fastBreakShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "headerShotPct": round(100*sum(g["headerShots"] for g in games if isinstance(g.get("headerShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("headerShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("headerShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "leftFootShotPct": round(100*sum(g["leftFootShots"] for g in games if isinstance(g.get("leftFootShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("leftFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("leftFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "rightFootShotPct": round(100*sum(g["rightFootShots"] for g in games if isinstance(g.get("rightFootShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("rightFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("rightFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "form": "".join(outcome(g) for g in last5),
        "wins": sum(1 for g in last5 if outcome(g)=="V"),
        "draws": sum(1 for g in last5 if outcome(g)=="E"),
        "losses": sum(1 for g in last5 if outcome(g)=="D"),
        "home": {"matches":len(home_games),
                 "xgMatches":sum(1 for g in home_games if isinstance(g.get("xgFor"),(int,float)) and isinstance(g.get("xgAgainst"),(int,float))),
                 "xgFor":average(home_games,"xgFor"),
                 "xgAgainst":average(home_games,"xgAgainst"),
                 "xgFirstHalfFor":average(home_games,"xgFirstHalfFor"),
                 "xgFirstHalfAgainst":average(home_games,"xgFirstHalfAgainst"),
                 "firstHalfMatches":sum(1 for g in home_games if isinstance(g.get("xgFirstHalfFor"),(int,float)) and isinstance(g.get("xgFirstHalfAgainst"),(int,float))),
                 "goalsFor":average(home_games,"goalsFor"),
                 "goalsAgainst":average(home_games,"goalsAgainst")},
        "away": {"matches":len(away_games),
                 "xgMatches":sum(1 for g in away_games if isinstance(g.get("xgFor"),(int,float)) and isinstance(g.get("xgAgainst"),(int,float))),
                 "xgFor":average(away_games,"xgFor"),
                 "xgAgainst":average(away_games,"xgAgainst"),
                 "xgFirstHalfFor":average(away_games,"xgFirstHalfFor"),
                 "xgFirstHalfAgainst":average(away_games,"xgFirstHalfAgainst"),
                 "firstHalfMatches":sum(1 for g in away_games if isinstance(g.get("xgFirstHalfFor"),(int,float)) and isinstance(g.get("xgFirstHalfAgainst"),(int,float))),
                 "goalsFor":average(away_games,"goalsFor"),
                 "goalsAgainst":average(away_games,"goalsAgainst")},
        "sample": games
    }

# Momentum: valores positivos favorecem a equipa da casa e negativos a visitante.
momentum_by_team = {}
for rec in records.values():
    if str(rec.get("status","")).lower() not in ("finished","ft","full_time"):
        continue
    points = ((rec.get("details") or {}).get("momentum") or {}).get("points",[])
    if not isinstance(points,list) or not points:
        continue
    home = rec.get("home_team") or {}
    away = rec.get("away_team") or {}
    home_id, away_id = home.get("id"), away.get("id")
    if not home_id or not away_id:
        continue
    values = [float(p["value"]) for p in points if isinstance(p,dict) and isinstance(p.get("value"),(int,float))]
    total = sum(abs(v) for v in values)
    if total <= 0:
        continue
    home_share = 100*sum(max(v,0) for v in values)/total
    away_share = 100-home_share
    for tid, share in ((home_id,home_share),(away_id,away_share)):
        bucket = momentum_by_team.setdefault(tid,[])
        bucket.append(share)
for tid, values in momentum_by_team.items():
    if tid in teams:
        teams[tid]["momentumMatches"] = len(values)
        teams[tid]["momentumControlPct"] = round(sum(values)/len(values),2)

# Pass network e heatmaps: estrutura de circulação e zonas de ação, sem inferir
# automaticamente que centralização significa qualidade ou domínio.
network_by_team = {}
heatmap_by_team = {}
for rec in records.values():
    if str(rec.get("status","")).lower() not in ("finished","ft","full_time"):
        continue
    details = rec.get("details") or {}
    network_full = details.get("passNetworkFull") or {}
    network_data = network_full if network_full.get("networks") else (details.get("passNetwork") or {})
    for network in network_data.get("networks",[]) if isinstance(network_data,dict) else []:
        team = network.get("team") or {}
        tid = team.get("id")
        if not tid:
            continue
        bucket = network_by_team.setdefault(tid,{"matches":0,"fullMatches":0,"centralization":[],"hubVotes":{},"hubStrength":[]})
        bucket["matches"] += 1
        if network_full.get("networks"):
            bucket["fullMatches"] += 1
        central = network.get("centralization")
        if isinstance(central,(int,float)):
            bucket["centralization"].append(float(central))
        nodes = network.get("nodes") or []
        if nodes:
            hub = max(nodes,key=lambda node:node.get("strength") if isinstance(node.get("strength"),(int,float)) else -1)
            player = hub.get("player") or {}
            name = player.get("name")
            if name:
                bucket["hubVotes"][name] = bucket["hubVotes"].get(name,0)+1
            if isinstance(hub.get("strength"),(int,float)):
                bucket["hubStrength"].append(float(hub["strength"]))
    heatmap_data = details.get("heatmaps") or {}
    grid = heatmap_data.get("grid") or {}
    frame = grid.get("frame")
    for team_heatmap in heatmap_data.get("teams",[]) if isinstance(heatmap_data,dict) else []:
        team = team_heatmap.get("team") or {}
        tid = team.get("id")
        cells = team_heatmap.get("cells") or []
        if not tid or frame not in ("acting_ltr","home_ltr"):
            continue
        total_actions = sum(cell[2] for cell in cells if isinstance(cell,list) and len(cell)>=3 and isinstance(cell[2],(int,float)))
        if total_actions <= 0:
            continue
        side = team_heatmap.get("side")
        def in_attacking_third(cell):
            if not isinstance(cell,list) or len(cell)<3:
                return False
            x = cell[0]
            attacking_x = x if frame == "acting_ltr" or side == "home" else (15-x)
            return attacking_x >= 11
        attacking_actions = sum(cell[2] for cell in cells if in_attacking_third(cell))
        bucket = heatmap_by_team.setdefault(tid,{"matches":0,"attackingThirdPct":[]})
        bucket["matches"] += 1
        bucket["attackingThirdPct"].append(100*attacking_actions/total_actions)
for tid, bucket in network_by_team.items():
    if tid not in teams:
        continue
    hubs = bucket["hubVotes"]
    teams[tid]["passNetworkMatches"] = bucket["matches"]
    teams[tid]["passNetworkFullMatches"] = bucket["fullMatches"]
    teams[tid]["passNetworkCentralization"] = round(sum(bucket["centralization"])/len(bucket["centralization"]),3) if bucket["centralization"] else None
    teams[tid]["passNetworkHub"] = max(hubs,key=hubs.get) if hubs else None
    teams[tid]["passNetworkHubMatches"] = hubs.get(teams[tid]["passNetworkHub"],0) if hubs else 0
    teams[tid]["passNetworkHubStrength"] = round(sum(bucket["hubStrength"])/len(bucket["hubStrength"]),2) if bucket["hubStrength"] else None
for tid, bucket in heatmap_by_team.items():
    if tid not in teams:
        continue
    teams[tid]["heatmapMatches"] = bucket["matches"]
    teams[tid]["heatmapAttackingThirdPct"] = round(sum(bucket["attackingThirdPct"])/len(bucket["attackingThirdPct"]),2) if bucket["attackingThirdPct"] else None

# Perfis individuais recentes. Só agrega métricas padronizadas da API e normaliza por 90 minutos.
# Não interpreta ausência de estatística como zero nem assume titularidade.
def numeric_stat(obj, aliases):
    def as_number(value):
        if isinstance(value,(int,float)) and not isinstance(value,bool):
            return float(value)
        if isinstance(value,dict):
            for child in ("value","total","count"):
                candidate=value.get(child)
                if isinstance(candidate,(int,float)) and not isinstance(candidate,bool):
                    return float(candidate)
        return None
    if isinstance(obj,dict):
        stat_key=obj.get("key")
        if stat_key is not None and str(stat_key).lower().replace("_","").replace(" ","") in aliases:
            found=as_number(obj.get("value"))
            if found is not None:
                return found
        for key,value in obj.items():
            normalized=str(key).lower().replace("_","").replace(" ","")
            if normalized in aliases:
                found=as_number(value)
                if found is not None:
                    return found
        for value in obj.values():
            found=numeric_stat(value,aliases)
            if found is not None:
                return found
    elif isinstance(obj,list):
        for value in obj:
            found=numeric_stat(value,aliases)
            if found is not None:
                return found
    return None

player_acc = {}
player_cutoff = TODAY - datetime.timedelta(days=PLAYER_LOOKBACK_DAYS)
for rec in records.values():
    if str(rec.get("status","")).lower() not in ("finished","ft","full_time"):
        continue
    match_date = parse_dt(rec.get("time_utc"))
    if not match_date or match_date.date() < player_cutoff.date():
        continue
    details = rec.get("details") or {}
    advanced_players = details.get("advancedPlayers") or {}
    adv_rows = advanced_players.get("players", []) if isinstance(advanced_players,dict) else []
    raw_players = details.get("players") or []
    if isinstance(raw_players,dict):
        raw_players = raw_players.get("players") or []
    raw_by_id = {}
    for raw_row in raw_players if isinstance(raw_players,list) else []:
        raw_player = raw_row.get("player") or {}
        if raw_player.get("id"):
            raw_by_id[raw_player["id"]] = raw_row

    half_by_id = {}
    for half_row in unwrap_list(details.get("playerHalves") or {}, "players"):
        half_player = half_row.get("player") or {}
        half_id = half_player.get("id")
        if not half_id:
            continue
        half_team = half_row.get("team_id")
        key = str(half_id)+":"+str(half_team or "")
        half_bucket = half_by_id.setdefault(key,{})
        for period in half_row.get("periods",[]) or []:
            label = str(period.get("period") or "").lower().replace("_","").replace(" ","")
            stats = period.get("stats") or []
            if label == "firsthalf":
                half_bucket["firstHalfMinutes"] = numeric_stat(stats,{"minutes","minutesplayed"})
                half_bucket["firstHalfGoals"] = numeric_stat(stats,{"goals"})
                half_bucket["firstHalfAssists"] = numeric_stat(stats,{"assists"})
                half_bucket["firstHalfXg"] = numeric_stat(stats,{"expectedgoals","xg"})
            elif label == "secondhalf":
                half_bucket["secondHalfMinutes"] = numeric_stat(stats,{"minutes","minutesplayed"})
                half_bucket["secondHalfGoals"] = numeric_stat(stats,{"goals"})
                half_bucket["secondHalfAssists"] = numeric_stat(stats,{"assists"})
                half_bucket["secondHalfXg"] = numeric_stat(stats,{"expectedgoals","xg"})

    goals_by_id = {}
    for event in unwrap_list(details.get("events") or {}, "events"):
        event_player = event.get("player") or {}
        event_type = str(event.get("event_type") or event.get("type") or "").lower()
        if event_player.get("id") and event_type in ("goal","goal_scored") and not event.get("is_own_goal"):
            pid=event_player["id"]
            goals_by_id[pid] = goals_by_id.get(pid,0) + 1

    shots_by_id = {}
    for period in unwrap_list(details.get("shots") or {}, "periods"):
        period_name=str(period.get("period") or "").lower()
        for shot in period.get("shots", []):
            shot_player = shot.get("player") or {}
            pid = shot_player.get("id")
            if not pid:
                continue
            bucket = shots_by_id.setdefault(pid,{"xg":0.0,"shots":0,"onTarget":0,"firstHalfXg":0.0,"secondHalfXg":0.0})
            xg_value=float(shot.get("expected_goals") or 0)
            bucket["xg"] += xg_value
            bucket["shots"] += 1
            if shot.get("is_on_target") is True:
                bucket["onTarget"] += 1
            if period_name in ("firsthalf","first_half"):
                bucket["firstHalfXg"] += xg_value
            elif period_name in ("secondhalf","second_half"):
                bucket["secondHalfXg"] += xg_value

    rows_by_id = {}
    for adv_row in adv_rows if isinstance(adv_rows,list) else []:
        adv_player = adv_row.get("player") or {}
        if adv_player.get("id"):
            rows_by_id[adv_player["id"]] = adv_row
    for pid, raw_row in raw_by_id.items():
        rows_by_id.setdefault(pid,{"player":raw_row.get("player") or {},"team_id":raw_row.get("team_id")})

    for pid, row in rows_by_id.items():
        player = row.get("player") or {}
        raw = raw_by_id.get(pid) or {}
        raw_player = raw.get("player") or {}
        raw_stats = raw.get("stats") or []
        minutes = row.get("minutes_played")
        if not isinstance(minutes,(int,float)):
            minutes = numeric_stat(raw_stats,{"minutes","minutesplayed","appearancesminutes"})
        if not isinstance(minutes,(int,float)) or minutes <= 0:
            continue
        passing = row.get("passing") or {}
        carrying = row.get("carrying") or {}
        creation = row.get("creation") or {}
        defending = row.get("defending") or {}
        possession_value = row.get("possession_value") or {}
        goalkeeping = row.get("goalkeeping") or {}
        shot = shots_by_id.get(pid) or {}
        team_id = row.get("team_id") or raw.get("team_id")
        profile_key = str(pid) + ":" + str(team_id or "")
        halves = half_by_id.get(profile_key,{})
        metrics = {
            "minutes":float(minutes),
            "goals":goals_by_id.get(pid, numeric_stat(raw_stats,{"goals"}) or 0),
            "assists":numeric_stat(raw_stats,{"assists","goalassists"}) or 0,
            "xg":shot.get("xg",numeric_stat(raw_stats,{"expectedgoals","xg"})),
            "shots":shot.get("shots",numeric_stat(raw_stats,{"totalshots","shots"})),
            "shotsOnTarget":shot.get("onTarget",numeric_stat(raw_stats,{"shotsontarget","shotsontargettotal"})),
            "xag":creation.get("xag",numeric_stat(raw_stats,{"expectedassists","xa"})),
            "xgChain":creation.get("xg_chain"),
            "xgBuildup":creation.get("xg_buildup"),
            "sca":creation.get("sca"),
            "gca":creation.get("gca"),
            "keyPasses":passing.get("key_passes",numeric_stat(raw_stats,{"keypasses"})),
            "progressivePasses":passing.get("progressive_passes"),
            "progressiveCarries":carrying.get("progressive_carries"),
            "xt":possession_value.get("xt_total"),
            "vaep":possession_value.get("vaep_total"),
            "tackles":defending.get("tackles",numeric_stat(raw_stats,{"tackles"})),
            "interceptions":defending.get("interceptions",numeric_stat(raw_stats,{"interceptions"})),
            "aerialsWon":defending.get("aerials_won",numeric_stat(raw_stats,{"aerialswon"})),
            "duelsWon":defending.get("duels_won",numeric_stat(raw_stats,{"duelswon","duelwon"})),
            "claims":goalkeeping.get("claims"),
            "claimRate":goalkeeping.get("claim_rate"),
            "sweeperActions":goalkeeping.get("sweeper_actions"),
            "distributions":goalkeeping.get("distributions"),
            "launches":goalkeeping.get("launches"),
            "launchPct":goalkeeping.get("launch_pct"),
            "averagePassLength":goalkeeping.get("avg_pass_length"),
            "distributionAccuracy":goalkeeping.get("distribution_accuracy"),
            **halves
        }
        profile = player_acc.setdefault(profile_key, {
            "id":pid,"name":player.get("name") or raw_player.get("name"),
            "imageUrl":raw_player.get("image_url") or player.get("image_url"),
            "positionId":raw_player.get("position_id") or player.get("position_id"),
            "teamId":team_id,"matches":0,"minutes":0.0,
            "totals":{},"available":{},"halves":{}
        })
        profile["matches"] += 1
        profile["minutes"] += float(minutes)
        for key,value in metrics.items():
            if key == "minutes" or not isinstance(value,(int,float)) or isinstance(value,bool):
                continue
            if key.startswith(("firstHalf","secondHalf")):
                profile["halves"][key] = profile["halves"].get(key,0.0) + float(value)
            else:
                profile["totals"][key] = profile["totals"].get(key,0.0) + float(value)
                profile["available"][key] = profile["available"].get(key,0) + 1

player_profiles = {}
for profile_key, profile in player_acc.items():
    pid = profile["id"]
    minutes = profile["minutes"]
    totals = profile["totals"]
    player_profiles[profile_key] = {
        "id":pid,"name":profile["name"],"imageUrl":profile["imageUrl"],
        "positionId":profile["positionId"],"teamId":profile["teamId"],
        "matches":profile["matches"],"minutes":round(minutes),
        "averageMinutes":round(minutes/profile["matches"],1) if profile["matches"] else None,
        "statsMatches":profile["available"],
        "halves":{key:round(value,2) for key,value in profile["halves"].items()},
        "halvesPerMatch":{key:round(value/profile["matches"],2) for key,value in profile["halves"].items() if profile["matches"]},
        "per90":{key:round(value/minutes*90,3) for key,value in totals.items() if minutes>0},
        "totals":{key:round(value,2) for key,value in totals.items()}
    }

# Classificação atual por competição, calculada apenas com resultados da época corrente.
current_seasons = {
    LEAGUES[lid]: ((catalog_by_id[lid].get("seasons") or [])[-1])
    for lid in LEAGUES
}
standings = {}
for fixture in fixtures.values():
    league = fixture.get("_futlab_league")
    if fixture.get("_futlab_season") != current_seasons.get(league):
        continue
    if str(fixture.get("status", "")).lower() != "finished":
        continue
    home, away = fixture.get("home_team") or {}, fixture.get("away_team") or {}
    if not home.get("id") or not away.get("id"):
        continue
    try:
        hg, ag = int(fixture.get("score_home")), int(fixture.get("score_away"))
    except (TypeError, ValueError):
        continue
    for team in (home, away):
        key = (league, team["id"])
        standings.setdefault(key, {"teamId":team["id"],"name":team.get("name"),"league":league,
            "played":0,"wins":0,"draws":0,"losses":0,"points":0,"goalsFor":0,"goalsAgainst":0})
    h, a = standings[(league,home["id"])], standings[(league,away["id"])]
    h["played"] += 1; a["played"] += 1
    h["goalsFor"] += hg; h["goalsAgainst"] += ag
    a["goalsFor"] += ag; a["goalsAgainst"] += hg
    if hg > ag:
        h["wins"] += 1; h["points"] += 3; a["losses"] += 1
    elif hg < ag:
        a["wins"] += 1; a["points"] += 3; h["losses"] += 1
    else:
        h["draws"] += 1; a["draws"] += 1; h["points"] += 1; a["points"] += 1
tables = {}
for league in LEAGUES.values():
    rows = [v for (lg,_),v in standings.items() if lg == league]
    rows.sort(key=lambda x:(-x["points"],-(x["goalsFor"]-x["goalsAgainst"]),-x["goalsFor"],x["name"] or ""))
    for pos, row in enumerate(rows, 1):
        row["goalDifference"] = row["goalsFor"] - row["goalsAgainst"]
        row["position"] = pos
    tables[league] = rows
for dt, fixture in upcoming:
    league = fixture.get("_futlab_league")
    home_id = (fixture.get("home_team") or {}).get("id")
    away_id = (fixture.get("away_team") or {}).get("id")
    rec = records.get(fixture["id"])
    if rec is not None:
        ctx = rec.get("context") or {}
        ctx["standings"] = {
            "home": standings.get((league,home_id)),
            "away": standings.get((league,away_id)),
            "league": league,
            "season": current_seasons.get(league)
        }
        rec["context"] = ctx

# Perfil disciplinar dos árbitros, calculado apenas a partir de jogos com árbitro
# identificado e eventos disponíveis. Amostras pequenas são assinaladas no frontend.
referee_totals = {}
for rec in records.values():
    details = rec.get("details") or {}
    summary = details.get("match") or (rec.get("context") or {}).get("summary") or {}
    referee = summary.get("referee")
    referee_name = referee.get("name") if isinstance(referee, dict) else referee if isinstance(referee, str) else None
    events_data = details.get("events")
    events = unwrap_list(events_data, "events")
    if not referee_name or not events:
        continue
    bucket = referee_totals.setdefault(referee_name, {"matches":0,"yellowCards":0,"redCards":0,"penalties":0})
    bucket["matches"] += 1
    for event in events:
        kind = str(event.get("type") or event.get("event_type") or event.get("kind") or "").lower().replace("_","").replace(" ","").replace("-","")
        if kind in ("yellowcard","yellow"):
            bucket["yellowCards"] += 1
        elif kind in ("redcard","red"):
            bucket["redCards"] += 1
        elif kind in ("penalty","penaltyawarded") or (kind == "goal" and event.get("is_penalty") is True):
            bucket["penalties"] += 1
referee_profiles = {}
for name, bucket in referee_totals.items():
    n = bucket["matches"]
    referee_profiles[name] = {
        **bucket,
        "avgYellowCards": round(bucket["yellowCards"]/n,2) if n else None,
        "avgRedCards": round(bucket["redCards"]/n,2) if n else None,
        "penaltiesPerMatch": round(bucket["penalties"]/n,2) if n else None
    }
for dt, fixture in upcoming:
    rec = records.get(fixture["id"])
    if rec is None:
        continue
    ctx = rec.get("context") or {}
    meta = ctx.get("summary") or {}
    referee = meta.get("referee")
    referee_name = referee.get("name") if isinstance(referee, dict) else referee if isinstance(referee, str) else None
    ctx["refereeProfile"] = referee_profiles.get(referee_name) if referee_name else None
    rec["context"] = ctx

# Remove obsolete cached fields from integrations no longer used by FutLab.
for rec in records.values():
    ctx = rec.get("context") or {}
    ctx.pop("apiFootball", None)
    ctx.pop("weather", None)
    rec["context"] = ctx

out = {
    "source":"PitchAPI", "updatedAt":TODAY.isoformat(),
    "leagueCount":len(LEAGUES), "fixtureCount":len(fixtures),
    "standings":tables, "refereeProfiles":referee_profiles, "playerProfiles":player_profiles,
    "enrichedMatches":sum(1 for x in records.values() if (x.get("details") or {}).get("shots")),
    "teamCount":len(teams), "teams":teams, "matches":records,
    "lastRun":{"enriched":updated,"playerDetails":player_updates,"lineups":lineup_updates,"context":context_updates,"optionalErrors":errors,
               "finishedCandidates":len(finished),"upcomingCandidates":len(upcoming),"lineupLimit":MAX_LINEUPS,"enrichLimit":MAX_ENRICH,"playerEnrichLimit":MAX_PLAYER_ENRICH,"playerLookbackDays":PLAYER_LOOKBACK_DAYS}
}
atomic_json(CACHE_PATH, out)
print(json.dumps(out["lastRun"], ensure_ascii=False))
print(f"PitchAPI sincronizada: {len(records)} jogos guardados, {len(teams)} equipas com métricas xG.")
# reports a daily quota reset several hours away, keep this known-good data,
# mark the pause and let the normal workflow rebuild/publish its compact view.
def complete_cache():
    return (
        len(records) >= 500
        and len(cache.get("teams") or {}) >= 100
        and len(cache.get("playerProfiles") or {}) >= 1000
    )

def pause_for_quota(path, wait, cause=None):
    if not complete_cache():
        raise RuntimeError(
            f"PitchAPI {path}: limite diário de {wait}s e cache anterior incompleta; "
            "sincronização interrompida para evitar publicar dados incompletos."
        ) from cause
    until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(seconds=wait)
    cache["quotaPauseUntil"] = until.isoformat()
    cache["quotaPauseReason"] = "daily_quota"
    atomic_json(CACHE_PATH, cache)
    print(
        f"PitchAPI com quota diária até {until.isoformat()}; "
        f"mantida cache anterior completa ({len(records)} jogos, "
        f"{len(cache.get('teams') or {})} equipas, "
        f"{len(cache.get('playerProfiles') or {})} perfis)."
    )
    raise SystemExit(0)

pause_until = cache.get("quotaPauseUntil")
if pause_until:
    try:
        pause_dt = datetime.datetime.fromisoformat(str(pause_until).replace("Z", "+00:00"))
        if pause_dt.tzinfo is None:
            pause_dt = pause_dt.replace(tzinfo=datetime.timezone.utc)
        if TODAY < pause_dt:
            print(f"PitchAPI em pausa por quota até {pause_dt.isoformat()}; manter cache completa sem chamar a API.")
            raise SystemExit(0)
    except ValueError:
        pass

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
    if isinstance(m,dict):
        raw = m.get("time_utc") or m.get("date") or ""
    else:
        raw = m or ""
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

# Persist the canonical competition/team/date fields for every upcoming match.
# Keep canonical competition/team/date fields available to the app snapshot;
# optional context and lineup request limits must not decide match identification.
for _, fixture in upcoming:
    mid = fixture["id"]
    record = records.setdefault(mid, {})
    record.update({
        "id": mid,
        "league": fixture.get("_futlab_league"),
        "season": fixture.get("_futlab_season"),
        "time_utc": fixture.get("time_utc"),
        "home_team": fixture.get("home_team"),
        "away_team": fixture.get("away_team"),
        "status": fixture.get("status"),
    })
    record.setdefault("details", {})
    record.setdefault("context", {})

# Contexto pré-jogo: resumo oficial (árbitro/estádio) e H2H. Atualiza no máximo
# 40 jogos por execução e reutiliza dados recentes para proteger a quota da API.
context_updates = 0
for dt, m in upcoming:
    if context_updates >= MAX_CONTEXT:
        break
    mid = m["id"]
    old = records.get(mid, {})
    context = old.get("context") or {}
    fetched = context.get("fetchedAt")
    refresh = True
    if fetched:
        try:
            refresh = (TODAY - datetime.datetime.fromisoformat(fetched.replace("Z","+00:00"))).total_seconds() > 43200
        except Exception:
            refresh = True
    if not refresh:
        continue
    try:
        summary = api(f"/matches/{mid}", optional=True)
        h2h = api(f"/matches/{mid}/h2h", optional=True)
        old_context = old.get("context") or {}
        context = {**old_context, "summary": summary, "h2h": h2h, "fetchedAt": TODAY.isoformat()}
        records[mid] = {
            "id": mid, "league": m.get("_futlab_league"),
            "season": m.get("_futlab_season"), "time_utc": m.get("time_utc"),
            "home_team": m.get("home_team"), "away_team": m.get("away_team"),
            "status": m.get("status"), "score_home": None, "score_away": None,
            "details": old.get("details", {}), "context": context,
            "lastFetched": old.get("lastFetched"),
            "lineupFetched": old.get("lineupFetched")
        }
        context_updates += 1
    except Exception as exc:
        print(f"Falha contexto pré-jogo {mid}: {exc}")

# Elo por competição: ajusta a força dos adversários sem comparar ligas diferentes.
elo = {}
elo_before = {}
last_played = {}
for fixture in sorted(fixtures.values(), key=lambda m: parse_dt(m) or TODAY):
    home = fixture.get("home_team") or {}
    away = fixture.get("away_team") or {}
    hid, aid = home.get("id"), away.get("id")
    if not hid or not aid:
        continue
    league = fixture.get("_futlab_league") or "unknown"
    hk, ak = (league, hid), (league, aid)
    rh, ra = elo.get(hk, 1500.0), elo.get(ak, 1500.0)
    elo_before[fixture["id"]] = (rh, ra)
    if str(fixture.get("status", "")).lower() != "finished":
        continue
    try:
        hg, ag = int(fixture.get("score_home")), int(fixture.get("score_away"))
    except (TypeError, ValueError):
        continue
    stamp = parse_dt(fixture)
    if stamp:
        for tid in (hid, aid):
            if tid not in last_played or stamp > last_played[tid]:
                last_played[tid] = stamp
    expected_home = 1 / (1 + 10 ** ((ra - (rh + 62)) / 400))
    actual_home = 1.0 if hg > ag else 0.5 if hg == ag else 0.0
    margin = max(1.0, min(2.2, 1 + 0.18 * abs(hg - ag)))
    delta = 20 * margin * (actual_home - expected_home)
    elo[hk], elo[ak] = rh + delta, ra - delta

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
    if last and not retry and old.get("analysisVersion", 0) >= 2:
        continue
    if old.get("analysisVersion", 0) >= 2 and all(old.get("details", {}).get(k) is not None for k in ("shots","stats","advanced","match","events")):
        continue
    if updated >= MAX_ENRICH:
        break
    details = old.get("details", {})
    for key, suffix in [
        ("shots","shots"), ("stats","stats"), ("advanced","advanced"),
        ("match",""), ("events","events")
    ]:
        if details.get(key):
            continue
        try:
            endpoint = f"/matches/{mid}" if key == "match" else f"/matches/{mid}/{suffix}"
            details[key] = api(endpoint, optional=True)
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
        "context": old.get("context", {}),
        "analysisVersion": 2,
        "lastFetched": TODAY.isoformat()
    }
    updated += 1

# Player-level endpoints add minutes, goals, assists, xG/xA, duels, defensive work,
# per-half contributions, momentum, heatmaps and pass-network structure.
# They are limited to 15 recent matches per run to stay comfortably below the
# documented 15,000-request/day free allowance.
player_updates = 0
for dt, m in finished:
    if dt < TODAY - datetime.timedelta(days=PLAYER_LOOKBACK_DAYS):
        continue
    if player_updates >= MAX_PLAYER_ENRICH:
        break
    mid = m["id"]
    old = records.get(mid, {})
    details = old.get("details") or {}
    fetched = old.get("playerDetailsFetchedAt")
    if fetched:
        try:
            age = (TODAY - datetime.datetime.fromisoformat(fetched.replace("Z","+00:00"))).total_seconds()
            retry_window = 6 * 3600 if old.get("playerDetailsRetry") else 30 * 86400
            if age < retry_window:
                continue
        except Exception:
            pass
    endpoints = [
        ("players", "players"),
        ("advancedPlayers", "advanced/players"),
        ("playerHalves", "players/halves"),
        ("momentum", "momentum"),
        ("heatmaps", "heatmaps"),
        ("passNetwork", "advanced/network"),
        ("passNetworkFull", "advanced/network/full"),
    ]
    player_details_failed = False
    for key, suffix in endpoints:
        if details.get(key) is not None:
            continue
        try:
            details[key] = api(f"/matches/{mid}/{suffix}", optional=True)
        except Exception as exc:
            errors += 1
            player_details_failed = True
            print(f"Falha opcional {mid}/{suffix}: {exc}")
            details[key] = None
    records[mid] = {
        **old,
        "details": details,
        "playerDetailsFetchedAt": TODAY.isoformat(),
        "playerDetailsVersion": 1,
        "playerDetailsRetry": player_details_failed,
    }
    player_updates += 1

# Confirmed/predicted lineups for near-term fixtures; keep the API's confirmed flag.
lineup_updates = 0
for dt, m in upcoming:
    mid = m["id"]
    old = records.get(mid, {})
    last = old.get("lineupFetched")
    if last:
        try:
            if (TODAY - datetime.datetime.fromisoformat(last.replace("Z","+00:00"))).total_seconds() < 21600:
                continue
        except Exception:
            pass
    if lineup_updates >= MAX_LINEUPS:
        break
    try:
        lineup = api(f"/matches/{mid}/lineups", optional=True)
        records[mid] = {
            "id": mid, "league": m.get("_futlab_league"),
            "season": m.get("_futlab_season"), "time_utc": m.get("time_utc"),
            "home_team": m.get("home_team"), "away_team": m.get("away_team"),
            "status": m.get("status"), "score_home": None, "score_away": None,
            "details": {**old.get("details", {}), "lineups": lineup},
            "context": old.get("context", {}),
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
    shot_profiles = {home["id"]: {"insideBox":0,"setPiece":0,"fastBreak":0,"headers":0,"penalties":0,"leftFoot":0,"rightFoot":0},
                     away["id"]: {"insideBox":0,"setPiece":0,"fastBreak":0,"headers":0,"penalties":0,"leftFoot":0,"rightFoot":0}}
    has_shot_feed = bool(periods)
    for period in periods:
        for shot in period.get("shots", []):
            tid = shot.get("team_id")
            if tid not in sums:
                continue
            sums[tid]["shots"] += 1
            if shot.get("is_inside_box") is True:
                shot_profiles[tid]["insideBox"] += 1
            if shot.get("situation") in ("FromCorner","SetPiece","FreeKick","ThrowInSetPiece","Penalty"):
                shot_profiles[tid]["setPiece"] += 1
            if shot.get("situation") == "FastBreak":
                shot_profiles[tid]["fastBreak"] += 1
            if shot.get("shot_type") == "Header":
                shot_profiles[tid]["headers"] += 1
            if shot.get("shot_type") == "LeftFoot":
                shot_profiles[tid]["leftFoot"] += 1
            if shot.get("shot_type") == "RightFoot":
                shot_profiles[tid]["rightFoot"] += 1
            if shot.get("situation") == "Penalty":
                shot_profiles[tid]["penalties"] += 1
            if isinstance(shot.get("expected_goals"), (int,float)):
                sums[tid]["xg"] += shot["expected_goals"]
                sums[tid]["xg_n"] += 1
            if isinstance(shot.get("expected_goals_on_target"), (int,float)):
                sums[tid]["xgot"] += shot["expected_goals_on_target"]
                sums[tid]["xgot_n"] += 1
    stamp = rec.get("time_utc") or ""
    stats_data = (rec.get("details") or {}).get("stats") or {}
    def metric(period_name, key, side):
        for period in unwrap_list(stats_data, "periods"):
            if str(period.get("period", "")).lower() != period_name.lower():
                continue
            for group in period.get("groups", []):
                for item in group.get("items", []):
                    if item.get("key") == key:
                        return parse_metric_number(item, side)
        return None
    all_stats = {
        home["id"]: {"xg":metric("All","expected_goals","home"),
                     "npxg":metric("All","expected_goals_non_penalty","home"),
                     "xgot":metric("All","expected_goals_on_target","home"),
                     "shots":metric("All","total_shots","home")},
        away["id"]: {"xg":metric("All","expected_goals","away"),
                     "npxg":metric("All","expected_goals_non_penalty","away"),
                     "xgot":metric("All","expected_goals_on_target","away"),
                     "shots":metric("All","total_shots","away")}
    }
    first_half = {
        home["id"]: {"xg":metric("FirstHalf","expected_goals","home"),
                     "xgot":metric("FirstHalf","expected_goals_on_target","home"),
                     "shots":metric("FirstHalf","total_shots","home")},
        away["id"]: {"xg":metric("FirstHalf","expected_goals","away"),
                     "xgot":metric("FirstHalf","expected_goals_on_target","away"),
                     "shots":metric("FirstHalf","total_shots","away")}
    }
    second_half = {
        home["id"]: {"xg":metric("SecondHalf","expected_goals","home"),
                     "xgot":metric("SecondHalf","expected_goals_on_target","home"),
                     "shots":metric("SecondHalf","total_shots","home")},
        away["id"]: {"xg":metric("SecondHalf","expected_goals","away"),
                     "xgot":metric("SecondHalf","expected_goals_on_target","away"),
                     "shots":metric("SecondHalf","total_shots","away")}
    }
    advanced_data = (rec.get("details") or {}).get("advanced") or {}
    advanced_by_id = {
        (x.get("team") or {}).get("id"): x
        for x in advanced_data.get("teams", [])
        if isinstance(x, dict)
    }
    def stat_percent(period_name, key, side):
        for period in unwrap_list(stats_data, "periods"):
            if str(period.get("period", "")).lower() != period_name.lower():
                continue
            for group in period.get("groups", []):
                for item in group.get("items", []):
                    if item.get("key") == key:
                        raw = str(item.get(side, ""))
                        if "(" in raw and "%" in raw:
                            try:
                                return float(raw.split("(", 1)[1].split("%", 1)[0])
                            except (TypeError, ValueError):
                                return None
        return None
    rating_pair = elo_before.get(rec.get("id"), (None, None))
    for idx, (team, opp, gf, ga, is_home) in enumerate((
        (home,away,hg,ag,True),(away,home,ag,hg,False)
    )):
        v, o = sums[team["id"]], sums[opp["id"]]
        adv = advanced_by_id.get(team["id"], {})
        territory = adv.get("territory") or {}
        passing = adv.get("passing") or {}
        carrying = adv.get("carrying") or {}
        creation = adv.get("creation") or {}
        sca_breakdown = creation.get("sca_breakdown") or {}
        possession_value = adv.get("possession_value") or {}
        defending = adv.get("defending") or {}
        tempo = adv.get("tempo") or {}
        side = "home" if is_home else "away"
        opp_side = "away" if is_home else "home"
        team_games.setdefault(team["id"], {"name":team.get("name"),"games":[]})["games"].append({
            "date":stamp, "home":is_home, "goalsFor":gf, "goalsAgainst":ga,
            "xgFor":v["xg"] if v["xg_n"] else all_stats[team["id"]]["xg"],
            "xgAgainst":o["xg"] if o["xg_n"] else all_stats[opp["id"]]["xg"],
            "npxgFor":all_stats[team["id"]].get("npxg"),
            "npxgAgainst":all_stats[opp["id"]].get("npxg"),
            "shotsFor":v["shots"] if has_shot_feed else all_stats[team["id"]]["shots"],
            "shotsAgainst":o["shots"] if has_shot_feed else all_stats[opp["id"]]["shots"],
            "xgotFor":v["xgot"] if v["xgot_n"] else all_stats[team["id"]]["xgot"],
            "xgotAgainst":o["xgot"] if o["xgot_n"] else all_stats[opp["id"]]["xgot"],
            "xgFirstHalfFor":first_half[team["id"]]["xg"],
            "xgFirstHalfAgainst":first_half[opp["id"]]["xg"],
            "xgSecondHalfFor":second_half[team["id"]]["xg"],
            "xgSecondHalfAgainst":second_half[opp["id"]]["xg"],
            "xgotFirstHalfFor":first_half[team["id"]]["xgot"],
            "shotsFirstHalfFor":first_half[team["id"]]["shots"],
            "possession": territory.get("possession_pct") if isinstance(territory.get("possession_pct"), (int,float)) else metric("All","BallPossesion",side),
            "fieldTilt": territory.get("field_tilt"),
            "finalThirdEntries": territory.get("final_third_entries"),
            "boxEntries": territory.get("box_entries"),
            "passAccuracy": passing.get("pass_accuracy") if isinstance(passing.get("pass_accuracy"), (int,float)) else stat_percent("All","accurate_passes",side),
            "passes": passing.get("passes"),
            "passesIntoBox": passing.get("passes_into_box"),
            "progressivePasses": passing.get("progressive_passes"),
            "progressivePassDistance": passing.get("progressive_pass_distance"),
            "keyPasses": passing.get("key_passes"),
            "passesInOppHalf": metric("All","opposition_half_passes",side),
            "ppda": defending.get("ppda"),
            "directSpeed": tempo.get("direct_speed"),
            "passesPerSequence": tempo.get("passes_per_sequence"),
            "avgDefensiveActionX": defending.get("avg_defensive_action_x"),
            "directAttacks": tempo.get("direct_attacks"),
            "buildupAttacks": tempo.get("buildup_attacks"),
            "sequenceTime": tempo.get("sequence_time"),
            "avgActionX": territory.get("avg_action_x"),
            "xtTotal": possession_value.get("xt_total"),
            "vaepTotal": possession_value.get("vaep_total"),
            "vaepOffensive": possession_value.get("vaep_offensive"),
            "vaepDefensive": possession_value.get("vaep_defensive"),
            "pvTotal": possession_value.get("pv_total"),
            "pvOffensive": possession_value.get("pv_offensive"),
            "pvDefensive": possession_value.get("pv_defensive"),
            "carries": carrying.get("carries"),
            "carryDistance": carrying.get("carry_distance"),
            "progressiveCarries": carrying.get("progressive_carries"),
            "progressiveCarryDistance": carrying.get("progressive_carry_distance"),
            "miscontrols": carrying.get("miscontrols"),
            "dispossessed": carrying.get("dispossessed"),
            "carriesIntoFinalThird": carrying.get("carries_into_final_third"),
            "carriesIntoBox": carrying.get("carries_into_box"),
            "takeOns": carrying.get("take_ons"),
            "takeOnsWon": carrying.get("take_ons_won"),
            "sca": creation.get("sca"),
            "gca": creation.get("gca"),
            "secondAssists": creation.get("second_assists"),
            "chancesCreated": creation.get("chances_created"),
            "scaDefensive": sca_breakdown.get("defensive"),
            "scaFoulDrawn": sca_breakdown.get("foul_drawn"),
            "scaPassDead": sca_breakdown.get("pass_dead"),
            "scaPassLive": sca_breakdown.get("pass_live"),
            "scaShot": sca_breakdown.get("shot"),
            "scaTakeOn": sca_breakdown.get("take_on"),
            "xag": creation.get("xag"),
            "highTurnovers": defending.get("high_turnovers"),
            "counterpressRegains5s": defending.get("counterpress_regains_5s"),
            "ballRecoveryTime": defending.get("ball_recovery_time"),
            "opponentPasses": defending.get("opponent_passes"),
            "defensiveActions": defending.get("defensive_actions"),
            "tackles": defending.get("tackles"),
            "interceptions": defending.get("interceptions"),
            "aerials": defending.get("aerials"),
            "aerialsWon": defending.get("aerials_won"),
            "challenges": defending.get("challenges"),
            "throughBalls": passing.get("through_balls"),
            "switches": passing.get("switches"),
            "crosses": passing.get("crosses"),
            "assists": passing.get("assists"),
            "xgSetPlay": metric("All","expected_goals_set_play",side),
            "xgAgainstSetPlay": metric("All","expected_goals_set_play",opp_side),
            "xgOpenPlay": metric("All","expected_goals_open_play",side),
            "corners": metric("All","corners",side),
            "touchesOppBox": metric("All","touches_opp_box",side),
            "ownHalfPasses": metric("All","own_half_passes",side),
            "accurateCrosses": metric("All","accurate_crosses",side),
            "playerThrows": metric("All","player_throws",side),
            "offsides": metric("All","Offsides",side),
            "shotsOutsideBox": metric("All","shots_outside_box",side),
            "shotsWoodwork": metric("All","shots_woodwork",side),
            "bigChances": metric("All","big_chance",side),
            "bigChancesMissed": metric("All","big_chance_missed_title",side),
            "shotsOffTarget": metric("All","ShotsOffTarget",side),
            "shotsOnTarget": metric("All","ShotsOnTarget",side),
            "distanceCoveredKm": (metric("All","physical_metrics_distance_covered",side)/1000) if metric("All","physical_metrics_distance_covered",side) is not None else None,
            "runningDistanceKm": (metric("All","physical_metrics_running",side)/1000) if metric("All","physical_metrics_running",side) is not None else None,
            "sprintingDistanceKm": (metric("All","physical_metrics_sprinting",side)/1000) if metric("All","physical_metrics_sprinting",side) is not None else None,
            "sprints": metric("All","physical_metrics_number_of_sprints",side),
            "longBallsAccuracy": stat_percent("All","long_balls_accurate",side),
            "successfulDribbles": metric("All","dribbles_succeeded",side),
            "duelsWon": metric("All","duel_won",side),
            "groundDuelsWon": metric("All","ground_duels_won",side),
            "fouls": metric("All","fouls",side),
            "yellowCards": metric("All","yellow_cards",side),
            "redCards": metric("All","red_cards",side),
            "clearances": metric("All","clearances",side),
            "blocks": metric("All","shot_blocks",side),
            "keeperSaves": metric("All","keeper_saves",side),
            "shotsOnTargetAgainst": metric("All","ShotsOnTarget",opp_side),
            "shotsOnTargetFor": metric("All","ShotsOnTarget",side),
            "totalShots": metric("All","total_shots",side),
            "shotsInsideBox": shot_profiles[team["id"]]["insideBox"] if has_shot_feed else None,
            "setPieceShots": shot_profiles[team["id"]]["setPiece"] if has_shot_feed else None,
            "fastBreakShots": shot_profiles[team["id"]]["fastBreak"] if has_shot_feed else None,
            "headerShots": shot_profiles[team["id"]]["headers"] if has_shot_feed else None,
            "penaltyShots": shot_profiles[team["id"]]["penalties"] if has_shot_feed else None,
            "leftFootShots": shot_profiles[team["id"]]["leftFoot"] if has_shot_feed else None,
            "rightFootShots": shot_profiles[team["id"]]["rightFoot"] if has_shot_feed else None,
            "opponent":opp.get("name"),
            "opponentElo":rating_pair[1-idx],
            "eloBefore":rating_pair[idx],
            "league":rec.get("league")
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
    def weighted_average(items, key):
        vals = [(g.get(key), i + 1) for i, g in enumerate(items)]
        vals = [(v, w) for v, w in vals if isinstance(v, (int,float))]
        return round(sum(v*w for v,w in vals)/sum(w for _,w in vals), 2) if vals else None
    recent5 = games[-5:]
    form_points = {"V":3,"E":1,"D":0}
    weighted_form = [(form_points[outcome(g)], i+1) for i,g in enumerate(recent5) if g["goalsFor"] is not None and g["goalsAgainst"] is not None]
    weighted_form_score = round(sum(v*w for v,w in weighted_form)/sum(w for _,w in weighted_form),2) if weighted_form else None
    recent_cutoff = TODAY - datetime.timedelta(days=14)
    games_last_14 = 0
    for fixture in fixtures.values():
        if str(fixture.get("status", "")).lower() != "finished":
            continue
        stamp = parse_dt(fixture)
        ids = ((fixture.get("home_team") or {}).get("id"), (fixture.get("away_team") or {}).get("id"))
        if stamp and stamp >= recent_cutoff and tid in ids:
            games_last_14 += 1
    home_games = [g for g in games if g["home"]]
    away_games = [g for g in games if not g["home"]]
    last5 = valid[-5:]
    teams[tid] = {
        "name": obj.get("name"), "matches": len(games),
        "xgMatches": sum(1 for g in games if isinstance(g.get("xgFor"),(int,float)) and isinstance(g.get("xgAgainst"),(int,float))),
        "xgFor": average(games,"xgFor"), "xgAgainst": average(games,"xgAgainst"),
        "npxgFor": average(games,"npxgFor"), "npxgAgainst": average(games,"npxgAgainst"),
        "npxgForRecent": weighted_average(recent5,"npxgFor"),
        "npxgAgainstRecent": weighted_average(recent5,"npxgAgainst"),
        "shotsFor": average(games,"shotsFor"), "shotsAgainst": average(games,"shotsAgainst"),
        "xgotFor": average(games,"xgotFor"), "xgotAgainst": average(games,"xgotAgainst"),
        "xgFirstHalfFor": average(games,"xgFirstHalfFor"),
        "xgFirstHalfAgainst": average(games,"xgFirstHalfAgainst"),
        "firstHalfMatches": sum(1 for g in games if isinstance(g.get("xgFirstHalfFor"),(int,float)) and isinstance(g.get("xgFirstHalfAgainst"),(int,float))),
        "xgotFirstHalfFor": average(games,"xgotFirstHalfFor"),
        "shotsFirstHalfFor": average(games,"shotsFirstHalfFor"),
        "elo": round(elo.get((games[-1].get("league"), tid), 1500.0), 1),
        "opponentStrength": round(average(games,"opponentElo") or 1500.0, 1),
        "lastPlayed": last_played.get(tid).isoformat() if tid in last_played else None,
        "goalsFor": average(valid,"goalsFor"), "goalsAgainst": average(valid,"goalsAgainst"),
        "xgForRecent": weighted_average(recent5,"xgFor"),
        "xgAgainstRecent": weighted_average(recent5,"xgAgainst"),
        "goalsForRecent": weighted_average(recent5,"goalsFor"),
        "goalsAgainstRecent": weighted_average(recent5,"goalsAgainst"),
        "formPointsWeighted": weighted_form_score,
        "gamesLast14Days": games_last_14,
        "conversionRate": round(100*sum(g["goalsFor"] for g in valid if isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0)/sum(g["totalShots"] for g in valid if isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in valid) else None,
        "savePct": round(100*sum(g["keeperSaves"] for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"])/sum(g["shotsOnTargetAgainst"] for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"]),2) if sum(1 for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"])>=3 else None,
        "saveMatches": sum(1 for g in valid if isinstance(g.get("keeperSaves"),(int,float)) and isinstance(g.get("shotsOnTargetAgainst"),(int,float)) and g["shotsOnTargetAgainst"]>0 and isinstance(g.get("goalsAgainst"),(int,float)) and g["keeperSaves"]+g["goalsAgainst"]<=g["shotsOnTargetAgainst"]),
        "possession": average(games,"possession"),
        "fieldTilt": average(games,"fieldTilt"),
        "finalThirdEntries": average(games,"finalThirdEntries"),
        "boxEntries": average(games,"boxEntries"),
        "passAccuracy": average(games,"passAccuracy"),
        "passes": average(games,"passes"),
        "passesIntoBox": average(games,"passesIntoBox"),
        "progressivePassDistance": average(games,"progressivePassDistance"),
        "progressivePasses": average(games,"progressivePasses"),
        "keyPasses": average(games,"keyPasses"),
        "passesInOppHalf": average(games,"passesInOppHalf"),
        "ppda": average(games,"ppda"),
        "directSpeed": average(games,"directSpeed"),
        "passesPerSequence": average(games,"passesPerSequence"),
        "avgDefensiveActionX": average(games,"avgDefensiveActionX"),
        "directAttacks": average(games,"directAttacks"),
        "buildupAttacks": average(games,"buildupAttacks"),
        "sequenceTime": average(games,"sequenceTime"),
        "avgActionX": average(games,"avgActionX"),
        "xtTotal": average(games,"xtTotal"),
        "vaepTotal": average(games,"vaepTotal"),
        "vaepOffensive": average(games,"vaepOffensive"),
        "vaepDefensive": average(games,"vaepDefensive"),
        "pvTotal": average(games,"pvTotal"),
        "pvOffensive": average(games,"pvOffensive"),
        "pvDefensive": average(games,"pvDefensive"),
        "carries": average(games,"carries"),
        "carryDistance": average(games,"carryDistance"),
        "progressiveCarries": average(games,"progressiveCarries"),
        "progressiveCarryDistance": average(games,"progressiveCarryDistance"),
        "miscontrols": average(games,"miscontrols"),
        "dispossessed": average(games,"dispossessed"),
        "carriesIntoFinalThird": average(games,"carriesIntoFinalThird"),
        "carriesIntoBox": average(games,"carriesIntoBox"),
        "takeOns": average(games,"takeOns"),
        "takeOnsWon": average(games,"takeOnsWon"),
        "takeOnSuccessPct": round(100*sum(g["takeOnsWon"] for g in games if isinstance(g.get("takeOnsWon"),(int,float)) and isinstance(g.get("takeOns"),(int,float)))/sum(g["takeOns"] for g in games if isinstance(g.get("takeOnsWon"),(int,float)) and isinstance(g.get("takeOns"),(int,float)) and g["takeOns"]>0),2) if any(isinstance(g.get("takeOnsWon"),(int,float)) and isinstance(g.get("takeOns"),(int,float)) and g["takeOns"]>0 for g in games) else None,
        "sca": average(games,"sca"),
        "gca": average(games,"gca"),
        "secondAssists": average(games,"secondAssists"),
        "chancesCreated": average(games,"chancesCreated"),
        "scaDefensive": average(games,"scaDefensive"),
        "scaFoulDrawn": average(games,"scaFoulDrawn"),
        "scaPassDead": average(games,"scaPassDead"),
        "scaPassLive": average(games,"scaPassLive"),
        "scaShot": average(games,"scaShot"),
        "scaTakeOn": average(games,"scaTakeOn"),
        "xag": average(games,"xag"),
        "highTurnovers": average(games,"highTurnovers"),
        "counterpressRegains5s": average(games,"counterpressRegains5s"),
        "ballRecoveryTime": average(games,"ballRecoveryTime"),
        "opponentPasses": average(games,"opponentPasses"),
        "defensiveActions": average(games,"defensiveActions"),
        "tackles": average(games,"tackles"),
        "interceptions": average(games,"interceptions"),
        "aerials": average(games,"aerials"),
        "aerialsWon": average(games,"aerialsWon"),
        "challenges": average(games,"challenges"),
        "throughBalls": average(games,"throughBalls"),
        "switches": average(games,"switches"),
        "crosses": average(games,"crosses"),
        "assists": average(games,"assists"),
        "xgSetPlay": average(games,"xgSetPlay"),
        "xgAgainstSetPlay": average(games,"xgAgainstSetPlay"),
        "xgOpenPlay": average(games,"xgOpenPlay"),
        "corners": average(games,"corners"),
        "touchesOppBox": average(games,"touchesOppBox"),
        "ownHalfPasses": average(games,"ownHalfPasses"),
        "accurateCrosses": average(games,"accurateCrosses"),
        "playerThrows": average(games,"playerThrows"),
        "offsides": average(games,"offsides"),
        "shotsOutsideBox": average(games,"shotsOutsideBox"),
        "shotsWoodwork": average(games,"shotsWoodwork"),
        "bigChances": average(games,"bigChances"),
        "bigChancesMissed": average(games,"bigChancesMissed"),
        "shotsOffTarget": average(games,"shotsOffTarget"),
        "shotsOnTarget": average(games,"shotsOnTarget"),
        "distanceCoveredKm": average(games,"distanceCoveredKm"),
        "runningDistanceKm": average(games,"runningDistanceKm"),
        "sprintingDistanceKm": average(games,"sprintingDistanceKm"),
        "sprints": average(games,"sprints"),
        "longBallsAccuracy": average(games,"longBallsAccuracy"),
        "successfulDribbles": average(games,"successfulDribbles"),
        "duelsWon": average(games,"duelsWon"),
        "groundDuelsWon": average(games,"groundDuelsWon"),
        "fouls": average(games,"fouls"),
        "yellowCards": average(games,"yellowCards"),
        "redCards": average(games,"redCards"),
        "clearances": average(games,"clearances"),
        "blocks": average(games,"blocks"),
        "shotsInsideBoxPerGame": average(games,"shotsInsideBox"),
        "setPieceShotsPerGame": average(games,"setPieceShots"),
        "fastBreakShotsPerGame": average(games,"fastBreakShots"),
        "headerShotsPerGame": average(games,"headerShots"),
        "penaltyShotsPerGame": average(games,"penaltyShots"),
        "leftFootShotsPerGame": average(games,"leftFootShots"),
        "rightFootShotsPerGame": average(games,"rightFootShots"),
        "shotProfileMatches": sum(1 for g in games if isinstance(g.get("shotsInsideBox"),(int,float))),
        "shotsInsideBoxPct": round(100*sum(g["shotsInsideBox"] for g in games if isinstance(g.get("shotsInsideBox"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("shotsInsideBox"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("shotsInsideBox"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "setPieceShotPct": round(100*sum(g["setPieceShots"] for g in games if isinstance(g.get("setPieceShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("setPieceShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("setPieceShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "fastBreakShotPct": round(100*sum(g["fastBreakShots"] for g in games if isinstance(g.get("fastBreakShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("fastBreakShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("fastBreakShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "headerShotPct": round(100*sum(g["headerShots"] for g in games if isinstance(g.get("headerShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("headerShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("headerShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "leftFootShotPct": round(100*sum(g["leftFootShots"] for g in games if isinstance(g.get("leftFootShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("leftFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("leftFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "rightFootShotPct": round(100*sum(g["rightFootShots"] for g in games if isinstance(g.get("rightFootShots"),(int,float)))/sum(g["totalShots"] for g in games if isinstance(g.get("rightFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0),2) if any(isinstance(g.get("rightFootShots"),(int,float)) and isinstance(g.get("totalShots"),(int,float)) and g["totalShots"]>0 for g in games) else None,
        "form": "".join(outcome(g) for g in last5),
        "wins": sum(1 for g in last5 if outcome(g)=="V"),
        "draws": sum(1 for g in last5 if outcome(g)=="E"),
        "losses": sum(1 for g in last5 if outcome(g)=="D"),
        "home": {"matches":len(home_games),
                 "xgMatches":sum(1 for g in home_games if isinstance(g.get("xgFor"),(int,float)) and isinstance(g.get("xgAgainst"),(int,float))),
                 "xgFor":average(home_games,"xgFor"),
                 "xgAgainst":average(home_games,"xgAgainst"),
                 "xgFirstHalfFor":average(home_games,"xgFirstHalfFor"),
                 "xgFirstHalfAgainst":average(home_games,"xgFirstHalfAgainst"),
                 "firstHalfMatches":sum(1 for g in home_games if isinstance(g.get("xgFirstHalfFor"),(int,float)) and isinstance(g.get("xgFirstHalfAgainst"),(int,float))),
                 "goalsFor":average(home_games,"goalsFor"),
                 "goalsAgainst":average(home_games,"goalsAgainst")},
        "away": {"matches":len(away_games),
                 "xgMatches":sum(1 for g in away_games if isinstance(g.get("xgFor"),(int,float)) and isinstance(g.get("xgAgainst"),(int,float))),
                 "xgFor":average(away_games,"xgFor"),
                 "xgAgainst":average(away_games,"xgAgainst"),
                 "xgFirstHalfFor":average(away_games,"xgFirstHalfFor"),
                 "xgFirstHalfAgainst":average(away_games,"xgFirstHalfAgainst"),
                 "firstHalfMatches":sum(1 for g in away_games if isinstance(g.get("xgFirstHalfFor"),(int,float)) and isinstance(g.get("xgFirstHalfAgainst"),(int,float))),
                 "goalsFor":average(away_games,"goalsFor"),
                 "goalsAgainst":average(away_games,"goalsAgainst")},
        "sample": games
    }

# Momentum: valores positivos favorecem a equipa da casa e negativos a visitante.
momentum_by_team = {}
for rec in records.values():
    if str(rec.get("status","")).lower() not in ("finished","ft","full_time"):
        continue
    points = ((rec.get("details") or {}).get("momentum") or {}).get("points",[])
    if not isinstance(points,list) or not points:
        continue
    home = rec.get("home_team") or {}
    away = rec.get("away_team") or {}
    home_id, away_id = home.get("id"), away.get("id")
    if not home_id or not away_id:
        continue
    values = [float(p["value"]) for p in points if isinstance(p,dict) and isinstance(p.get("value"),(int,float))]
    total = sum(abs(v) for v in values)
    if total <= 0:
        continue
    home_share = 100*sum(max(v,0) for v in values)/total
    away_share = 100-home_share
    for tid, share in ((home_id,home_share),(away_id,away_share)):
        bucket = momentum_by_team.setdefault(tid,[])
        bucket.append(share)
for tid, values in momentum_by_team.items():
    if tid in teams:
        teams[tid]["momentumMatches"] = len(values)
        teams[tid]["momentumControlPct"] = round(sum(values)/len(values),2)

# Pass network e heatmaps: estrutura de circulação e zonas de ação, sem inferir
# automaticamente que centralização significa qualidade ou domínio.
network_by_team = {}
heatmap_by_team = {}
for rec in records.values():
    if str(rec.get("status","")).lower() not in ("finished","ft","full_time"):
        continue
    details = rec.get("details") or {}
    network_full = details.get("passNetworkFull") or {}
    network_data = network_full if network_full.get("networks") else (details.get("passNetwork") or {})
    for network in network_data.get("networks",[]) if isinstance(network_data,dict) else []:
        team = network.get("team") or {}
        tid = team.get("id")
        if not tid:
            continue
        bucket = network_by_team.setdefault(tid,{"matches":0,"fullMatches":0,"centralization":[],"hubVotes":{},"hubStrength":[]})
        bucket["matches"] += 1
        if network_full.get("networks"):
            bucket["fullMatches"] += 1
        central = network.get("centralization")
        if isinstance(central,(int,float)):
            bucket["centralization"].append(float(central))
        nodes = network.get("nodes") or []
        if nodes:
            hub = max(nodes,key=lambda node:node.get("strength") if isinstance(node.get("strength"),(int,float)) else -1)
            player = hub.get("player") or {}
            name = player.get("name")
            if name:
                bucket["hubVotes"][name] = bucket["hubVotes"].get(name,0)+1
            if isinstance(hub.get("strength"),(int,float)):
                bucket["hubStrength"].append(float(hub["strength"]))
    heatmap_data = details.get("heatmaps") or {}
    grid = heatmap_data.get("grid") or {}
    frame = grid.get("frame")
    for team_heatmap in heatmap_data.get("teams",[]) if isinstance(heatmap_data,dict) else []:
        team = team_heatmap.get("team") or {}
        tid = team.get("id")
        cells = team_heatmap.get("cells") or []
        if not tid or frame not in ("acting_ltr","home_ltr"):
            continue
        total_actions = sum(cell[2] for cell in cells if isinstance(cell,list) and len(cell)>=3 and isinstance(cell[2],(int,float)))
        if total_actions <= 0:
            continue
        side = team_heatmap.get("side")
        def in_attacking_third(cell):
            if not isinstance(cell,list) or len(cell)<3:
                return False
            x = cell[0]
            attacking_x = x if frame == "acting_ltr" or side == "home" else (15-x)
            return attacking_x >= 11
        attacking_actions = sum(cell[2] for cell in cells if in_attacking_third(cell))
        bucket = heatmap_by_team.setdefault(tid,{"matches":0,"attackingThirdPct":[]})
        bucket["matches"] += 1
        bucket["attackingThirdPct"].append(100*attacking_actions/total_actions)
for tid, bucket in network_by_team.items():
    if tid not in teams:
        continue
    hubs = bucket["hubVotes"]
    teams[tid]["passNetworkMatches"] = bucket["matches"]
    teams[tid]["passNetworkFullMatches"] = bucket["fullMatches"]
    teams[tid]["passNetworkCentralization"] = round(sum(bucket["centralization"])/len(bucket["centralization"]),3) if bucket["centralization"] else None
    teams[tid]["passNetworkHub"] = max(hubs,key=hubs.get) if hubs else None
    teams[tid]["passNetworkHubMatches"] = hubs.get(teams[tid]["passNetworkHub"],0) if hubs else 0
    teams[tid]["passNetworkHubStrength"] = round(sum(bucket["hubStrength"])/len(bucket["hubStrength"]),2) if bucket["hubStrength"] else None
for tid, bucket in heatmap_by_team.items():
    if tid not in teams:
        continue
    teams[tid]["heatmapMatches"] = bucket["matches"]
    teams[tid]["heatmapAttackingThirdPct"] = round(sum(bucket["attackingThirdPct"])/len(bucket["attackingThirdPct"]),2) if bucket["attackingThirdPct"] else None

# Perfis individuais recentes. Só agrega métricas padronizadas da API e normaliza por 90 minutos.
# Não interpreta ausência de estatística como zero nem assume titularidade.
def numeric_stat(obj, aliases):
    def as_number(value):
        if isinstance(value,(int,float)) and not isinstance(value,bool):
            return float(value)
        if isinstance(value,dict):
            for child in ("value","total","count"):
                candidate=value.get(child)
                if isinstance(candidate,(int,float)) and not isinstance(candidate,bool):
                    return float(candidate)
        return None
    if isinstance(obj,dict):
        stat_key=obj.get("key")
        if stat_key is not None and str(stat_key).lower().replace("_","").replace(" ","") in aliases:
            found=as_number(obj.get("value"))
            if found is not None:
                return found
        for key,value in obj.items():
            normalized=str(key).lower().replace("_","").replace(" ","")
            if normalized in aliases:
                found=as_number(value)
                if found is not None:
                    return found
        for value in obj.values():
            found=numeric_stat(value,aliases)
            if found is not None:
                return found
    elif isinstance(obj,list):
        for value in obj:
            found=numeric_stat(value,aliases)
            if found is not None:
                return found
    return None

player_acc = {}
player_cutoff = TODAY - datetime.timedelta(days=PLAYER_LOOKBACK_DAYS)
for rec in records.values():
    if str(rec.get("status","")).lower() not in ("finished","ft","full_time"):
        continue
    match_date = parse_dt(rec.get("time_utc"))
    if not match_date or match_date.date() < player_cutoff.date():
        continue
    details = rec.get("details") or {}
    advanced_players = details.get("advancedPlayers") or {}
    adv_rows = advanced_players.get("players", []) if isinstance(advanced_players,dict) else []
    raw_players = details.get("players") or []
    if isinstance(raw_players,dict):
        raw_players = raw_players.get("players") or []
    raw_by_id = {}
    for raw_row in raw_players if isinstance(raw_players,list) else []:
        raw_player = raw_row.get("player") or {}
        if raw_player.get("id"):
            raw_by_id[raw_player["id"]] = raw_row

    half_by_id = {}
    for half_row in unwrap_list(details.get("playerHalves") or {}, "players"):
        half_player = half_row.get("player") or {}
        half_id = half_player.get("id")
        if not half_id:
            continue
        half_team = half_row.get("team_id")
        key = str(half_id)+":"+str(half_team or "")
        half_bucket = half_by_id.setdefault(key,{})
        for period in half_row.get("periods",[]) or []:
            label = str(period.get("period") or "").lower().replace("_","").replace(" ","")
            stats = period.get("stats") or []
            if label == "firsthalf":
                half_bucket["firstHalfMinutes"] = numeric_stat(stats,{"minutes","minutesplayed"})
                half_bucket["firstHalfGoals"] = numeric_stat(stats,{"goals"})
                half_bucket["firstHalfAssists"] = numeric_stat(stats,{"assists"})
                half_bucket["firstHalfXg"] = numeric_stat(stats,{"expectedgoals","xg"})
            elif label == "secondhalf":
                half_bucket["secondHalfMinutes"] = numeric_stat(stats,{"minutes","minutesplayed"})
                half_bucket["secondHalfGoals"] = numeric_stat(stats,{"goals"})
                half_bucket["secondHalfAssists"] = numeric_stat(stats,{"assists"})
                half_bucket["secondHalfXg"] = numeric_stat(stats,{"expectedgoals","xg"})

    goals_by_id = {}
    for event in unwrap_list(details.get("events") or {}, "events"):
        event_player = event.get("player") or {}
        event_type = str(event.get("event_type") or event.get("type") or "").lower()
        if event_player.get("id") and event_type in ("goal","goal_scored") and not event.get("is_own_goal"):
            pid=event_player["id"]
            goals_by_id[pid] = goals_by_id.get(pid,0) + 1

    shots_by_id = {}
    for period in unwrap_list(details.get("shots") or {}, "periods"):
        period_name=str(period.get("period") or "").lower()
        for shot in period.get("shots", []):
            shot_player = shot.get("player") or {}
            pid = shot_player.get("id")
            if not pid:
                continue
            bucket = shots_by_id.setdefault(pid,{"xg":0.0,"shots":0,"onTarget":0,"firstHalfXg":0.0,"secondHalfXg":0.0})
            xg_value=float(shot.get("expected_goals") or 0)
            bucket["xg"] += xg_value
            bucket["shots"] += 1
            if shot.get("is_on_target") is True:
                bucket["onTarget"] += 1
            if period_name in ("firsthalf","first_half"):
                bucket["firstHalfXg"] += xg_value
            elif period_name in ("secondhalf","second_half"):
                bucket["secondHalfXg"] += xg_value

    rows_by_id = {}
    for adv_row in adv_rows if isinstance(adv_rows,list) else []:
        adv_player = adv_row.get("player") or {}
        if adv_player.get("id"):
            rows_by_id[adv_player["id"]] = adv_row
    for pid, raw_row in raw_by_id.items():
        rows_by_id.setdefault(pid,{"player":raw_row.get("player") or {},"team_id":raw_row.get("team_id")})

    for pid, row in rows_by_id.items():
        player = row.get("player") or {}
        raw = raw_by_id.get(pid) or {}
        raw_player = raw.get("player") or {}
        raw_stats = raw.get("stats") or []
        minutes = row.get("minutes_played")
        if not isinstance(minutes,(int,float)):
            minutes = numeric_stat(raw_stats,{"minutes","minutesplayed","appearancesminutes"})
        if not isinstance(minutes,(int,float)) or minutes <= 0:
            continue
        passing = row.get("passing") or {}
        carrying = row.get("carrying") or {}
        creation = row.get("creation") or {}
        defending = row.get("defending") or {}
        possession_value = row.get("possession_value") or {}
        goalkeeping = row.get("goalkeeping") or {}
        shot = shots_by_id.get(pid) or {}
        team_id = row.get("team_id") or raw.get("team_id")
        profile_key = str(pid) + ":" + str(team_id or "")
        halves = half_by_id.get(profile_key,{})
        metrics = {
            "minutes":float(minutes),
            "goals":goals_by_id.get(pid, numeric_stat(raw_stats,{"goals"}) or 0),
            "assists":numeric_stat(raw_stats,{"assists","goalassists"}) or 0,
            "xg":shot.get("xg",numeric_stat(raw_stats,{"expectedgoals","xg"})),
            "shots":shot.get("shots",numeric_stat(raw_stats,{"totalshots","shots"})),
            "shotsOnTarget":shot.get("onTarget",numeric_stat(raw_stats,{"shotsontarget","shotsontargettotal"})),
            "xag":creation.get("xag",numeric_stat(raw_stats,{"expectedassists","xa"})),
            "xgChain":creation.get("xg_chain"),
            "xgBuildup":creation.get("xg_buildup"),
            "sca":creation.get("sca"),
            "gca":creation.get("gca"),
            "keyPasses":passing.get("key_passes",numeric_stat(raw_stats,{"keypasses"})),
            "progressivePasses":passing.get("progressive_passes"),
            "progressiveCarries":carrying.get("progressive_carries"),
            "xt":possession_value.get("xt_total"),
            "vaep":possession_value.get("vaep_total"),
            "tackles":defending.get("tackles",numeric_stat(raw_stats,{"tackles"})),
            "interceptions":defending.get("interceptions",numeric_stat(raw_stats,{"interceptions"})),
            "aerialsWon":defending.get("aerials_won",numeric_stat(raw_stats,{"aerialswon"})),
            "duelsWon":defending.get("duels_won",numeric_stat(raw_stats,{"duelswon","duelwon"})),
            "claims":goalkeeping.get("claims"),
            "claimRate":goalkeeping.get("claim_rate"),
            "sweeperActions":goalkeeping.get("sweeper_actions"),
            "distributions":goalkeeping.get("distributions"),
            "launches":goalkeeping.get("launches"),
            "launchPct":goalkeeping.get("launch_pct"),
            "averagePassLength":goalkeeping.get("avg_pass_length"),
            "distributionAccuracy":goalkeeping.get("distribution_accuracy"),
            **halves
        }
        profile = player_acc.setdefault(profile_key, {
            "id":pid,"name":player.get("name") or raw_player.get("name"),
            "imageUrl":raw_player.get("image_url") or player.get("image_url"),
            "positionId":raw_player.get("position_id") or player.get("position_id"),
            "teamId":team_id,"matches":0,"minutes":0.0,
            "totals":{},"available":{},"halves":{}
        })
        profile["matches"] += 1
        profile["minutes"] += float(minutes)
        for key,value in metrics.items():
            if key == "minutes" or not isinstance(value,(int,float)) or isinstance(value,bool):
                continue
            if key.startswith(("firstHalf","secondHalf")):
                profile["halves"][key] = profile["halves"].get(key,0.0) + float(value)
            else:
                profile["totals"][key] = profile["totals"].get(key,0.0) + float(value)
                profile["available"][key] = profile["available"].get(key,0) + 1

player_profiles = {}
for profile_key, profile in player_acc.items():
    pid = profile["id"]
    minutes = profile["minutes"]
    totals = profile["totals"]
    player_profiles[profile_key] = {
        "id":pid,"name":profile["name"],"imageUrl":profile["imageUrl"],
        "positionId":profile["positionId"],"teamId":profile["teamId"],
        "matches":profile["matches"],"minutes":round(minutes),
        "averageMinutes":round(minutes/profile["matches"],1) if profile["matches"] else None,
        "statsMatches":profile["available"],
        "halves":{key:round(value,2) for key,value in profile["halves"].items()},
        "halvesPerMatch":{key:round(value/profile["matches"],2) for key,value in profile["halves"].items() if profile["matches"]},
        "per90":{key:round(value/minutes*90,3) for key,value in totals.items() if minutes>0},
        "totals":{key:round(value,2) for key,value in totals.items()}
    }

# Classificação atual por competição, calculada apenas com resultados da época corrente.
current_seasons = {
    LEAGUES[lid]: ((catalog_by_id[lid].get("seasons") or [])[-1])
    for lid in LEAGUES
}
standings = {}
for fixture in fixtures.values():
    league = fixture.get("_futlab_league")
    if fixture.get("_futlab_season") != current_seasons.get(league):
        continue
    if str(fixture.get("status", "")).lower() != "finished":
        continue
    home, away = fixture.get("home_team") or {}, fixture.get("away_team") or {}
    if not home.get("id") or not away.get("id"):
        continue
    try:
        hg, ag = int(fixture.get("score_home")), int(fixture.get("score_away"))
    except (TypeError, ValueError):
        continue
    for team in (home, away):
        key = (league, team["id"])
        standings.setdefault(key, {"teamId":team["id"],"name":team.get("name"),"league":league,
            "played":0,"wins":0,"draws":0,"losses":0,"points":0,"goalsFor":0,"goalsAgainst":0})
    h, a = standings[(league,home["id"])], standings[(league,away["id"])]
    h["played"] += 1; a["played"] += 1
    h["goalsFor"] += hg; h["goalsAgainst"] += ag
    a["goalsFor"] += ag; a["goalsAgainst"] += hg
    if hg > ag:
        h["wins"] += 1; h["points"] += 3; a["losses"] += 1
    elif hg < ag:
        a["wins"] += 1; a["points"] += 3; h["losses"] += 1
    else:
        h["draws"] += 1; a["draws"] += 1; h["points"] += 1; a["points"] += 1
tables = {}
for league in LEAGUES.values():
    rows = [v for (lg,_),v in standings.items() if lg == league]
    rows.sort(key=lambda x:(-x["points"],-(x["goalsFor"]-x["goalsAgainst"]),-x["goalsFor"],x["name"] or ""))
    for pos, row in enumerate(rows, 1):
        row["goalDifference"] = row["goalsFor"] - row["goalsAgainst"]
        row["position"] = pos
    tables[league] = rows
for dt, fixture in upcoming:
    league = fixture.get("_futlab_league")
    home_id = (fixture.get("home_team") or {}).get("id")
    away_id = (fixture.get("away_team") or {}).get("id")
    rec = records.get(fixture["id"])
    if rec is not None:
        ctx = rec.get("context") or {}
        ctx["standings"] = {
            "home": standings.get((league,home_id)),
            "away": standings.get((league,away_id)),
            "league": league,
            "season": current_seasons.get(league)
        }
        rec["context"] = ctx

# Perfil disciplinar dos árbitros, calculado apenas a partir de jogos com árbitro
# identificado e eventos disponíveis. Amostras pequenas são assinaladas no frontend.
referee_totals = {}
for rec in records.values():
    details = rec.get("details") or {}
    summary = details.get("match") or (rec.get("context") or {}).get("summary") or {}
    referee = summary.get("referee")
    referee_name = referee.get("name") if isinstance(referee, dict) else referee if isinstance(referee, str) else None
    events_data = details.get("events")
    events = unwrap_list(events_data, "events")
    if not referee_name or not events:
        continue
    bucket = referee_totals.setdefault(referee_name, {"matches":0,"yellowCards":0,"redCards":0,"penalties":0})
    bucket["matches"] += 1
    for event in events:
        kind = str(event.get("type") or event.get("event_type") or event.get("kind") or "").lower().replace("_","").replace(" ","").replace("-","")
        if kind in ("yellowcard","yellow"):
            bucket["yellowCards"] += 1
        elif kind in ("redcard","red"):
            bucket["redCards"] += 1
        elif kind in ("penalty","penaltyawarded") or (kind == "goal" and event.get("is_penalty") is True):
            bucket["penalties"] += 1
referee_profiles = {}
for name, bucket in referee_totals.items():
    n = bucket["matches"]
    referee_profiles[name] = {
        **bucket,
        "avgYellowCards": round(bucket["yellowCards"]/n,2) if n else None,
        "avgRedCards": round(bucket["redCards"]/n,2) if n else None,
        "penaltiesPerMatch": round(bucket["penalties"]/n,2) if n else None
    }
for dt, fixture in upcoming:
    rec = records.get(fixture["id"])
    if rec is None:
        continue
    ctx = rec.get("context") or {}
    meta = ctx.get("summary") or {}
    referee = meta.get("referee")
    referee_name = referee.get("name") if isinstance(referee, dict) else referee if isinstance(referee, str) else None
    ctx["refereeProfile"] = referee_profiles.get(referee_name) if referee_name else None
    rec["context"] = ctx

# Remove obsolete cached fields from integrations no longer used by FutLab.
for rec in records.values():
    ctx = rec.get("context") or {}
    ctx.pop("apiFootball", None)
    ctx.pop("weather", None)
    rec["context"] = ctx

out = {
    "source":"PitchAPI", "updatedAt":TODAY.isoformat(),
    "leagueCount":len(LEAGUES), "fixtureCount":len(fixtures),
    "standings":tables, "refereeProfiles":referee_profiles, "playerProfiles":player_profiles,
    "enrichedMatches":sum(1 for x in records.values() if (x.get("details") or {}).get("shots")),
    "teamCount":len(teams), "teams":teams, "matches":records,
    "lastRun":{"enriched":updated,"playerDetails":player_updates,"lineups":lineup_updates,"context":context_updates,"optionalErrors":errors,
               "finishedCandidates":len(finished),"upcomingCandidates":len(upcoming),"lineupLimit":MAX_LINEUPS,"enrichLimit":MAX_ENRICH,"playerEnrichLimit":MAX_PLAYER_ENRICH,"playerLookbackDays":PLAYER_LOOKBACK_DAYS}
}
atomic_json(CACHE_PATH, out)
print(json.dumps(out["lastRun"], ensure_ascii=False))
print(f"PitchAPI sincronizada: {len(records)} jogos guardados, {len(teams)} equipas com métricas xG.")
