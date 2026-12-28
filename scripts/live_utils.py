"""Helpers for keeping live fixture state honest when fixtures leave the live feed."""
import datetime
import re
import unicodedata
from collections import defaultdict

ACTIVE_LIVE_STATUSES = frozenset({"1H", "HT", "2H", "ET", "BT", "LIVE", "P", "SUSP", "INT"})


def mark_missing_live_matches(data, active_fixture_ids, retired_at):
    """Mark previously live matches absent from a successful live poll as stale.

    This deliberately does not call them finished: absence from the live feed
    does not prove a final whistle, and the last confirmed score is preserved.
    """
    active = {str(value) for value in active_fixture_ids if value is not None}
    retired = 0
    for match in data.get("matches", []):
        live = match.get("live")
        if not isinstance(live, dict):
            continue
        fixture_id = str(live.get("fixtureId") or "")
        status = str(live.get("status") or "").upper()
        if not fixture_id or fixture_id in active or status not in ACTIVE_LIVE_STATUSES:
            continue
        live["status"] = "STALE"
        live["statusLong"] = "Fora do feed em direto; último marcador preservado, resultado final não confirmado."
        live["staleAt"] = retired_at
        retired += 1
    return retired



def store_fixture_stats(cache, fixture_id, stats, fetched_at):
    """Persist a successful fixture-statistics response and return its new record."""
    cache.setdefault("fixtureStats", {})[str(fixture_id)] = {
        "attemptedAt": fetched_at,
        "fetchedAt": fetched_at,
        "data": stats,
    }
    return cache["fixtureStats"][str(fixture_id)]

# Ligas seguidas, pelos ids da API-Sports.
LEAGUE_IDS = frozenset({39, 140, 135, 78, 61, 94})
_ALIASES = {"inter": "internazionale", "wolves": "wolverhampton",
            "sporting cp": "sportingcp", "sporting de portugal": "sportingcp"}
_GENERIC = frozenset("fc afc cf cs sc ac as ss ssc rc rcd cd ud sd ca gd us club clube de da do del la le "
                     "real sporting calcio futbol football sv tsg vfl vfb 1".split())


def team_tokens(name):
    text = unicodedata.normalize("NFKD", str(name or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text).strip()
    text = _ALIASES.get(text, text)
    tokens = {_ALIASES.get(t, t) for t in text.split()}
    if {"sporting", "portugal"} <= set(text.split()):
        tokens = {"sportingcp"}
    return (tokens - _GENERIC) or tokens


def same_team(a, b):
    return bool(team_tokens(a) & team_tokens(b))


def in_match_window(matches, now):
    """Há algum jogo a começar (10 min) ou que possa ainda estar a decorrer (3 h)?"""
    for match in matches:
        try:
            start = datetime.datetime.fromisoformat(str(match.get("date")).replace("Z", "+00:00"))
            delta = (start - now).total_seconds()
        except (TypeError, ValueError):
            continue
        if -3 * 3600 <= delta <= 600:
            return True
    return False


def with_calendar_names(rows, match, live_home, live_away):
    """Cópia das linhas com o nome da equipa tal como aparece no calendário."""
    names = {live_home: match.get("home"), live_away: match.get("away")}
    return [{**row, "team": names.get(row.get("team"), row.get("team"))} for row in rows or []]


def normalize_injuries(rows):
    """Agrupa ausências / dúvidas de /injuries por ID de fixture sem inventar campos."""
    by_fixture = defaultdict(list)
    for row in rows or []:
        fixture_id = (row.get("fixture") or {}).get("id")
        player = row.get("player") or {}
        team = row.get("team") or {}
        player_name = player.get("name") or row.get("playerName")
        if fixture_id is None or not player_name:
            continue
        item = {
            "playerId": player.get("id"),
            "player": player_name,
            "team": team.get("name"),
            "type": player.get("type") or row.get("type"),
            "reason": player.get("reason") or row.get("reason"),
        }
        by_fixture[str(fixture_id)].append({
            key: value for key, value in item.items() if value is not None and value != ""
        })
    return dict(by_fixture)


def _calendar_side(api_team_name, match, live_home, live_away):
    if same_team(api_team_name, live_home):
        return "home", match.get("home")
    if same_team(api_team_name, live_away):
        return "away", match.get("away")
    return None, api_team_name


def _rating(value):
    try:
        number = float(value)
        return number if 0 <= number <= 10 else None
    except (TypeError, ValueError):
        return None


def normalize_fixture_details(details, match, live_home, live_away):
    """Normaliza a resposta de /fixtures?id para o formato público do FutLab."""
    details = details if isinstance(details, dict) else {}
    stats = []
    for team_row in details.get("statistics") or []:
        api_name = (team_row.get("team") or {}).get("name")
        _, calendar_name = _calendar_side(api_name, match, live_home, live_away)
        values = {"team": calendar_name}
        for item in team_row.get("statistics") or []:
            kind = str(item.get("type") or "").lower()
            value = item.get("value")
            if isinstance(value, str) and value.endswith("%"):
                value = value[:-1]
            try:
                value = float(value) if value is not None else None
            except (TypeError, ValueError):
                value = None
            if "corner" in kind:
                values["corners"] = value
            elif "total shots" in kind:
                values["shotsTotal"] = value
            elif "shots on goal" in kind:
                values["shotsOnTarget"] = value
            elif "possession" in kind:
                values["possession"] = value
            elif "yellow cards" in kind:
                values["yellowCards"] = value
            elif "red cards" in kind:
                values["redCards"] = value
        stats.append(values)

    player_ratings = []
    ratings_by_id = {}
    for team_row in details.get("players") or []:
        api_name = (team_row.get("team") or {}).get("name")
        _, calendar_name = _calendar_side(api_name, match, live_home, live_away)
        for player_row in team_row.get("players") or []:
            player = player_row.get("player") or {}
            performance = (player_row.get("statistics") or [{}])[0]
            games = performance.get("games") or {}
            entry = {
                "id": player.get("id"),
                "name": player.get("name"),
                "team": calendar_name,
                "number": games.get("number"),
                "position": games.get("position"),
                "minutes": games.get("minutes"),
                "rating": _rating(games.get("rating")),
                "substitute": games.get("substitute"),
            }
            if entry["id"] is not None:
                ratings_by_id[str(entry["id"])] = entry
            player_ratings.append(entry)

    lineups = []
    for lineup_row in details.get("lineups") or []:
        team = lineup_row.get("team") or {}
        side, calendar_name = _calendar_side(team.get("name"), match, live_home, live_away)
        if side is None:
            continue

        def lineup_players(key):
            result = []
            for row in lineup_row.get(key) or []:
                player = dict(row.get("player") or {})
                rating = ratings_by_id.get(str(player.get("id")), {})
                result.append({
                    "id": player.get("id"),
                    "name": player.get("name"),
                    "number": player.get("number"),
                    "position": player.get("pos"),
                    "grid": player.get("grid"),
                    "rating": rating.get("rating"),
                    "minutes": rating.get("minutes"),
                    "substitute": rating.get("substitute"),
                })
            return result

        coach = lineup_row.get("coach") or {}
        lineups.append({
            "side": side,
            "team": calendar_name,
            "teamId": team.get("id"),
            "logo": team.get("logo"),
            "colors": team.get("colors"),
            "formation": lineup_row.get("formation"),
            "coach": coach.get("name"),
            "startXI": lineup_players("startXI"),
            "substitutes": lineup_players("substitutes"),
        })

    return {
        "stats": stats,
        "lineups": lineups,
        "players": player_ratings,
    }


def lineup_checkpoint(start, current, checks=None):
    """Return one of the requested pre-kickoff checkpoints, only once each."""
    checks = checks if isinstance(checks, dict) else {}
    delta = (start - current).total_seconds()
    if 0 < delta <= 15 * 60 and not checks.get("15"):
        return "15"
    if 15 * 60 < delta <= 40 * 60 and not checks.get("40"):
        return "40"
    return None


def find_calendar_fixture(match, fixtures, allowed_leagues, tolerance_seconds=20 * 60):
    """Match one Football-Data fixture to an API-Football fixture by league, teams and kickoff."""
    match_date = match.get("date")
    try:
        target = datetime.datetime.fromisoformat(str(match_date).replace("Z", "+00:00"))
        if target.tzinfo is None:
            target = target.replace(tzinfo=datetime.timezone.utc)
        target = target.astimezone(datetime.timezone.utc)
    except (TypeError, ValueError):
        return None

    candidates = []
    for row in fixtures or []:
        league_id = (row.get("league") or {}).get("id")
        if league_id not in allowed_leagues:
            continue
        teams = row.get("teams") or {}
        home = (teams.get("home") or {}).get("name")
        away = (teams.get("away") or {}).get("name")
        if not same_team(match.get("home"), home) or not same_team(match.get("away"), away):
            continue
        fixture = row.get("fixture") or {}
        try:
            kickoff = datetime.datetime.fromisoformat(str(fixture.get("date") or "").replace("Z", "+00:00"))
            if kickoff.tzinfo is None:
                kickoff = kickoff.replace(tzinfo=datetime.timezone.utc)
            kickoff = kickoff.astimezone(datetime.timezone.utc)
        except (TypeError, ValueError):
            continue
        diff = abs((kickoff - target).total_seconds())
        if diff <= tolerance_seconds and fixture.get("id") is not None:
            candidates.append((diff, row))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None
