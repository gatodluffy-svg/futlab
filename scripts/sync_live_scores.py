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

try:
    from .live_utils import (
        LEAGUE_IDS, find_calendar_fixture, lineup_checkpoint,
        normalize_fixture_details, normalize_injuries, same_team,
    )
    from .api_quota import (
        AUTOMATION_DAILY_LIMIT, CATEGORY_LIMITS, LIVE_INTERVAL_SECONDS,
        SLOW_LIVE_AFTER_CALLS, SLOW_LIVE_INTERVAL_SECONDS,
    )
except ImportError:
    from live_utils import (
        LEAGUE_IDS, find_calendar_fixture, lineup_checkpoint,
        normalize_fixture_details, normalize_injuries, same_team,
    )
    from api_quota import (
        AUTOMATION_DAILY_LIMIT, CATEGORY_LIMITS, LIVE_INTERVAL_SECONDS,
        SLOW_LIVE_AFTER_CALLS, SLOW_LIVE_INTERVAL_SECONDS,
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
FIXTURE_HISTORY_DAYS = 7
INJURIES_LOOKAHEAD_MIN_SECONDS = 5 * 60
INJURIES_LOOKAHEAD_MAX_SECONDS = 15 * 60
API_LEAGUE_BY_CODE = {"P1": 94, "E0": 39, "SP1": 140, "I1": 135, "D1": 78, "F1": 61}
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
        cache["injuriesByFixture"] = {}
        cache["injuriesFetchedDate"] = None
        cache["injuriesFetchedSlots"] = []
        cache["injuriesForDate"] = None
        cache["injuriesFetchedAt"] = None
        cache["injuriesMatchMap"] = {}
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
    cache.setdefault("fixtureHistoryFetchedDate", None)
    cache.setdefault("fixtureHistoryRange", {})
    cache.setdefault("teamLastPlayed", {})
    cache.setdefault("recentFinishedFixtures", [])
    cache.setdefault("lineupChecks", {})
    cache.setdefault("fixtureMap", {})
    cache.setdefault("fixtureStats", {})
    cache.setdefault("fixtureDetails", {})
    cache.setdefault("injuriesByFixture", {})
    cache.setdefault("injuriesFetchedDate", None)
    cache.setdefault("injuriesFetchedSlots", [])
    cache.setdefault("injuriesForDate", None)
    cache.setdefault("injuriesFetchedAt", None)
    cache.setdefault("injuriesMatchMap", {})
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


def fetch_schedules(window, data):
    """Reuse one seven-day /fixtures range for line-up mapping and all-competition rest history."""
    dates = sorted({
        local_date(match.get("date"))
        for match, _, _ in window
        if local_date(match.get("date"))
    })
    if not dates:
        return
    today_local = NOW.astimezone(LISBON).date()
    end_day = max([today_local.isoformat(), *dates])
    from_day = (
        datetime.date.fromisoformat(end_day) - datetime.timedelta(days=FIXTURE_HISTORY_DAYS - 1)
    ).isoformat()
    requested_range = {"from": from_day, "to": end_day}
    cached_range = cache.get("fixtureHistoryRange") or {}
    required_days_cached = all(day in cache.get("scheduleByDate", {}) for day in dates)
    history_ready = (
        cache.get("fixtureHistoryFetchedDate") == TODAY
        and cached_range.get("from") == from_day
        and cached_range.get("to") == end_day
        and required_days_cached
    )
    if not history_ready:
        try:
            rows = request_json(
                "fixtures",
                {"from": from_day, "to": end_day, "timezone": "Europe/Lisbon"},
                bucket="schedule",
            )
        except BudgetExhausted as error:
            print("Calendário API-Football ignorado:", error)
            update_api_football_rest_context(data)
            return
        except Exception as error:
            print("Falha ao obter calendário API-Football:", str(error)[:180])
            update_api_football_rest_context(data)
            return

        schedules = {}
        team_last_played = cache.setdefault("teamLastPlayed", {})
        recent_by_id = {
            str(item.get("id")): item
            for item in cache.get("recentFinishedFixtures", [])
            if isinstance(item, dict) and item.get("id") is not None
        }
        for row in rows or []:
            fixture = row.get("fixture") or {}
            teams = row.get("teams") or {}
            league = row.get("league") or {}
            goals = row.get("goals") or {}
            home = (teams.get("home") or {}).get("name")
            away = (teams.get("away") or {}).get("name")
            fixture_id = fixture.get("id")
            kickoff = parse_dt(fixture.get("date"))
            day = local_date(fixture.get("date"))
            if not fixture_id or not day or not home or not away or not kickoff:
                continue
            if league.get("id") in LEAGUE_IDS:
                schedules.setdefault(day, []).append({
                    "fixture": {"id": fixture_id, "date": fixture.get("date"),
                                "status": (fixture.get("status") or {}).get("short")},
                    "league": {"id": league.get("id")},
                    "teams": {"home": {"name": home}, "away": {"name": away}},
                })
            status = str((fixture.get("status") or {}).get("short") or "").upper()
            if status not in FINISHED_STATUSES or kickoff > NOW:
                continue
            try:
                home_score, away_score = int(goals.get("home")), int(goals.get("away"))
            except (TypeError, ValueError):
                continue
            fixture_key = "api-" + str(fixture_id)
            recent_by_id[fixture_key] = {
                "id": fixture_key, "fixtureId": fixture_id, "date": fixture.get("date"),
                "home": home, "away": away, "status": "FINISHED",
                "hg": home_score, "ag": away_score, "leagueId": league.get("id"),
            }
            for team in (home, away):
                previous = parse_dt(team_last_played.get(team))
                if previous is None or kickoff > previous:
                    team_last_played[team] = kickoff.isoformat()

        history_cutoff = NOW - datetime.timedelta(days=30)
        recent_finished = []
        for item in recent_by_id.values():
            stamp = parse_dt(item.get("date"))
            if stamp and stamp >= history_cutoff:
                recent_finished.append(item)
        recent_finished.sort(key=lambda item: item.get("date") or "")
        cache["recentFinishedFixtures"] = recent_finished
        cache["scheduleByDate"].update(schedules)
        for day in dates:
            cache["scheduleByDate"].setdefault(day, [])
        cache["fixtureHistoryFetchedDate"] = TODAY
        cache["fixtureHistoryRange"] = requested_range
        print(
            f"Calendário API-Football {from_day}–{end_day}: "
            f"{len(rows or [])} jogos em todas as competições · "
            f"{sum(len(items) for items in schedules.values())} jogos das ligas acompanhadas."
        )

    if len(cache["scheduleByDate"]) > 10:
        keep = sorted(cache["scheduleByDate"])[-10:]
        cache["scheduleByDate"] = {day: cache["scheduleByDate"][day] for day in keep}
    update_api_football_rest_context(data)


def update_api_football_rest_context(data):
    """Attach the latest official all-competition fixture date to each nearby calendar match."""
    history = cache.get("recentFinishedFixtures") or []
    team_last_played = cache.get("teamLastPlayed") or {}
    date_range = cache.get("fixtureHistoryRange") or {}
    if not date_range.get("from") or not date_range.get("to"):
        return 0
    recent_rows = []
    for item in history:
        stamp = parse_dt(item.get("date"))
        if stamp:
            recent_rows.append((stamp, item))
    cached_team_dates = []
    for team, value in team_last_played.items():
        stamp = parse_dt(value)
        if stamp:
            cached_team_dates.append((stamp, team))
    result = {}
    for match in data.get("matches") or []:
        match_day = local_date(match.get("date"))
        kickoff = parse_dt(match.get("date"))
        if not kickoff or not match_day or not (date_range["from"] <= match_day <= date_range["to"]):
            continue
        if str(match.get("status") or "").upper() in {
            "FINISHED", "AWARDED", "CANCELLED", "CANCELED", "POSTPONED"
        }:
            continue
        record = {}
        for side in ("home", "away"):
            team_name = match.get(side)
            latest = None
            for stamp, item in recent_rows:
                if stamp >= kickoff:
                    continue
                if same_team(team_name, item.get("home")) or same_team(team_name, item.get("away")):
                    if latest is None or stamp > latest:
                        latest = stamp
            for stamp, api_team in cached_team_dates:
                if stamp < kickoff and same_team(team_name, api_team):
                    if latest is None or stamp > latest:
                        latest = stamp
            if latest is not None:
                record[side] = latest.isoformat()
        if record:
            result[str(match.get("id"))] = record
    data["apiFootballRecentFixtures"] = history
    data["apiFootballLastPlayedByMatch"] = result
    data["apiFootballRestUpdatedAt"] = NOW.isoformat()
    data["apiFootballRestRange"] = date_range
    print(
        f"Descanso API-Football: {len(result)} jogos associados · "
        f"{len(history)} resultados oficiais de todas as competições disponíveis."
    )
    return len(result)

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


def injury_query_slot(now=None, data=None, fetched_slots=None):
    """Return a daily snapshot slot only 5–15 minutes before a real monitored kickoff."""
    now = now or NOW
    fetched_slots = fetched_slots if isinstance(fetched_slots, list) else []
    if len(fetched_slots) >= CATEGORY_LIMITS.get("injuries", 0):
        return None

    today = now.astimezone(LISBON).date().isoformat()
    eligible = []
    for match in (data or {}).get("matches") or []:
        if match.get("league") not in API_LEAGUE_BY_CODE:
            continue
        if local_date(match.get("date")) != today:
            continue
        status = str(match.get("status") or "").upper()
        if status in {"FINISHED", "AWARDED", "CANCELLED", "CANCELED", "POSTPONED", "SUSPENDED"}:
            continue
        kickoff = parse_dt(match.get("date"))
        if not kickoff:
            continue
        delta = (kickoff - now).total_seconds()
        if INJURIES_LOOKAHEAD_MIN_SECONDS <= delta <= INJURIES_LOOKAHEAD_MAX_SECONDS:
            eligible.append(delta)

    if not eligible:
        return None
    return str(len(fetched_slots) + 1)


def injury_query_window(now=None, data=None, fetched_slots=None):
    return injury_query_slot(now, data, fetched_slots) is not None


def fetch_daily_injuries(data, window=None):
    """Fetch up to two date-wide injury snapshots at real T−15 pre-match checkpoints."""
    fetched_slots = cache.setdefault("injuriesFetchedSlots", [])
    slot = injury_query_slot(NOW, data, fetched_slots)
    if slot is None:
        print("Consulta de ausências fora dos checkpoints T−15 de jogos acompanhados; sem pedido.")
        return 0
    if slot in fetched_slots:
        print(f"Consulta de ausências da janela {slot} já consumida hoje.")
        return 0
    if int(cache.get("requestCounts", {}).get("injuries", 0) or 0) >= CATEGORY_LIMITS.get("injuries", 0):
        print("Limite diário de consultas de ausências já consumido; cache preservada.")
        return 0

    query_date = NOW.astimezone(LISBON).date().isoformat()
    try:
        response = request_json(
            "injuries",
            {"date": query_date, "timezone": "Europe/Lisbon"},
            bucket="injuries",
        )
    except BudgetExhausted as error:
        print("Consulta de ausências adiada:", error)
        return 0
    except Exception as error:
        print("Falha ao consultar ausências API-Football:", str(error)[:180])
        return 0

    rows = [
        row for row in response or []
        if (row.get("league") or {}).get("id") in LEAGUE_IDS
        and (row.get("fixture") or {}).get("id") is not None
    ]
    cache["injuriesByFixture"] = normalize_injuries(rows)
    match_map = cache.setdefault("injuriesMatchMap", {})
    mapped = 0
    for row in rows:
        fixture = row.get("fixture") or {}
        league_id = (row.get("league") or {}).get("id")
        api_team = (row.get("team") or {}).get("name")
        fixture_id = fixture.get("id")
        fixture_day = local_date(fixture.get("date"))
        if not api_team or fixture_day != query_date:
            continue
        for match in data.get("matches") or []:
            if local_date(match.get("date")) != query_date:
                continue
            if API_LEAGUE_BY_CODE.get(match.get("league")) != league_id:
                continue
            if not (same_team(api_team, match.get("home")) or same_team(api_team, match.get("away"))):
                continue
            key = str(match.get("id"))
            if key not in match_map:
                mapped += 1
            match_map[key] = {"fixtureId": fixture_id, "date": fixture.get("date"), "leagueId": league_id}
            break

    fetched_slots.append(slot)
    cache["injuriesFetchedDate"] = TODAY
    cache["injuriesForDate"] = query_date
    cache["injuriesFetchedAt"] = NOW.isoformat()
    count = sum(len(items) for items in cache["injuriesByFixture"].values())
    print(
        f"Ausências API-Football: {count} jogadores em "
        f"{len(cache['injuriesByFixture'])} jogos · {mapped} jogos FutLab associados "
        f"({query_date}) · consulta diária {slot}/2."
    )
    return count

def attach_cached_injuries(data):
    """Attach the cached date-wide injury snapshot when a fixture has been mapped."""
    query_date = cache.get("injuriesForDate")
    fetched_at = cache.get("injuriesFetchedAt")
    if not query_date or not fetched_at:
        return 0
    attached = 0
    fixture_map = cache.get("fixtureMap") or {}
    injury_match_map = cache.get("injuriesMatchMap") or {}
    injuries = cache.get("injuriesByFixture") or {}
    day_schedule = (cache.get("scheduleByDate") or {}).get(query_date) or []
    for match in data.get("matches") or []:
        if local_date(match.get("date")) != query_date:
            continue
        match_key = str(match.get("id"))
        mapping = fixture_map.get(match_key) or injury_match_map.get(match_key) or {}
        if not mapping and day_schedule:
            found = find_calendar_fixture(match, day_schedule, LEAGUE_IDS)
            if found:
                fixture = found.get("fixture") or {}
                teams = found.get("teams") or {}
                league = found.get("league") or {}
                mapping = {
                    "fixtureId": fixture.get("id"),
                    "date": fixture.get("date"),
                    "leagueId": league.get("id"),
                    "apiHome": (teams.get("home") or {}).get("name"),
                    "apiAway": (teams.get("away") or {}).get("name"),
                }
                if mapping.get("fixtureId") is not None:
                    fixture_map[match_key] = mapping
        fixture_id = mapping.get("fixtureId") or (match.get("live") or {}).get("fixtureId")
        if fixture_id is None:
            continue
        normalized_absences = []
        for absence in injuries.get(str(fixture_id), []):
            item = dict(absence)
            if same_team(item.get("team"), match.get("home")):
                item["team"] = match.get("home")
            elif same_team(item.get("team"), match.get("away")):
                item["team"] = match.get("away")
            normalized_absences.append(item)
        match["absences"] = normalized_absences
        match["absencesUpdatedAt"] = fetched_at
        match["absencesSource"] = "API-Football"
        attached += 1

    all_absences = []
    for match in data.get("matches") or []:
        for absence in match.get("absences") or []:
            all_absences.append({
                "matchId": str(match.get("id")),
                "home": match.get("home"),
                "away": match.get("away"),
                **absence,
            })
    data["absences"] = all_absences
    data["hasAbsenceData"] = bool(all_absences)
    data["absencesUpdatedAt"] = fetched_at
    return attached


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
        if delta > 0:
            continue
        if str(match.get("status") or "").upper() in {
            "FINISHED", "AWARDED", "CANCELLED", "CANCELED", "POSTPONED", "SUSPENDED"
        }:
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

    if str(status.get("short") or "").upper() in FINISHED_STATUSES:
        # Only the provider's final status may populate the official calendar result.
        if goals.get("home") is not None and goals.get("away") is not None:
            match["status"] = "FINISHED"
            match["hg"] = int(goals["home"])
            match["ag"] = int(goals["away"])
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


def needs_stale_reconciliation(match, now=NOW):
    """True only for past, unresolved fixtures beyond the 150-minute grace period."""
    kickoff = parse_dt(match.get("date"))
    if not kickoff:
        return False
    age = (now - kickoff).total_seconds()
    if not (150 * 60 <= age <= 72 * 60 * 60):
        return False
    status = str(match.get("status") or "").upper()
    live = match.get("live") or {}
    live_status = str(live.get("status") or "").upper()
    official_final = status in {"FINISHED", "AWARDED"} or live_status in FINISHED_STATUSES
    has_final_score = (
        live.get("homeScore") is not None and live.get("awayScore") is not None
    ) or (match.get("hg") is not None and match.get("ag") is not None)
    if official_final and has_final_score:
        return False
    return live_status not in {"SUSP", "INT", "PST", "CANC", "ABD"}


def reconcile_stale_results(data):
    """One daily catch-up for past fixtures whose result/feed is still unresolved.

    Uses one date+league fixture-list request and one combined fixture-details request.
    The same global request budget and category caps apply.
    """
    if cache.get("staleReconcileDate") == TODAY:
        return 0
    now_matches = []
    for match in data.get("matches") or []:
        kickoff = parse_dt(match.get("date"))
        if kickoff and needs_stale_reconciliation(match, NOW):
            now_matches.append((match, kickoff))

    if not now_matches:
        return 0

    league_ids_by_code = {
        "P1": 94, "E0": 39, "SP1": 140, "I1": 135, "D1": 78, "F1": 61,
    }
    groups = {}
    for match, kickoff in now_matches:
        league_id = league_ids_by_code.get(match.get("league"))
        if league_id not in LEAGUE_IDS:
            continue
        local_day = kickoff.astimezone(LISBON).date().isoformat()
        key = (local_day, match.get("league"), league_id)
        groups.setdefault(key, []).append((match, kickoff))

    if not groups:
        return 0
    (day, league_code, league_id), candidates = max(groups.items(), key=lambda item: len(item[1]))

    try:
        schedule = request_json(
            "fixtures",
            {"date": day, "league": league_id, "season": int(day[:4]), "timezone": "Europe/Lisbon"},
            bucket="schedule",
        )
    except BudgetExhausted as error:
        print("Reconciliação de resultados antigos adiada:", error)
        cache["staleReconcileDate"] = TODAY
        cache["staleReconcileAt"] = NOW.isoformat()
        return 0
    except Exception as error:
        print("Falha ao consultar calendário para reconciliação:", str(error)[:180])
        return 0

    mapping_by_fixture = {}
    for match, kickoff in candidates:
        # Reuse an existing fixture ID when an earlier live poll already mapped it.
        old_live = match.get("live") or {}
        known_id = old_live.get("fixtureId")
        if known_id is not None:
            mapping = {
                "fixtureId": known_id,
                "date": match.get("date"),
                "leagueId": league_id,
                "apiHome": match.get("home"),
                "apiAway": match.get("away"),
            }
            mapping_by_fixture[str(known_id)] = (match, mapping)

        found = find_calendar_fixture(match, schedule, LEAGUE_IDS, tolerance_seconds=45 * 60)
        if not found:
            continue
        fixture = found.get("fixture") or {}
        teams = found.get("teams") or {}
        fixture_id = fixture.get("id")
        if fixture_id is None:
            continue
        mapping = {
            "fixtureId": fixture_id,
            "date": fixture.get("date"),
            "leagueId": league_id,
            "apiHome": (teams.get("home") or {}).get("name"),
            "apiAway": (teams.get("away") or {}).get("name"),
        }
        cache["fixtureMap"][str(match.get("id"))] = mapping
        mapping_by_fixture[str(fixture_id)] = (match, mapping)

    if not mapping_by_fixture:
        print(f"Reconciliação {league_code} {day}: nenhum jogo correspondente na API.")
        cache["staleReconcileDate"] = TODAY
        return 0

    ids = sorted(mapping_by_fixture)
    try:
        details = request_json(
            "fixtures",
            {"ids": "-".join(ids)},
            bucket="live",
            timeout=35,
        )
    except BudgetExhausted as error:
        print("Detalhes para confirmar resultados antigos adiados:", error)
        return 0
    except Exception as error:
        print("Falha ao obter detalhes para confirmar resultados:", str(error)[:180])
        return 0

    updated = 0
    finalized = 0
    for row in details:
        fixture_id = str((row.get("fixture") or {}).get("id") or "")
        target = mapping_by_fixture.get(fixture_id)
        if not target:
            continue
        match, mapping = target
        live = apply_fixture_row(row, match, mapping)
        updated += 1
        if str(live.get("status") or "").upper() in FINISHED_STATUSES:
            finalized += 1

    if updated:
        data["liveUpdatedAt"] = NOW.isoformat()
        data["liveSource"] = "API-Football"
    cache["staleReconcileDate"] = TODAY
    cache["staleReconcileAt"] = NOW.isoformat()
    print(
        f"Reconciliação {league_code} {day}: {updated} jogos revistos, "
        f"{finalized} finais confirmados por API-Football."
    )
    return finalized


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
    # Reconciliation and injury snapshots are gated by real match windows.
    stale_finalized = reconcile_stale_results(data) if window else 0
    injuries_updated = fetch_daily_injuries(data)
    attach_cached_injuries(data)
    if not window:
        print("Sem jogos na janela pré-jogo/live; ausências diárias anexadas quando disponíveis.")
        atomic_json(DATA_PATH, data)
        atomic_json(CACHE_PATH, cache)
        print(json.dumps({
            "date": TODAY,
            "windowMatches": 0,
            "staleFinalizedMatches": stale_finalized,
            "injuryRecordsFetched": injuries_updated,
            "dailyRequests": cache.get("dailyRequests", 0),
            "dailyAutomationCap": AUTOMATION_DAILY_LIMIT,
            "providerDailyLimit": 100,
            "remainingSafetyMargin": max(0, 100 - int(cache.get("dailyRequests", 0))),
            "requestCounts": cache.get("requestCounts", {}),
        }, ensure_ascii=False))
        return

    fetch_schedules(window, data)
    map_fixtures(window)
    attach_cached_injuries(data)
    lineup_updates = fetch_pre_match_lineups(window, data)
    live_updates = poll_live_fixtures(window, data)
    attach_cached_injuries(data)

    atomic_json(DATA_PATH, data)
    atomic_json(CACHE_PATH, cache)
    print(json.dumps({
        "date": TODAY,
        "windowMatches": len(window),
        "lineupMatchesUpdated": lineup_updates,
        "liveMatchesUpdated": live_updates,
        "staleFinalizedMatches": stale_finalized,
        "injuryRecordsFetched": injuries_updated,
        "dailyRequests": cache.get("dailyRequests", 0),
        "dailyAutomationCap": AUTOMATION_DAILY_LIMIT,
        "providerDailyLimit": 100,
        "remainingSafetyMargin": max(0, 100 - int(cache.get("dailyRequests", 0))),
        "requestCounts": cache.get("requestCounts", {}),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
