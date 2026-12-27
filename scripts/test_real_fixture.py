#!/usr/bin/env python3
"""One-shot integration test against a real, finished API-Football fixture.

Consumes exactly one API request, counted in api-sports-live-cache.json, then
publishes the tested fixture fields into data.json for the FutLab match centre.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import sync_live_scores as sync  # noqa: E402
from live_utils import same_team  # noqa: E402


def find_calendar_match(data, fixture_row):
    fixture = fixture_row.get("fixture") or {}
    teams = fixture_row.get("teams") or {}
    home = (teams.get("home") or {}).get("name")
    away = (teams.get("away") or {}).get("name")
    kickoff = sync.parse_dt(fixture.get("date"))
    if not kickoff:
        return None
    candidates = []
    for match in data.get("matches") or []:
        if not same_team(match.get("home"), home) or not same_team(match.get("away"), away):
            continue
        match_time = sync.parse_dt(match.get("date"))
        if not match_time:
            continue
        difference = abs((match_time - kickoff).total_seconds())
        if difference <= 20 * 60:
            candidates.append((difference, match))
    return min(candidates, key=lambda item: item[0])[1] if candidates else None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture-id", default="1557529")
    args = parser.parse_args()

    if not sync.KEY:
        raise SystemExit("APIFOOTBALL_KEY não está configurada nos Secrets.")
    if not sync.DATA_PATH.exists():
        raise SystemExit("data.json não existe.")

    data = json.loads(sync.DATA_PATH.read_text(encoding="utf-8"))
    sync.initialize_cache()
    rows = sync.request_json(
        "fixtures",
        {"id": args.fixture_id},
        bucket="test",
        timeout=35,
    )
    if not rows:
        raise SystemExit(f"API-Football não devolveu a partida {args.fixture_id}.")

    row = rows[0]
    fixture = row.get("fixture") or {}
    status = str((fixture.get("status") or {}).get("short") or "").upper()
    if status not in sync.FINISHED_STATUSES:
        raise SystemExit(
            f"A partida {args.fixture_id} não está confirmada como terminada (estado {status or 'desconhecido'})."
        )

    match = find_calendar_match(data, row)
    if match is None:
        raise SystemExit("A partida real não corresponde a nenhum jogo do calendário FutLab.")

    teams = row.get("teams") or {}
    mapping = {
        "fixtureId": fixture.get("id"),
        "apiHome": (teams.get("home") or {}).get("name"),
        "apiAway": (teams.get("away") or {}).get("name"),
    }
    sync.apply_fixture_row(row, match, mapping)

    goals = row.get("goals") or {}
    match["status"] = "FINISHED"
    match["hg"] = goals.get("home")
    match["ag"] = goals.get("away")
    data["liveUpdatedAt"] = sync.NOW.isoformat()
    data["liveSource"] = "API-Football"

    lineups = match.get("lineups") or []
    live = match.get("live") or {}
    stats = live.get("stats") or []
    ratings = live.get("playerRatings") or []
    events = live.get("events") or []
    rated_players = [player for player in ratings if player.get("rating") is not None]

    print("Teste de jogo real API-Football")
    print(f"Jogo: {match.get('home')} {match.get('hg')}-{match.get('ag')} {match.get('away')}")
    print(f"Estado: {status} · fixture API-Football: {args.fixture_id}")
    print(f"Eventos: {len(events)}")
    print(f"Equipas com formação: {len(lineups)}")
    print(f"Linhas de estatísticas: {len(stats)}")
    print(f"Jogadores: {len(ratings)} · com nota: {len(rated_players)}")
    print(f"Pedido consumido hoje: {sync.cache.get('dailyRequests', 0)}/90 (margem até 100)")
    print("Disponibilidade detalhada:", {
        "events": bool(row.get("events")),
        "lineups": bool(row.get("lineups")),
        "statistics": bool(row.get("statistics")),
        "players": bool(row.get("players")),
    })

    missing = []
    if len(events) == 0:
        missing.append("eventos")
    if len(lineups) < 2:
        missing.append("formações dos dois clubes")
    if len(stats) < 2:
        missing.append("estatísticas das duas equipas")
    if not ratings:
        missing.append("estatísticas individuais dos jogadores")
    if missing:
        raise SystemExit("A API não devolveu todos os dados esperados: " + ", ".join(missing))

    sync.atomic_json(sync.DATA_PATH, data)
    sync.atomic_json(sync.CACHE_PATH, sync.cache)
    print("Teste concluído: dados reais gravados em data.json e contador de quota atualizado.")


if __name__ == "__main__":
    main()
