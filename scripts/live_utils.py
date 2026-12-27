"""Helpers for keeping live fixture state honest when fixtures leave the live feed."""
import datetime
import re
import unicodedata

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
_GENERIC = frozenset("fc afc cf sc ac as ss ssc rc rcd cd ud sd ca gd us club clube de da do del la le "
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
