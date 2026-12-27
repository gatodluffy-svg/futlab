"""Helpers for keeping live fixture state honest when fixtures leave the live feed."""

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
