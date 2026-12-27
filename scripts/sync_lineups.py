"""Onzes iniciais perto da hora dos jogos (PitchAPI). Escreve lineups.json.

Uso: python3 scripts/sync_lineups.py [--watch]
--watch: reavalia onzes em intervalos limitados pela proximidade do jogo, e publica só quando necessário.
"""
import datetime as dt, json, os, subprocess, sys, time, urllib.error, urllib.request
from pathlib import Path

BASE = "https://api.pitchapi.dev/v1"
KEY = os.environ.get("PITCHAPI", "").strip()
OUT = Path("lineups.json")
RECENT = 5                       # jogos usados para saber quem costuma ser titular
HOT_BEFORE = dt.timedelta(hours=4)
HOT_AFTER = dt.timedelta(minutes=20)
SOON = dt.timedelta(hours=36)    # onzes previstos, atualizados com menos frequência
SHOW_AFTER = dt.timedelta(hours=4)
MAX_SECONDS = 2 * 3600 + 50 * 60
REFRESH_FAR = dt.timedelta(minutes=30)       # jogos a mais de 90 minutos
REFRESH_NEAR = dt.timedelta(minutes=10)      # jogos entre 20 e 90 minutos
REFRESH_KICKOFF = dt.timedelta(minutes=5)    # últimos 20 minutos e início do jogo

now = lambda: dt.datetime.now(dt.timezone.utc)

def parse(value):
    return dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))

def api(path):
    req = urllib.request.Request(BASE + path, headers={"X-API-KEY": KEY, "User-Agent": "FutLab/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=35) as res:
            data = json.loads(res.read()).get("data")
        time.sleep(0.2)
        return data
    except urllib.error.HTTPError as exc:
        if exc.code == 429:
            try:
                wait = int(exc.headers.get("Retry-After", "120"))
            except (TypeError, ValueError):
                wait = 120
            wait = max(60, min(wait, 3600))
            print(f"PitchAPI {path}: HTTP 429; a respeitar Retry-After durante {wait}s.")
            time.sleep(wait)
            return None
        if exc.code in (400, 403, 404, 422):
            print(f"PitchAPI {path}: HTTP {exc.code}; endpoint sem resposta utilizável.")
            return None
        print(f"PitchAPI {path}: HTTP {exc.code}")
    except Exception as exc:
        print(f"PitchAPI {path}: {exc}")
    return None

def side(raw):
    raw = raw or {}
    return {"formation": raw.get("formation"), "confirmed": bool(raw.get("confirmed")),
            "type": raw.get("lineup_type"),
            "starters": [{"id": p.get("player_id"), "name": p.get("name"), "shirt": p.get("shirt_number")}
                         for p in raw.get("starters") or []]}

def load(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return default

def validate_pitchapi_cache(cache):
    """Fail closed instead of treating a missing Actions cache as zero fixtures."""
    if not isinstance(cache, dict):
        raise RuntimeError("Cache pitchapi-data.json em falta ou inválida.")
    matches = cache.get("matches")
    teams = cache.get("teams")
    profiles = cache.get("playerProfiles")
    counts = (
        len(matches) if isinstance(matches, dict) else 0,
        len(teams) if isinstance(teams, dict) else 0,
        len(profiles) if isinstance(profiles, dict) else 0,
    )
    if counts[0] < 500 or counts[1] < 100 or counts[2] < 1000:
        raise RuntimeError(
            "Cache PitchAPI incompleta: "
            f"{counts[0]} jogos, {counts[1]} equipas, {counts[2]} perfis."
        )
    return cache


def quota_pause_active(cache, at=None):
    """Return True while the full PitchAPI cache is marked as quota-paused."""
    raw = (cache or {}).get("quotaPauseUntil")
    if not raw:
        return False
    try:
        until = parse(raw)
        if until.tzinfo is None:
            until = until.replace(tzinfo=dt.timezone.utc)
        current = at or now()
        if current.tzinfo is None:
            current = current.replace(tzinfo=dt.timezone.utc)
        return current < until
    except (TypeError, ValueError):
        return False



def lineup_refresh_interval(start_delta):
    """Minimum wait between unconfirmed lineup requests for the same fixture."""
    if start_delta > dt.timedelta(minutes=90):
        return REFRESH_FAR
    if start_delta > dt.timedelta(minutes=20):
        return REFRESH_NEAR
    return REFRESH_KICKOFF


def should_refresh_lineup(entry, start, at=None):
    """Rate-limit lineup refreshes while keeping confirmed lineups immutable."""
    current = at or now()
    if not isinstance(entry, dict):
        return True
    confirmed = bool((entry.get("home") or {}).get("confirmed")) and bool(
        (entry.get("away") or {}).get("confirmed")
    )
    if confirmed:
        return False

    try:
        checked_at = parse(entry.get("checkedAt")) if entry.get("checkedAt") else None
        if checked_at and checked_at.tzinfo is None:
            checked_at = checked_at.replace(tzinfo=dt.timezone.utc)
    except (TypeError, ValueError):
        checked_at = None

    elapsed = current - checked_at if checked_at else None
    stale = elapsed is None or elapsed > dt.timedelta(hours=3) or elapsed < -dt.timedelta(minutes=5)
    hot = -HOT_AFTER <= start - current <= HOT_BEFORE
    if not (hot or (stale and start > current)):
        return False
    if elapsed is None or elapsed < dt.timedelta(0):
        return True
    return elapsed >= lineup_refresh_interval(start - current)


def lineup_entry_from_cache(fixture, cache_updated_at=None):
    """Convert a cached PitchAPI predicted/confirmed lineup into the app shape."""
    details = fixture.get("details") or {}
    raw = details.get("lineups")
    if not isinstance(raw, dict):
        return None
    home_raw, away_raw = raw.get("home"), raw.get("away")
    if not isinstance(home_raw, dict) or not isinstance(away_raw, dict):
        return None
    timestamp = fixture.get("lineupFetched") or fixture.get("lastFetched") or cache_updated_at
    if not timestamp:
        return None
    return {
        "league": fixture.get("_futlab_league") or fixture.get("league"),
        "time_utc": fixture.get("time_utc"),
        "homeName": (fixture.get("home_team") or {}).get("name"),
        "awayName": (fixture.get("away_team") or {}).get("name"),
        "home": side(home_raw),
        "away": side(away_raw),
        "checkedAt": timestamp,
        "source": "PitchAPI cache",
    }


def fixtures_from_cache(cache=None):
    cache = validate_pitchapi_cache(cache if cache is not None else load("pitchapi-data.json", None))
    records = cache["matches"]
    out = []
    for mid, match in records.items():
        if match.get("time_utc") and (match.get("home_team") or {}).get("id") and (match.get("away_team") or {}).get("id"):
            out.append({**match, "id": mid})
    return out

def finished_fixtures(league_names):
    """Jogos terminados das ligas pedidas, do mais recente para o mais antigo."""
    ids = {"Premier League": "l_4WFCIZ", "La Liga": "l_0ErfuF", "Serie A": "l_0ALvwF",
           "Bundesliga": "l_1Isor4", "Ligue 1": "l_3FJFUl", "Liga Portugal": "l_4QexZg"}
    # Por id: há várias ligas com o mesmo nome (várias "Premier League", "Serie A", etc.).
    by_id = {x.get("id"): x for x in load("pitchapi-leagues.json", {}).get("leagues", [])}
    out = []
    for name in league_names:
        seasons = (by_id.get(ids.get(name)) or {}).get("seasons") or []
        if not seasons:
            continue
        data = api(f"/leagues/{ids[name]}/matches?season={seasons[-1]}&status=all")
        rows = data if isinstance(data, list) else (data or {}).get("matches", [])
        out += [m for m in rows if str(m.get("status", "")).lower() == "finished" and m.get("time_utc")]
    return sorted(out, key=lambda m: m["time_utc"], reverse=True)

def update_history(history, matches, allow_api=True):
    """Guarda os titulares dos últimos jogos; não chama a API durante pausa de quota."""
    if not allow_api:
        print("PitchAPI em pausa por quota: histórico dos titulares mantido sem novos pedidos.")
        return

    """Guarda os titulares dos últimos jogos de cada equipa que vai jogar."""
    today = now().date().isoformat()
    need = {}
    for m in matches:
        for key in ("home_team", "away_team"):
            tid = m[key]["id"]
            if history.get(tid, {}).get("checked") not in (today, f"{today}T{now().hour}"):
                need[tid] = m.get("league")
    if not need:
        return
    finished = finished_fixtures(sorted(set(need.values())))
    seen = {}
    for tid in need:
        old = {g["id"]: g for g in history.get(tid, {}).get("games", [])}
        games = []
        mine = [f for f in finished if tid in ((f.get("home_team") or {}).get("id"), (f.get("away_team") or {}).get("id"))]
        for f in mine[:RECENT]:
            if f["id"] in old:
                games.append(old[f["id"]])
                continue
            if f["id"] not in seen:
                seen[f["id"]] = api(f"/matches/{f['id']}/lineups")
            raw = seen[f["id"]] or {}
            which = "home" if (f.get("home_team") or {}).get("id") == tid else "away"
            starters = side(raw.get(which))["starters"]
            if len(starters) != 11:
                print(f"  histórico {tid} {f['id']} {f['time_utc'][:10]}: {len(starters)} titulares; "
                      f"campos={sorted((raw.get(which) or {}).keys())}")
            if len(starters) == 11:
                games.append({"id": f["id"], "date": f["time_utc"], "starters": [[p["id"], p["name"]] for p in starters]})
        if len(games) < 3:
            print(f"  histórico {tid}: {len(mine)} jogos terminados, {len(games)} com onze")
        # sem dados suficientes, volta a tentar no ciclo seguinte à próxima hora
        history[tid] = {"checked": today if len(games) >= 3 else f"{today}T{now().hour}", "games": games}

def retain_history_for_window(history, fixtures):
    """Keep prior team history when no upcoming fixture is in the watch window.

    With fixtures present, retain only the teams needed for those fixtures.
    An empty window is not evidence that stored historical lineups are invalid.
    """
    if not fixtures:
        return history
    keep = {
        str((fixture.get(key) or {}).get("id"))
        for fixture in fixtures
        for key in ("home_team", "away_team")
        if (fixture.get(key) or {}).get("id") is not None
    }
    return {team_id: entry for team_id, entry in history.items() if team_id in keep}


def regulars(entry):
    """Titulares em pelo menos 60% dos jogos recentes (mínimo de 3 jogos)."""
    games = (entry or {}).get("games", [])
    if len(games) < 3:
        return {"games": len(games), "players": []}
    count, names = {}, {}
    for g in games:
        for pid, name in g["starters"]:
            count[pid] = count.get(pid, 0) + 1
            names[pid] = name
    need = -(-len(games) * 3 // 5)
    top = sorted((p for p in count if count[p] >= need), key=lambda p: -count[p])[:11]
    return {"games": len(games), "players": [{"id": p, "name": names[p], "starts": count[p]} for p in top]}

def signature(data):
    """Track fixture and team-history changes, ignoring volatile match check timestamps."""
    matches = {
        key: {field: value for field, value in entry.items() if field != "checkedAt"}
        for key, entry in (data.get("matches") or {}).items()
        if isinstance(entry, dict)
    }
    history = data.get("history") or {}
    return json.dumps({"matches": matches, "history": history}, sort_keys=True)


def publication_due(changed, heartbeat_due):
    """Publish data changes and periodic check heartbeats."""
    return bool(changed or heartbeat_due)

def run_once():
    """Atualiza lineups.json. Devolve (mudou, tempo até ao próximo jogo quente)."""
    data = load(OUT, {})
    old_matches = data.get("matches") or {}
    history = data.get("history") or {}
    before = signature(data)
    t = now()
    cache = validate_pitchapi_cache(load("pitchapi-data.json", None))
    quota_paused = quota_pause_active(cache, t)
    fixtures = fixtures_from_cache(cache)
    window = [m for m in fixtures if -SHOW_AFTER <= parse(m["time_utc"]) - t <= SOON]
    if quota_paused:
        print("PitchAPI em pausa por quota até " + str(cache.get("quotaPauseUntil")) + "; a usar apenas a cache local dos onzes.")
    update_history(history, window, allow_api=not quota_paused)
    matches, checked = {}, 0
    for m in window:
        mid, start = m["id"], parse(m["time_utc"])
        entry = old_matches.get(mid)
        if not entry:
            entry = lineup_entry_from_cache(m, cache.get("updatedAt"))
        hot = -HOT_AFTER <= start - t <= HOT_BEFORE
        confirmed = (
            bool(entry)
            and bool((entry.get("home") or {}).get("confirmed"))
            and bool((entry.get("away") or {}).get("confirmed"))
        )
        needs_refresh = should_refresh_lineup(entry, start, t)
        if needs_refresh and not quota_paused:
            raw = api(f"/matches/{mid}/lineups")
            checked += 1
            if raw:
                entry = {"league": m.get("league"), "time_utc": m["time_utc"],
                         "homeName": m["home_team"].get("name"), "awayName": m["away_team"].get("name"),
                         "home": side(raw.get("home")), "away": side(raw.get("away")), "checkedAt": t.isoformat(),
                         "source": "PitchAPI"}
        if entry:
            entry["usual"] = {"home": regulars(history.get(m["home_team"]["id"])),
                              "away": regulars(history.get(m["away_team"]["id"]))}
            matches[mid] = entry
    history = retain_history_for_window(history, window)
    out = {
        "source": "PitchAPI",
        "updatedAt": t.isoformat(),
        "lastCheckedAt": t.isoformat(),
        "matches": matches,
        "history": history
    }
    changed = signature(out) != before
    previous_check = parse(data.get("lastCheckedAt") or data.get("updatedAt")) if (data.get("lastCheckedAt") or data.get("updatedAt")) else None
    heartbeat_due = not previous_check or (t - previous_check) >= dt.timedelta(minutes=15)
    publish_due = publication_due(changed, heartbeat_due)
    if publish_due:
        OUT.write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    pending = [parse(m["time_utc"]) - t for m in fixtures
               if -HOT_AFTER <= parse(m["time_utc"]) - t <= HOT_BEFORE
               and not ((matches.get(m["id"], {}).get("home") or {}).get("confirmed")
                        and (matches.get(m["id"], {}).get("away") or {}).get("confirmed"))]
    n_conf = sum(1 for v in matches.values()
                 if (v.get("home") or {}).get("confirmed") and (v.get("away") or {}).get("confirmed"))
    n_usual = sum(1 for v in matches.values()
                  if (v.get("usual", {}).get("home") or {}).get("players")
                  and (v.get("usual", {}).get("away") or {}).get("players"))
    print(f"{t:%H:%M} UTC: {len(matches)} jogos, {checked} consultados, {n_conf} onzes confirmados, "
          f"{n_usual} com titulares habituais, alterado={changed}, heartbeat={heartbeat_due}, publicar={publish_due}")
    return publish_due, min(pending) if pending else None

def git(*args):
    return subprocess.run(["git", *args]).returncode

def publish():
    content = OUT.read_bytes()
    for _ in range(3):
        git("fetch", "-q", "origin", "main")
        git("reset", "-q", "--hard", "origin/main")
        OUT.write_bytes(content)
        git("add", str(OUT))
        if git("diff", "--cached", "--quiet") == 0:
            return
        git("commit", "-q", "-m", "Atualizar onzes iniciais")
        if git("push", "-q", "origin", "HEAD:main") == 0:
            return
        time.sleep(10)
    print("Não foi possível publicar lineups.json; tenta-se no próximo ciclo.")

if __name__ == "__main__":
    if not KEY:
        raise SystemExit("Secret PITCHAPI em falta.")
    started = time.time()
    while True:
        publish_needed, next_start = run_once()
        if "--watch" in sys.argv and publish_needed:
            publish()
        if "--watch" not in sys.argv or next_start is None or time.time() - started > MAX_SECONDS:
            break
        time.sleep(300 if next_start <= dt.timedelta(minutes=90) else 600)
