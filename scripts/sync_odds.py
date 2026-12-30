#!/usr/bin/env python3
"""Low-frequency The Odds API sync: at most three calls per Lisbon day."""
import datetime as dt
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

try:
    from .live_utils import same_team
except ImportError:
    from live_utils import same_team

KEY = os.environ.get("ODDAPI_KEY", "").strip()
BASE = "https://api.the-odds-api.com/v4/sports"
DATA_PATH = Path("data.json")
CACHE_PATH = Path("odds-cache.json")
LISBON = ZoneInfo("Europe/Lisbon")
UTC = dt.timezone.utc
NOW = dt.datetime.now(UTC)
TODAY = NOW.astimezone(LISBON).date().isoformat()
MAX_CALLS_PER_DAY = 3
MAX_CREDITS_PER_DAY = 6
REGION = "eu"
MARKETS = "h2h,totals"
SUPPORTED = {
    "P1": "soccer_portugal_primeira_liga",
    "E0": "soccer_epl",
    "SP1": "soccer_spain_la_liga",
    "I1": "soccer_italy_serie_a",
    "D1": "soccer_germany_bundesliga",
    "F1": "soccer_france_ligue_one",
}


def parse_dt(value):
    try:
        result = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if result.tzinfo is None:
            result = result.replace(tzinfo=UTC)
        return result.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def local_day(value):
    moment = parse_dt(value)
    return moment.astimezone(LISBON).date().isoformat() if moment else None


def read_json(path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else default
    except (OSError, ValueError):
        return default


def atomic_write(path, data):
    fd, temp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def active_leagues(data):
    counts = {}
    for match in data.get("matches") or []:
        code = match.get("league")
        if code not in SUPPORTED or local_day(match.get("date")) != TODAY:
            continue
        if str(match.get("status") or "").upper() in {"FINISHED", "AWARDED", "CANCELLED", "POSTPONED"}:
            continue
        counts[code] = counts.get(code, 0) + 1
    return counts


def select_league(active, already_called, day=TODAY):
    candidates = [code for code in SUPPORTED if active.get(code, 0) and code not in already_called]
    if not candidates:
        return None
    rotation = dt.date.fromisoformat(day).toordinal() % len(SUPPORTED)
    order = list(SUPPORTED)
    order = order[rotation:] + order[:rotation]
    rank = {code: index for index, code in enumerate(order)}
    return sorted(candidates, key=lambda code: (-active.get(code, 0), rank[code]))[0]


def evening_refresh_window(now):
    """The evening call is reserved for matches about to start, not league rotation."""
    moment = now.astimezone(UTC)
    return moment.hour == 19 and moment.minute <= 35


def select_evening_league(active, data, now, day=TODAY, lookahead_seconds=4 * 60 * 60):
    """Choose the league with the most kickoffs in the next four hours, even if queried earlier."""
    upcoming = {}
    for match in (data or {}).get("matches") or []:
        code = match.get("league")
        if code not in active or local_day(match.get("date")) != day:
            continue
        status = str(match.get("status") or "").upper()
        if status in {"FINISHED", "AWARDED", "CANCELLED", "POSTPONED"}:
            continue
        kickoff = parse_dt(match.get("date"))
        if not kickoff:
            continue
        delta = (kickoff - now).total_seconds()
        if 0 <= delta <= lookahead_seconds:
            record = upcoming.setdefault(code, {"count": 0, "first": delta})
            record["count"] += 1
            record["first"] = min(record["first"], delta)

    if not upcoming:
        return None
    rotation = dt.date.fromisoformat(day).toordinal() % len(SUPPORTED)
    order = list(SUPPORTED)
    order = order[rotation:] + order[:rotation]
    rank = {code: index for index, code in enumerate(order)}
    return min(
        upcoming,
        key=lambda code: (-upcoming[code]["count"], upcoming[code]["first"], rank[code]),
    )


def fetch_odds(sport_key):
    query = urllib.parse.urlencode({
        "apiKey": KEY,
        "regions": REGION,
        "markets": MARKETS,
        "oddsFormat": "decimal",
        "dateFormat": "iso",
    })
    request = urllib.request.Request(
        f"{BASE}/{sport_key}/odds?{query}",
        headers={"Accept": "application/json", "User-Agent": "FutLab/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            payload = json.loads(response.read().decode("utf-8"))
            headers = {key.lower(): value for key, value in response.headers.items()}
    except urllib.error.HTTPError as error:
        # Even a failed call is recorded as an attempt; do not loop/retry.
        headers = {key.lower(): value for key, value in (error.headers.items() if error.headers else [])}
        raise RuntimeError(f"The Odds API HTTP {error.code}; remaining={headers.get('x-requests-remaining', 'n/a')}") from error
    if not isinstance(payload, list):
        raise RuntimeError("The Odds API returned an unexpected response.")
    return payload, headers


def compact_markets(bookmaker):
    markets = {}
    for market in bookmaker.get("markets") or []:
        key = market.get("key")
        if key == "h2h":
            outcomes = [
                {"name": item.get("name"), "price": item.get("price")}
                for item in market.get("outcomes") or []
                if item.get("name") and isinstance(item.get("price"), (int, float))
            ]
        elif key == "totals":
            outcomes = [
                {"name": item.get("name"), "price": item.get("price"), "point": item.get("point")}
                for item in market.get("outcomes") or []
                if item.get("name") and isinstance(item.get("price"), (int, float))
                and item.get("point") is not None
                and abs(float(item["point"]) - 2.5) <= 0.001
            ]
        else:
            continue
        if outcomes:
            markets[key] = {"lastUpdate": market.get("last_update"), "outcomes": outcomes}
    return markets


def bookmaker_priority(bookmaker):
    """Keep Betclic variants ahead of other bookmakers in the compact snapshot."""
    key = str(bookmaker.get("key") or "").strip().lower()
    title = str(bookmaker.get("title") or "").strip().lower()
    if key == "betclic_pt":
        return 0
    if key == "betclic":
        return 1
    if key == "betclic_fr":
        return 2
    if "betclic" in key or "betclic" in title:
        return 3
    return 10


def compact_event(event, sport_key, fetched_at):
    books = []
    ordered_books = sorted(event.get("bookmakers") or [], key=bookmaker_priority)
    for bookmaker in ordered_books[:12]:
        markets = compact_markets(bookmaker)
        if markets:
            books.append({
                "key": bookmaker.get("key"),
                "title": bookmaker.get("title"),
                "lastUpdate": bookmaker.get("last_update"),
                "markets": markets,
            })
    if not books:
        return None
    return {
        "source": "The Odds API",
        "eventId": event.get("id"),
        "sportKey": sport_key,
        "commenceTime": event.get("commence_time"),
        "updatedAt": fetched_at,
        "region": REGION,
        "bookmakers": books,
    }


def match_event(event, matches, league_code):
    event_time = parse_dt(event.get("commence_time"))
    if not event_time:
        return None
    candidates = []
    for match in matches:
        if match.get("league") != league_code:
            continue
        if local_day(match.get("date")) != TODAY:
            continue
        if not same_team(match.get("home"), event.get("home_team")):
            continue
        if not same_team(match.get("away"), event.get("away_team")):
            continue
        kickoff = parse_dt(match.get("date"))
        if not kickoff:
            continue
        delta = abs((kickoff - event_time).total_seconds())
        # Bookmaker start times may differ slightly from the competition calendar.
        if delta <= 4 * 60 * 60:
            candidates.append((delta, match))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None


def run(data=None, cache=None, now=NOW, fetcher=fetch_odds):
    """Run at most one Odds API call; state makes the daily three-call cap durable."""
    global TODAY
    current_day = now.astimezone(LISBON).date().isoformat()
    TODAY = current_day
    data = data if isinstance(data, dict) else read_json(DATA_PATH, {})
    cache = cache if isinstance(cache, dict) else read_json(CACHE_PATH, {})
    if cache.get("quotaDate") != current_day:
        cache = {
            "quotaDate": current_day,
            "calls": [],
            "creditsUsed": 0,
            "monthlyEstimate": None,
        }
    cache.setdefault("calls", [])
    if len(cache["calls"]) >= MAX_CALLS_PER_DAY:
        print("The Odds API: limite de três chamadas diárias atingido; zero pedidos.")
        return data, cache
    if int(cache.get("creditsUsed", 0) or 0) >= MAX_CREDITS_PER_DAY:
        print("The Odds API: orçamento interno de seis créditos diários atingido; zero pedidos.")
        return data, cache

    active = active_leagues(data)
    if not active:
        print("The Odds API: sem jogos das ligas acompanhadas hoje; zero pedidos.")
        return data, cache

    # Legacy successful calls did not record matchesUpdated. Permit exactly one
    # recovery call for such a league; newly recorded calls (including zero matches)
    # are not retried. The global three-call ceiling remains authoritative.
    already_called = set()
    for entry in cache["calls"]:
        if not isinstance(entry, dict):
            continue
        league = entry.get("league")
        if not league:
            continue
        if entry.get("status") != "success" or entry.get("recovery") or "matchesUpdated" in entry:
            already_called.add(league)
    evening_refresh = evening_refresh_window(now)
    if evening_refresh:
        league_code = select_evening_league(active, data, now, current_day)
        if not league_code:
            print("The Odds API: sem jogos acompanhados nas próximas quatro horas; zero pedidos no refresh da tarde.")
            return data, cache
    else:
        league_code = select_league(active, already_called, current_day)
        if not league_code:
            print("The Odds API: todas as ligas ativas de hoje já foram consultadas; zero pedidos.")
            return data, cache

    sport_key = SUPPORTED[league_code]
    recovery = any(
        isinstance(entry, dict)
        and entry.get("league") == league_code
        and entry.get("status") == "success"
        and "matchesUpdated" not in entry
        for entry in cache["calls"]
    )
    attempt = {
        "league": league_code, "sportKey": sport_key, "at": now.isoformat(),
        "status": "attempted", "recovery": recovery,
        "slot": "evening-refresh" if evening_refresh else "league-rotation",
    }
    # Persist the attempt before making the request, so retries cannot exceed the hard cap.
    cache["calls"].append(attempt)
    payload, headers = fetcher(sport_key)
    cost = int(headers.get("x-requests-last", 0) or 0)
    remaining = headers.get("x-requests-remaining")
    used = headers.get("x-requests-used")
    cache["creditsUsed"] = int(cache.get("creditsUsed", 0) or 0) + cost
    attempt.update({
        "status": "success",
        "credits": cost,
        "remaining": int(remaining) if str(remaining).isdigit() else None,
        "providerUsed": int(used) if str(used).isdigit() else None,
    })

    fetched_at = now.isoformat()
    attached = 0
    for event in payload:
        if local_day(event.get("commence_time")) != current_day:
            continue
        match = match_event(event, data.get("matches") or [], league_code)
        if not match:
            continue
        compact = compact_event(event, sport_key, fetched_at)
        if compact:
            match["odds"] = compact
            attached += 1

    attempt["matchesUpdated"] = attached
    attempt["eventsReturned"] = len(payload)
    data["oddsUpdatedAt"] = fetched_at
    data["oddsSource"] = "The Odds API"
    data["oddsToday"] = {
        "league": league_code,
        "sportKey": sport_key,
        "eventsReturned": len(payload),
        "matchesUpdated": attached,
        "creditsLastCall": cost,
        "creditsUsedToday": cache["creditsUsed"],
        "providerCreditsRemaining": attempt.get("remaining"),
    }
    print(
        f"Odds {league_code}: {attached} jogos ligados · "
        f"{cost} créditos nesta chamada · {cache['creditsUsed']} usados hoje · "
        f"{len(cache['calls'])}/{MAX_CALLS_PER_DAY} chamadas."
    )
    return data, cache


def main():
    if not KEY:
        print("ODDAPI_KEY ausente; Odds API desativada sem pedidos.")
        return
    if not DATA_PATH.exists():
        raise SystemExit("data.json em falta.")
    data = read_json(DATA_PATH, {})
    cache = read_json(CACHE_PATH, {})
    try:
        data, cache = run(data, cache)
    except Exception as error:
        # The attempt is retained and persisted so a failed request cannot be retried
        # repeatedly and accidentally exhaust the monthly allowance.
        print("Falha na recolha de odds:", str(error)[:200])
        if cache.get("quotaDate") != TODAY:
            cache = {"quotaDate": TODAY, "calls": [], "creditsUsed": 0}
        calls = cache.setdefault("calls", [])
        if not calls or calls[-1].get("at") != NOW.isoformat():
            if len(calls) < MAX_CALLS_PER_DAY:
                calls.append({"league": "failed", "at": NOW.isoformat(), "status": "failed"})
    atomic_write(DATA_PATH, data)
    atomic_write(CACHE_PATH, cache)


if __name__ == "__main__":
    main()
