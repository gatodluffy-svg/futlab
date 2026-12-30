#!/usr/bin/env python3
"""Merge only live score fields into the newest main data snapshot."""
import json
import sys
from pathlib import Path

def merge_live_payload(snapshot, latest):
    latest_matches = {str(match.get("id")): match for match in latest.get("matches", [])}
    merged = 0
    final_results_merged = 0
    lineups_merged = 0

    for source in snapshot.get("matches", []):
        live = source.get("live")
        target = latest_matches.get(str(source.get("id")))
        if target is None:
            continue
        if isinstance(live, dict):
            target_stamp = str((target.get("live") or {}).get("updatedAt") or "")
            source_stamp = str(live.get("updatedAt") or "")
            if source_stamp >= target_stamp:
                target["live"] = live
                merged += 1
                if str(live.get("status") or "").upper() in {"FT", "AET", "PEN"}:
                    score_home = live.get("homeScore")
                    score_away = live.get("awayScore")
                    if score_home is not None and score_away is not None:
                        target["status"] = "FINISHED"
                        target["hg"] = int(score_home)
                        target["ag"] = int(score_away)
                        final_results_merged += 1
        if isinstance(source.get("lineups"), list):
            source_lineups_stamp = str(source.get("lineupsUpdatedAt") or "")
            target_lineups_stamp = str(target.get("lineupsUpdatedAt") or "")
            if source_lineups_stamp and source_lineups_stamp >= target_lineups_stamp:
                target["lineups"] = source["lineups"]
                target["lineupsUpdatedAt"] = source_lineups_stamp
                lineups_merged += 1

        if source.get("absencesUpdatedAt") and isinstance(source.get("absences"), list):
            source_absences_stamp = str(source.get("absencesUpdatedAt") or "")
            target_absences_stamp = str(target.get("absencesUpdatedAt") or "")
            if source_absences_stamp >= target_absences_stamp:
                target["absences"] = source["absences"]
                target["absencesUpdatedAt"] = source_absences_stamp
                target["absencesSource"] = source.get("absencesSource", "API-Football")

    source_rest_stamp = str(snapshot.get("apiFootballRestUpdatedAt") or "")
    latest_rest_stamp = str(latest.get("apiFootballRestUpdatedAt") or "")
    if source_rest_stamp and source_rest_stamp >= latest_rest_stamp:
        for key in (
            "apiFootballRecentFixtures",
            "apiFootballLastPlayedByMatch",
            "apiFootballRestUpdatedAt",
            "apiFootballRestRange",
        ):
            if key in snapshot:
                latest[key] = snapshot[key]

    source_stamp = str(snapshot.get("liveUpdatedAt") or "")
    latest_stamp = str(latest.get("liveUpdatedAt") or "")
    if source_stamp >= latest_stamp and source_stamp:
        latest["liveUpdatedAt"] = source_stamp
        latest["liveSource"] = snapshot.get("liveSource", "API-Sports")
    return merged, final_results_merged, lineups_merged


def main():
    if len(sys.argv) != 3:
        raise SystemExit("Uso: merge_live_publish.py <snapshot-live> <latest-data.json>")
    snapshot_path, latest_path = map(Path, sys.argv[1:])
    snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
    latest = json.loads(latest_path.read_text(encoding="utf-8"))
    merged, final_results_merged, lineups_merged = merge_live_payload(snapshot, latest)
    latest_path.write_text(json.dumps(latest, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Live fields merged: {merged} matches; final results confirmed: {final_results_merged}; pre-match lineups merged: {lineups_merged} matches")
    


if __name__ == "__main__":
    main()
