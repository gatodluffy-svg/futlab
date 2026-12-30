#!/usr/bin/env python3
"""Copia os dados ao vivo de ORIGEM para DESTINO sem mexer no resto.

Uso: python3 merge_live.py DESTINO ORIGEM
"""
import json
import os
import sys
import tempfile
from pathlib import Path


def merge_live_data(target, source):
    """Preserve the newest live fields while leaving official match results intact."""
    live = {
        str(match.get("id")): match["live"]
        for match in source.get("matches", [])
        if isinstance(match, dict) and match.get("id") is not None and isinstance(match.get("live"), dict)
    }
    lineups = {
        str(match.get("id")): match
        for match in source.get("matches", [])
        if isinstance(match, dict) and match.get("id") is not None and isinstance(match.get("lineups"), list)
    }
    odds = {
        str(match.get("id")): match
        for match in source.get("matches", [])
        if isinstance(match, dict) and match.get("id") is not None and isinstance(match.get("odds"), dict)
    }

    absences = {
        str(match.get("id")): match
        for match in source.get("matches", [])
        if isinstance(match, dict) and match.get("id") is not None and match.get("absencesUpdatedAt")
    }
    # A fonte do calendário chega a devolver TIMED para jogos já terminados.
    finals = {
        str(match.get("id")): match
        for match in source.get("matches", [])
        if isinstance(match, dict) and match.get("status") in ("FINISHED", "AWARDED")
        and match.get("hg") is not None and match.get("ag") is not None
    }
    for match in target.get("matches", []):
        old_final = finals.get(str(match.get("id"))) if isinstance(match, dict) else None
        if old_final and match.get("hg") is None and match.get("status") in ("TIMED", "SCHEDULED", "IN_PLAY", "PAUSED"):
            for key in ("status", "hg", "ag", "hth", "hta"):
                if key in old_final:
                    match[key] = old_final[key]

    updated = 0
    lineups_updated = 0
    for match in target.get("matches", []):
        if not isinstance(match, dict):
            continue
        new = live.get(str(match.get("id")))
        old = match.get("live")
        if new and (not old or str(new.get("updatedAt", "")) >= str(old.get("updatedAt", ""))):
            match["live"] = new
            updated += 1
        new_lineups = lineups.get(str(match.get("id")))
        if new_lineups:
            source_stamp = str(new_lineups.get("lineupsUpdatedAt") or "")
            target_stamp = str(match.get("lineupsUpdatedAt") or "")
            if source_stamp and source_stamp >= target_stamp:
                match["lineups"] = new_lineups["lineups"]
                match["lineupsUpdatedAt"] = source_stamp
                lineups_updated += 1
        new_odds_match = odds.get(str(match.get("id")))
        if new_odds_match:
            new_odds = new_odds_match["odds"]
            old_odds = match.get("odds") or {}
            source_stamp = str(new_odds.get("updatedAt") or "")
            target_stamp = str(old_odds.get("updatedAt") or "")
            if not old_odds or (source_stamp and source_stamp >= target_stamp):
                match["odds"] = new_odds

        new_absences = absences.get(str(match.get("id")))
        if new_absences:
            source_stamp = str(new_absences.get("absencesUpdatedAt") or "")
            target_stamp = str(match.get("absencesUpdatedAt") or "")
            if source_stamp and source_stamp >= target_stamp:
                match["absences"] = new_absences.get("absences") or []
                match["absencesUpdatedAt"] = source_stamp
                match["absencesSource"] = new_absences.get("absencesSource", "API-Football")
    for key in ("liveUpdatedAt", "liveSource", "apiSportsLiveCache"):
        if key in source:
            target[key] = source[key]

    source_rest_stamp = str(source.get("apiFootballRestUpdatedAt") or "")
    target_rest_stamp = str(target.get("apiFootballRestUpdatedAt") or "")
    if source_rest_stamp and source_rest_stamp >= target_rest_stamp:
        for key in (
            "apiFootballRecentFixtures",
            "apiFootballLastPlayedByMatch",
            "apiFootballRestUpdatedAt",
            "apiFootballRestRange",
        ):
            if key in source:
                target[key] = source[key]

    source_absences_stamp = str(source.get("absencesUpdatedAt") or "")
    target_absences_stamp = str(target.get("absencesUpdatedAt") or "")
    if source_absences_stamp and source_absences_stamp >= target_absences_stamp:
        for key in ("absences", "hasAbsenceData", "absencesUpdatedAt"):
            if key in source:
                target[key] = source[key]
    source_odds_stamp = str(source.get("oddsUpdatedAt") or "")
    target_odds_stamp = str(target.get("oddsUpdatedAt") or "")
    if source_odds_stamp and source_odds_stamp >= target_odds_stamp:
        for key in ("oddsUpdatedAt", "oddsSource", "oddsToday"):
            if key in source:
                target[key] = source[key]
    return updated, lineups_updated


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        raise SystemExit("Uso: python3 merge_live.py DESTINO ORIGEM")
    target_path, source_path = Path(args[0]), Path(args[1])
    target = json.loads(target_path.read_text(encoding="utf-8"))
    source = json.loads(source_path.read_text(encoding="utf-8"))
    updated, lineups_updated = merge_live_data(target, source)
    fd, temp_path = tempfile.mkstemp(prefix=target_path.stem + "-", suffix=".json", dir=str(target_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(target, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp_path, target_path)
    finally:
        if os.path.exists(temp_path):
            os.unlink(temp_path)
    print(f"Estados live preservados: {updated}; onzes preservados: {lineups_updated}")


if __name__ == "__main__":
    main()
