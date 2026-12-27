#!/usr/bin/env python3
"""Quota-safe API-Football sync for pre-match lineups and live match centres.

GitHub Actions runs every five minutes (its minimum supported schedule interval).
The script makes no API calls outside match/lineup windows and keeps a daily budget.
"""
import datetime
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from live_utils import (
    LEAGUE_IDS,
    find_calendar_fixture,
    lineup_checkpoint,
    normalize_fixture_details,
    same_team,
)
from api_quota import (
    AUTOMATION_DAILY_LIMIT,
    CATEGORY_LIMITS,
    LIVE_INTERVAL_SECONDS,
    SLOW_LIVE_AFTER_CALLS,
    SLOW_LIVE_INTERVAL_SECONDS,
)

KEY = os.environ.get("APIFOOTBALL_KEY", "").strip()
BASE = "https://v3.football.api-sports.io"
DATA_PATH = Path("data.json")
CACHE_PATH = Path("api-sports-live-cache.json")
UTC = datetime.timezone.utc
LISBON = ZoneInfo("Europe/Lisbon")
NOW = datetime.datetime.now(UTC)
TODAY = NOW.date().isoformat()
LIVE_WINDOW_SECONDS = 3 * 60 * 60
LINEUP_LOOKAHEAD_SECONDS = 40 * 60
LIVE_KICKOFF_LEAD_SECONDS = 10 * 60
MAX_IDS_PER_REQUEST = 20
MAX_REQUESTS_PER_RUN = 8
FINISHED_STATUSES = {"FT", "AET", "PEN"}
ACTIVE_STATUSES = {"1H", "HT", "2H", "ET", "BT", "P", "LIVE", "SUSP", "INT"}
requests_this_run = 0
cache = {}


class BudgetExhausted(RuntimeError):
    """Raised before an API request would exceed a safety limit."""


def parse_dt(value):
    try:
        result = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=UTC)
        return result.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def atomic_json(path, value):
    fd, temporary = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def initialize_cache():
    global cache
    if CACHE_PATH.exists():
        try:
            cache = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            if not isinstance(cache, dict):
                cache = {}
        except (OSError, json.JSONDecodeError):
            cache = {}

    if cache.get("quotaDate") != TODAY:
        cache["quotaDate"] = TODAY
        cache["dailyRequests"] = 0
        cache["requestCounts"] = {}
        cache["scheduleByDate"] = {}
        cache["lineupChecks"] = {}
    else:
        # Migrate the old counters without resetting requests already spent today.
        if "dailyRequests" not in cache:
            old_live = int(cache.get("liveCalls", 0) or 0)
            old_stats = int(cache.get("statsCalls", 0) or 0)
            cache["dailyRequests"] = old_live + old_stats
            cache["requestCounts"] = {
                "live": old_live,
                "legacyDetails": old_stats,
            }

    cache.setdefault("dailyRequests", 0)
    cache.setdefault("requestCounts", {})
    cache.setdefault("scheduleByDate", {})
    cache.setdefault("lineupChecks", {})
    cache.setdefault("fixtureMap", {})
    cache.setdefault("fixtureStats", {})
    cache.setdefault("fixtureDetails", {})
    cache.setdefault("requestCounts", {})


def request_json(endpoint, params=None, bucket="live", timeout=30):
    """Make one counted API request. Failed HTTP requests still count against quota."""
    global requests_this_run

    counts = cache.setdefault("requestCounts", {})
    category_used = int(counts.get(bucket, 0) or 0)
    category_limit = CATEGORY_LIMITS.get(bucket, 0)
    total_used = int(cache.get("dailyRequests", 0) or 0)

    if category_used >= category_limit:
        raise BudgetExhausted(f"Daily {bucket} request allowance reached.")
    if total_used >= AUTOMATION_DAILY_LIMIT:
        raise BudgetExhausted("Daily global API-Football safety cap reached.")
    if requests_this_run >= MAX_REQUESTS_PER_RUN:
        raise BudgetExhausted("Per-run API request safety cap reached.")

    # Count before sending: timeouts, 429s and provider errors also consume quota.
    cache["dailyRequests"] = total_used + 1
    counts[bucket] = category_used + 1
    requests_this_run += 1

    url = BASE + "/" + endpoint.lstrip("/")
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(
        url,
        headers={
            "x-apisports-key": KEY,
            "Accept": "application/json",
            "User-Agent": "FutLab/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
        if not raw:
            return []
        payload = json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"API-Football HTTP {error.code} on {endpoint}") from error
    if payload.get("errors"):
        raise RuntimeError("API-Football error: " + str(payload["errors"])[:180])
    return payload.get("response") or []


def local_date(value):
    moment = parse_dt(value)
    return moment.astimezone(LISBON).date().isoformat() if moment else None


def match_window(data):
    """Calendar matches around kickoff or still plausibly in progress."""
    selected = []
    for match in data.get("matches") or []:
        start = parse_dt(match.get("date"))
        if not start:
            continue
        delta = (start - NOW).total_seconds()
        if not (-LIVE_WINDOW_SECONDS <= delta <= LINEUP_LOOKAHEAD_SECONDS):
            continue
        selected.append((match, start, delta))
    return selected


def fetch_schedules(window):
    """Fetch one date-wide API-Football schedule only when a match is near."""
    dates = sorted({
        local_date(match.get("date"))
        for match, _, _ in window
        if local_date(match.get("date"))
    })
    for day in dates:
        if day in cache["scheduleByDate"]:
            continue
        try:
            rows = request_json(
                "fixtures",
                {"date": day, "timezone": "Europe/Lisbon"},
                bucket="schedule",
            )
        except BudgetExhausted as error:
            print("Calendário API-Football ignorado:", error)
            break
        except Exception as error:
            print("Falha ao obter calendário API-Football:", str(error)[:180])
            continue

        compact = []
        for row in rows:
            league_id = (row.get("league") or {}).get("id")
            fixture = row.get("fixture") or {}
            teams = row.get("teams") or {}
            home = (teams.get("home") or {}).get("name")
            away = (teams.get("away") or {}).get("name")
            if league_id not in LEAGUE_IDS or not fixture.get("id") or not home or not away:
                continue
            compact.append({
                "fixture": {"id": fixture["id"], "date": fixture.get("date")},
                "league": {"id": league_id},
                "teams": {"home": {"name": home}, "away": {"name": away}},
            })
        cache["scheduleByDate"][day] = compact
        print(f"Calendário API-Football {day}: {len(compact)} jogos das ligas acompanhadas.")

    # Keep only a small rolling schedule cache.
    if len(cache["scheduleByDate"]) > 4:
        keep = sorted(cache["scheduleByDate"])[-4:]
        cache["scheduleByDate"] = {day: cache["scheduleByDate"][day] for day in keep}


def map_fixtures(window):
    fixture_map = cache["fixtureMap"]
    maps_added = 0
    schedules = cache["scheduleByDate"]
    for match, start, delta in window:
        key = str(match.get("id"))
        existing = fixture_map.get(key)
        if existing and str(existing.get("date") or "")[:10] == str(match.get("date") or "")[:10]:
            continue

        day = local_date(match.get("date"))
        rows = schedules.get(day) or []
        found = find_calendar_fixture(match, rows, LEAGUE_IDS)
        if not found:
            continue
        fixture = found.get("fixture") or {}
        teams = found.get("teams") or {}
        league = found.get("league") or {}
        fixture_map[key] = {
            "fixtureId": fixture.get("id"),
            "date": fixture.get("date"),
            "leagueId": league.get("id"),
            "apiHome": (teams.get("home") or {}).get("name"),
            "apiAway": (teams.get("away") or {}).get("name"),
        }
        maps_added += 1
    if maps_added:
        print(f"Correspondência Football-Data/API-Football: {maps_added} jogos.")
    return fixture_map


def merge_lineups(existing, new_rows):
    """Keep both sides when a provider response temporarily returns only one team."""
    by_side = {
        row.get("side"): row
        for row in (existing or [])
        if isinstance(row, dict) and row.get("side") in {"home", "away"}
    }
    for row in new_rows or []:
        if isinstance(row, dict) and row.get("side") in {"home", "away"}:
            by_side[row["side"]] = row
    return [by_side[side] for side in ("home", "away") if side in by_side]


def fetch_pre_match_lineups(window, data):
    """Fetch /fixtures/lineups once near T-40 and again near T-15 for each fixture."""
    fixture_map = cache["fixtureMap"]
    checks = cache["lineupChecks"]
    updated = 0

    # Nearest kickoff first if the shared daily lineup allowance is nearly exhausted.
    candidates = sorted(window, key=lambda item: item[2])
    for match, start, delta in candidates:
        if not (0 < delta <= LINEUP_LOOKAHEAD_SECONDS):
            continue
        key = str(match.get("id"))
        mapping = fixture_map.get(key)
        if not mapping:
            continue

        entry = checks.setdefault(key, {})
        checkpoint = lineup_checkpoint(start, NOW, entry)
        if checkpoint is None:
            continue

        try:
            rows = request_json(
                "fixtures/lineups",
                {"fixture": mapping["fixtureId"]},
                bucket="lineups",
            )
        except BudgetExhausted as error:
            print("Verificação de onzes adiada:", error)
            break
        except Exception as error:
            # The attempt is counted; leave the checkpoint unmarked to retry at the next run
            # while the time window is still open.
            print(f"Onzes {match.get('home')}–{match.get('away')}: {str(error)[:150]}")
            continue

        normalized = normalize_fixture_details(
            {"lineups": rows},
            match,
            mapping.get("apiHome"),
            mapping.get("apiAway"),
        )
        received = normalized.get("lineups") or []
        previous = match.get("lineups") or []
        merged = merge_lineups(previous, received)
        if merged:
            match["lineups"] = merged
            match["lineupsUpdatedAt"] = NOW.isoformat()
            if isinstance(match.get("live"), dict):
                match["live"]["lineups"] = merged
            updated += 1

        entry[checkpoint] = {
            "at": NOW.isoformat(),
            "found": bool(received),
        }
        print(
            f"Onzes T-{checkpoint} {match.get('home')}–{match.get('away')}: "
            f"{len(received)} equipas devolvidas."
        )

    return updated


def live_matches(window):
    selected = []
    for match, start, delta in window:
        if delta > LIVE_KICKOFF_LEAD_SECONDS:
            continue
        if str(match.get("status") or "").upper() in {"FINISHED", "AWARDED"}:
            continue
        old_status = str((match.get("live") or {}).get("status") or "").upper()
        if old_status in FINISHED_STATUSES:
            continue
        selected.append(match)
    return selected


def event_rows(row, match, api_home, api_away):
    names = {api_home: match.get("home"), api_away: match.get("away")}
    output = []
    for event in row.get("events") or []:
        timing = event.get("time") or {}
        team = (event.get("team") or {}).get("name")
        output.append({
            "minute": timing.get("elapsed"),
            "extra": timing.get("extra"),
            "team": names.get(team, team),
            "player": (event.get("player") or {}).get("name"),
            "assist": (event.get("assist") or {}).get("name"),
            "type": event.get("type"),
            "detail": event.get("detail"),
        })
    return output


def apply_fixture_row(row, match, mapping):
    fixture = row.get("fixture") or {}
    teams = row.get("teams") or {}
    home = (teams.get("home") or {}).get("name") or mapping.get("apiHome")
    away = (teams.get("away") or {}).get("name") or mapping.get("apiAway")
    goals = row.get("goals") or {}
    status = fixture.get("status") or {}
    normalized = normalize_fixture_details(row, match, home, away)

    lineups = merge_lineups(match.get("lineups") or [], normalized.get("lineups") or [])
    if lineups:
        match["lineups"] = lineups
        match["lineupsUpdatedAt"] = NOW.isoformat()

    live = {
        "fixtureId": fixture.get("id"),
        "status": status.get("short"),
        "statusLong": status.get("long"),
        "elapsed": status.get("elapsed"),
        "extra": status.get("extra"),
        "updatedAt": NOW.isoformat(),
        "homeScore": goals.get("home"),
        "awayScore": goals.get("away"),
        "events": event_rows(row, match, home, away),
        "stats": normalized.get("stats") or [],
        "statsUpdatedAt": NOW.isoformat() if normalized.get("stats") else None,
        "lineups": lineups,
        "playerRatings": normalized.get("players") or [],
    }
    match["live"] = live
    if normalized.get("players"):
        match["playerRatings"] = normalized["players"]
    return live


def poll_live_fixtures(window, data):
    candidates = live_matches(window)
    fixture_map = cache["fixtureMap"]
    match_by_fixture = {}
    for match in candidates:
        mapping = fixture_map.get(str(match.get("id")))
        if mapping and mapping.get("fixtureId") is not None:
            match_by_fixture[str(mapping["fixtureId"])] = (match, mapping)

    if not match_by_fixture:
        print("Sem jogos mapeados para o direto nesta janela; zero pedidos live.")
        return 0

    live_calls = int(cache["requestCounts"].get("live", 0) or 0)
    if live_calls >= CATEGORY_LIMITS["live"]:
        print("Limite diário de consultas live atingido; cache preservada.")
        return 0
    interval = SLOW_LIVE_INTERVAL_SECONDS if live_calls >= SLOW_LIVE_AFTER_CALLS else LIVE_INTERVAL_SECONDS
    last_attempt = parse_dt(cache.get("liveAttemptedAt"))
    if last_attempt and (NOW - last_attempt).total_seconds() < interval:
        print(f"Cache live ainda válida; próxima consulta após {interval}s.")
        return 0

    fixture_ids = sorted(match_by_fixture)
    updated = 0
    for offset in range(0, len(fixture_ids), MAX_IDS_PER_REQUEST):
        group = fixture_ids[offset:offset + MAX_IDS_PER_REQUEST]
        try:
            rows = request_json(
                "fixtures",
                {"ids": "-".join(group)},
                bucket="live",
                timeout=35,
            )
        except BudgetExhausted as error:
            print("Sincronização live adiada:", error)
            break
        except Exception as error:
            print("Falha na consulta live; marcador anterior preservado:", str(error)[:180])
            continue

        for row in rows:
            fixture_id = str((row.get("fixture") or {}).get("id") or "")
            target = match_by_fixture.get(fixture_id)
            if not target:
                continue
            match, mapping = target
            apply_fixture_row(row, match, mapping)
            updated += 1

    if updated:
        cache["liveFetchedAt"] = NOW.isoformat()
        data["liveUpdatedAt"] = NOW.isoformat()
        data["liveSource"] = "API-Football (API-Sports)"
    cache["liveAttemptedAt"] = NOW.isoformat()
    print(
        f"Live: {updated} jogos atualizados · "
        f"{cache['requestCounts'].get('live', 0)}/{CATEGORY_LIMITS['live']} pedidos live hoje."
    )
    return updated


def main():
    if not KEY:
        print("APIFOOTBALL_KEY ausente; sincronização API-Football ignorada.")
        return
    if not DATA_PATH.exists():
        raise SystemExit("data.json em falta; não é possível sincronizar.")
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if not isinstance(data.get("matches"), list) or not data["matches"]:
        raise SystemExit("data.json não contém uma lista de jogos válida.")

    initialize_cache()
    window = match_window(data)
    if not window:
        print("Sem jogos na janela pré-jogo/live: 0 pedidos API-Football.")
        atomic_json(CACHE_PATH, cache)
        return

    fetch_schedules(window)
    map_fixtures(window)
    lineup_updates = fetch_pre_match_lineups(window, data)
    live_updates = poll_live_fixtures(window, data)

    atomic_json(DATA_PATH, data)
    atomic_json(CACHE_PATH, cache)
    print(json.dumps({
        "date": TODAY,
        "windowMatches": len(window),
        "lineupMatchesUpdated": lineup_updates,
        "liveMatchesUpdated": live_updates,
        "dailyRequests": cache.get("dailyRequests", 0),
        "dailyAutomationCap": AUTOMATION_DAILY_LIMIT,
        "providerDailyLimit": 100,
        "remainingSafetyMargin": max(0, 100 - int(cache.get("dailyRequests", 0))),
        "requestCounts": cache.get("requestCounts", {}),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
