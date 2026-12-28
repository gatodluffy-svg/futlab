#!/usr/bin/env python3
"""Publish recently finished FutLab matches to Supabase with idempotent upserts.

Writes require a server-side SUPABASE_SERVICE_ROLE_KEY. The anon key is deliberately
not used for inserts: public/anon insert policies would let arbitrary visitors poison
the permanent betting-history dataset.
"""
import datetime as dt
import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DATA_PATH = Path("data.json")
STATE_PATH = Path("supabase-history-sync.json")
LOOKBACK = dt.timedelta(days=3)
STATE_RETENTION = dt.timedelta(days=14)
BATCH_SIZE = 50
MAX_BACKFILL_ROWS = 2000
UTC = dt.timezone.utc


def parse_dt(value):
    try:
        stamp = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        return stamp.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def finished(match):
    status = str(match.get("status") or "").upper()
    live_status = str((match.get("live") or {}).get("status") or "").upper()
    final_status = status in {"FINISHED", "AWARDED"} or live_status in {"FT", "AET", "PEN"}
    home = (match.get("live") or {}).get("homeScore")
    away = (match.get("live") or {}).get("awayScore")
    if home is None:
        home = match.get("hg")
    if away is None:
        away = match.get("ag")
    return final_status and isinstance(home, (int, float)) and isinstance(away, (int, float))


def history_row(match):
    live = match.get("live") or {}
    home_score = live.get("homeScore")
    away_score = live.get("awayScore")
    if home_score is None:
        home_score = match.get("hg")
    if away_score is None:
        away_score = match.get("ag")
    stats = live.get("stats") or []
    player_ratings = live.get("playerRatings") or match.get("playerRatings") or []
    lineups = match.get("lineups") or live.get("lineups") or []
    return {
        "match_id": str(match.get("id")),
        "league_code": match.get("league"),
        "kickoff": match.get("date"),
        "home_team": match.get("home"),
        "away_team": match.get("away"),
        "status": live.get("status") or match.get("status"),
        "home_score": int(home_score),
        "away_score": int(away_score),
        "result": {
            "home": int(home_score),
            "away": int(away_score),
            "halfTimeHome": match.get("hth"),
            "halfTimeAway": match.get("hta"),
        },
        "statistics": stats,
        "events": live.get("events") or [],
        "lineups": lineups,
        "player_ratings": player_ratings,
        "closing_odds": match.get("odds"),
        "analysis_notes": match.get("analysisNotes") or {
            "recordedAutomatically": True,
            "lineupsAvailable": bool(lineups),
            "playerRatingsAvailable": bool(player_ratings),
            "oddsAvailable": bool(match.get("odds")),
        },
        "closed_at": live.get("updatedAt") or match.get("updatedAt") or match.get("date"),
    }


def fingerprint(row):
    serialized = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def request_upsert(url, key, rows):
    endpoint = url.rstrip("/") + "/rest/v1/futlab_match_history?on_conflict=match_id"
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
        method="POST",
        headers={
            "apikey": key,
            "Authorization": "Bearer " + key,
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=35) as response:
            return response.status
    except urllib.error.HTTPError as error:
        detail = error.read(800).decode("utf-8", "replace")
        raise RuntimeError(f"Supabase HTTP {error.code}: {detail}") from error


def atomic_write(path, data):
    fd, temp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def run(data, state, now, url, service_key, backfill_season=None, force_backfill=False):
    if not url or not service_key:
        return 0, state, "SUPABASE_SERVICE_ROLE_KEY em falta; não foi feita escrita pública insegura."

    state = state if isinstance(state, dict) else {}
    sent = state.setdefault("sent", {})
    backfilled = state.setdefault("backfilledSeasons", {})
    season_start = None
    season_key = None
    if backfill_season is not None:
        try:
            season = int(backfill_season)
            current_season = int(data.get("currentSeason"))
        except (TypeError, ValueError):
            raise ValueError("Backfill requer uma época numérica e data.json.currentSeason válido.")
        if season != current_season:
            raise ValueError(
                f"Backfill bloqueado: época pedida {season} difere de data.json.currentSeason {current_season}."
            )
        season_key = str(season)
        if backfilled.get(season_key) and not force_backfill:
            return 0, state, f"Backfill da época {season} já concluído; nenhuma escrita repetida."
        season_start = dt.datetime(season, 7, 1, tzinfo=UTC)
    else:
        cutoff = now - LOOKBACK

    pending = []
    eligible_count = 0
    for match in data.get("matches") or []:
        kickoff = parse_dt(match.get("date"))
        if not kickoff or kickoff > now or not finished(match):
            continue
        if season_start is not None:
            if kickoff < season_start:
                continue
        elif kickoff < cutoff:
            continue
        row = history_row(match)
        match_id = row["match_id"]
        if not match_id or match_id == "None":
            continue
        eligible_count += 1
        digest = fingerprint(row)
        old = sent.get(match_id) or {}
        if force_backfill or old.get("fingerprint") != digest:
            pending.append((match_id, digest, row, kickoff))

    if season_start is not None and eligible_count > MAX_BACKFILL_ROWS:
        raise RuntimeError(
            f"Backfill travado por segurança: {eligible_count} jogos excede o limite {MAX_BACKFILL_ROWS}."
        )

    # Drop only tiny hash metadata older than the retention window; actual records stay in Supabase.
    sent = {
        key: value for key, value in sent.items()
        if parse_dt(value.get("kickoff")) and parse_dt(value.get("kickoff")) >= now - STATE_RETENTION
    }

    published = 0
    for start in range(0, len(pending), BATCH_SIZE):
        batch = pending[start:start + BATCH_SIZE]
        request_upsert(url, service_key, [entry[2] for entry in batch])
        for match_id, digest, _, kickoff in batch:
            sent[match_id] = {"fingerprint": digest, "kickoff": kickoff.isoformat()}
            published += 1

    state["sent"] = sent
    state["lastSuccessfulSyncAt"] = now.isoformat()
    if season_key is not None:
        backfilled[season_key] = {
            "completedAt": now.isoformat(),
            "eligibleMatches": eligible_count,
            "upsertedMatches": published,
        }
        scope = f"época {season_key}"
    else:
        scope = "últimos 3 dias"
    return published, state, (
        f"{published} registos finais enviados/atualizados na Supabase; "
        f"{eligible_count} jogos elegíveis em {scope}; "
        f"{len(pending)} registos novos ou alterados."
    )


def main():
    url = os.environ.get("SUPABASE_URL", "").strip()
    anon_key = os.environ.get("SUPABASE_ANON_KEY", "").strip()
    service_key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not DATA_PATH.exists():
        raise SystemExit("data.json em falta.")
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    try:
        state = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not service_key:
        if url and anon_key:
            print("Supabase configurada com anon key, mas sem service key: a escrita foi bloqueada por segurança.")
        else:
            print("Supabase não configurada; nenhuma escrita efetuada.")
        return
    now = dt.datetime.now(UTC)
    backfill_season = os.environ.get("SUPABASE_BACKFILL_SEASON", "").strip() or None
    force_backfill = os.environ.get("SUPABASE_BACKFILL_FORCE", "").strip() == "1"
    published, state, message = run(
        data, state, now, url, service_key,
        backfill_season=backfill_season,
        force_backfill=force_backfill,
    )
    atomic_write(STATE_PATH, state)
    print(message)


if __name__ == "__main__":
    main()
