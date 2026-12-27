#!/usr/bin/env python3
"""Sync live scores from API-Sports with a persistent daily cache and quota cap."""
import datetime, json, os, tempfile, urllib.request
from pathlib import Path
from live_utils import LEAGUE_IDS, in_match_window, mark_missing_live_matches, normalize_fixture_details, same_team, with_calendar_names
from api_quota import LIVE_FIXTURE_REQUESTS, LIVE_STATS_REQUESTS, MAX_DAILY_REQUESTS, REQUESTS_HEADROOM
from urllib.parse import urlencode

KEY = os.environ.get("APIFOOTBALL_KEY", "").strip()
BASE = "https://v3.football.api-sports.io"
DATA_PATH = Path("data.json")
CACHE_PATH = Path("api-sports-live-cache.json")
LIVE_DAILY_LIMIT = LIVE_FIXTURE_REQUESTS
STATS_DAILY_LIMIT = LIVE_STATS_REQUESTS
LIVE_TTL_SECONDS = 12 * 60
STATS_TTL_SECONDS = 25 * 60
UTC = datetime.timezone.utc
NOW = datetime.datetime.now(UTC)
TODAY = NOW.date().isoformat()

def parse_dt(value):
    try:
        dt = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except (TypeError, ValueError):
        return None

def atomic_json(path, value):
    fd, temp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)

def request_json(endpoint, params=None, timeout=30):
    url = BASE + "/" + endpoint.lstrip("/")
    if params:
        url += "?" + urlencode(params)
    req = urllib.request.Request(url, headers={
        "x-apisports-key": KEY, "Accept": "application/json", "User-Agent": "FutLab/1.0"
    })
    with urllib.request.urlopen(req, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if payload.get("errors"):
        raise RuntimeError("API-Sports error: " + str(payload["errors"])[:180])
    return payload.get("response") or []

def fixture_stats(fixture_id):
    rows = []
    for team_row in request_json("fixtures/statistics", {"fixture": fixture_id}, timeout=20):
        values = {}
        for item in team_row.get("statistics") or []:
            kind, value = str(item.get("type") or "").lower(), item.get("value")
            if isinstance(value, str) and value.endswith("%"):
                value = value[:-1]
            try:
                value = float(value) if value is not None else None
            except (TypeError, ValueError):
                value = None
            if "corner" in kind: values["corners"] = value
            elif "total shots" in kind: values["shotsTotal"] = value
            elif "shots on goal" in kind: values["shotsOnTarget"] = value
            elif "possession" in kind: values["possession"] = value
            elif "yellow cards" in kind: values["yellowCards"] = value
            elif "red cards" in kind: values["redCards"] = value
        rows.append({"team": (team_row.get("team") or {}).get("name"), **values})
    return rows

def fixture_details(fixture_id):
    """One API-Sports fixture request includes events, lineups, team stats and player stats."""
    rows = request_json("fixtures", {"id": fixture_id}, timeout=30)
    return rows[0] if rows else {}


if not KEY:
    print("Live sync skipped: APIFOOTBALL_KEY missing.")
    raise SystemExit(0)
if not DATA_PATH.exists():
    raise SystemExit("data.json em falta; não é possível sincronizar live.")

data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
if not isinstance(data.get("matches"), list) or not data["matches"]:
    raise SystemExit("data.json não contém uma lista de jogos válida.")
cache = {}
if CACHE_PATH.exists():
    try:
        cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
        if not isinstance(cache, dict): cache = {}
    except (OSError, json.JSONDecodeError):
        print("Cache live inválida; reconstruída sem apagar data.json.")
# Public cache must never contain a fingerprint derived from an API secret.
# Keep the existing live snapshot and quota counters intact when credentials rotate.
cache.pop("keyHash", None)
if cache.get("quotaDate") != TODAY:
    cache.update({"quotaDate": TODAY, "liveCalls": 0, "statsCalls": 0})
cache.setdefault("fixtureStats", {})
cache.setdefault("fixtureDetails", {})

last_live_attempt = parse_dt(cache.get("liveAttemptedAt") or cache.get("liveFetchedAt"))
live_fetched_this_run = False
if last_live_attempt and (NOW-last_live_attempt).total_seconds() < LIVE_TTL_SECONDS:
    live_rows = cache.get("liveRows") or []
    print("Live fixtures: cache válido, sem pedido à API.")
elif not in_match_window(data["matches"], NOW):
    live_rows = []
    print("Sem jogos das 6 ligas nesta hora; nenhum pedido à API.")
elif int(cache.get("liveCalls", 0)) >= LIVE_DAILY_LIMIT:
    live_rows = cache.get("liveRows") or []
    print("Teto diário de fixtures live atingido; reutilizado cache.")
else:
    # Count before sending: failed requests also consume provider quota.
    cache["liveCalls"] = int(cache.get("liveCalls", 0)) + 1
    cache["liveAttemptedAt"] = NOW.isoformat()
    try:
        live_rows = request_json("fixtures", {"live": "all"})
        cache["liveRows"] = live_rows
        cache["liveFetchedAt"] = NOW.isoformat()
        live_fetched_this_run = True
        print("Live fixtures obtidos diretamente de API-Sports.")
    except Exception as exc:
        live_rows = cache.get("liveRows") or []
        print("Pedido live falhou; cache usado:", str(exc)[:180])

def stats_priority(row):
    fixture_id = str((row.get("fixture") or {}).get("id") or "")
    stats_entry = cache["fixtureStats"].get(fixture_id) or {}
    attempted = parse_dt(stats_entry.get("attemptedAt") or stats_entry.get("fetchedAt"))
    return attempted or datetime.datetime.min.replace(tzinfo=UTC)


updated = 0
# Give unqueried fixtures and the oldest stats snapshots priority. This prevents
# the first fixtures in the provider feed from consuming the daily quota forever.
for row in sorted(live_rows, key=stats_priority):
    teams = row.get("teams") or {}
    home, away = teams.get("home") or {}, teams.get("away") or {}
    fixture = row.get("fixture") or {}
    score, status = row.get("goals") or {}, fixture.get("status") or {}
    kickoff = parse_dt(fixture.get("date"))
    events = [{
        "minute": (event.get("time") or {}).get("elapsed"),
        "extra": (event.get("time") or {}).get("extra"),
        "team": (event.get("team") or {}).get("name"),
        "player": (event.get("player") or {}).get("name"),
        "assist": (event.get("assist") or {}).get("name"),
        "type": event.get("type"), "detail": event.get("detail")
    } for event in row.get("events") or []]
    for match in data["matches"]:
        league_id = (row.get("league") or {}).get("id")
        if league_id is not None and league_id not in LEAGUE_IDS:
            break
        if not same_team(match.get("home"), home.get("name")) or not same_team(match.get("away"), away.get("name")):
            continue
        match_dt = parse_dt(match.get("date"))
        if not kickoff or not match_dt or abs((kickoff-match_dt).total_seconds()) > 20*60:
            continue
        fixture_id = str(fixture.get("id") or "")
        details_cache = cache["fixtureDetails"].get(fixture_id) or {}
        details_attempt = parse_dt(details_cache.get("attemptedAt") or details_cache.get("fetchedAt"))
        normalized = details_cache.get("data") or {}
        should_refresh = not details_attempt or (NOW-details_attempt).total_seconds() >= STATS_TTL_SECONDS
        if should_refresh and int(cache.get("statsCalls", 0)) < STATS_DAILY_LIMIT:
            cache["statsCalls"] = int(cache.get("statsCalls", 0)) + 1
            details_cache["attemptedAt"] = NOW.isoformat()
            cache["fixtureDetails"][fixture_id] = details_cache
            try:
                detail = fixture_details(fixture_id)
                normalized = normalize_fixture_details(detail, match, home.get("name"), away.get("name"))
                details_cache = {
                    "attemptedAt": NOW.isoformat(),
                    "fetchedAt": NOW.isoformat(),
                    "data": normalized,
                }
                cache["fixtureDetails"][fixture_id] = details_cache
            except Exception as exc:
                print("Detalhes do jogo falharam; cache usado:", str(exc)[:140])

        legacy_stats = (cache["fixtureStats"].get(fixture_id) or {}).get("data") or []
        stats = normalized.get("stats") or legacy_stats
        # Nomes das equipas na app devem coincidir exatamente com o calendário.
        stats = with_calendar_names(stats, match, home.get("name"), away.get("name"))
        lineups = normalized.get("lineups") or match.get("lineups") or []
        player_ratings = normalized.get("players") or match.get("playerRatings") or []
        match_events = with_calendar_names(events, match, home.get("name"), away.get("name"))
        match["live"] = {
            "stats": stats,
            "statsUpdatedAt": details_cache.get("fetchedAt") or (match.get("live") or {}).get("statsUpdatedAt"),
            "fixtureId": fixture.get("id"),
            "status": status.get("short"), "statusLong": status.get("long"),
            "elapsed": status.get("elapsed"), "extra": status.get("extra"),
            "updatedAt": cache.get("liveFetchedAt") or (match.get("live") or {}).get("updatedAt"),
            "homeScore": score.get("home"), "awayScore": score.get("away"), "events": match_events,
            "lineups": lineups, "playerRatings": player_ratings
        }
        if lineups:
            match["lineups"] = lineups
            match["lineupsUpdatedAt"] = details_cache.get("fetchedAt")
        if player_ratings:
            match["playerRatings"] = player_ratings
        updated += 1
        break

retired = 0
if live_fetched_this_run:
    active_fixture_ids = {
        str((row.get("fixture") or {}).get("id"))
        for row in live_rows
        if (row.get("fixture") or {}).get("id") is not None
    }
    retired = mark_missing_live_matches(data, active_fixture_ids, NOW.isoformat())
    if retired:
        print(f"{retired} jogos deixaram o feed LIVE; último marcador preservado sem apresentar como LIVE.")

if cache.get("liveFetchedAt"):
    data["liveUpdatedAt"] = cache["liveFetchedAt"]
    data["liveSource"] = "API-Sports"
atomic_json(DATA_PATH, data)
atomic_json(CACHE_PATH, cache)
print(json.dumps({
    "liveFixturesReturned": len(live_rows), "matchesUpdated": updated, "matchesRetired": retired,
    "liveRequestsToday": cache.get("liveCalls"), "detailRequestsToday": cache.get("statsCalls"),
    "liveDailyCap": LIVE_DAILY_LIMIT, "statsDailyCap": STATS_DAILY_LIMIT,
    "combinedApiSportsDailyBudget": f"{MAX_DAILY_REQUESTS} (48 live + 34 stats; {REQUESTS_HEADROOM} de margem)"
}, ensure_ascii=False))
