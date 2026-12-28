#!/usr/bin/env python3
"""Merge only odds fields into the newest calendar, preserving concurrent live/results."""
import json
import sys
import tempfile
import os
from pathlib import Path

MAX_CALLS_PER_DAY = 3
MAX_CREDITS_PER_DAY = 6


def merge_odds(latest, snapshot):
    latest_matches = {str(item.get("id")): item for item in latest.get("matches", []) if isinstance(item, dict)}
    updated = 0
    for source in snapshot.get("matches", []):
        if not isinstance(source, dict) or not isinstance(source.get("odds"), dict):
            continue
        source_odds = source["odds"]
        bookmakers = source_odds.get("bookmakers")
        if not isinstance(bookmakers, list) or not bookmakers:
            continue
        target = latest_matches.get(str(source.get("id")))
        if target is None:
            continue
        source_stamp = str(source_odds.get("updatedAt") or "")
        target_stamp = str((target.get("odds") or {}).get("updatedAt") or "")
        if source_stamp and source_stamp >= target_stamp:
            target["odds"] = source_odds
            updated += 1
    # Do not advertise a new odds refresh when no real market was attached
    # to a calendar fixture. Existing target odds/metadata remain untouched.
    snapshot_stamp = str(snapshot.get("oddsUpdatedAt") or "")
    latest_stamp = str(latest.get("oddsUpdatedAt") or "")
    if updated and snapshot_stamp and snapshot_stamp >= latest_stamp:
        for key in ("oddsUpdatedAt", "oddsSource", "oddsToday"):
            if key in snapshot:
                latest[key] = snapshot[key]
    return updated


def validate_daily_cache(cache):
    calls = cache.get("calls") or []
    credits = int(cache.get("creditsUsed", 0) or 0)
    if len(calls) > MAX_CALLS_PER_DAY:
        raise RuntimeError(f"The Odds API: cache excede {MAX_CALLS_PER_DAY} chamadas diárias.")
    if credits > MAX_CREDITS_PER_DAY:
        raise RuntimeError(f"The Odds API: cache excede {MAX_CREDITS_PER_DAY} créditos internos diários.")
    return cache


def merge_cache(latest, snapshot):
    if not isinstance(latest, dict):
        latest = {}
    if not isinstance(snapshot, dict):
        return validate_daily_cache(latest)
    if str(snapshot.get("quotaDate") or "") > str(latest.get("quotaDate") or ""):
        return validate_daily_cache(snapshot)
    if snapshot.get("quotaDate") != latest.get("quotaDate"):
        return latest

    calls = {}
    for entry in (latest.get("calls") or []) + (snapshot.get("calls") or []):
        if isinstance(entry, dict):
            key = str(entry.get("at") or entry.get("league") or len(calls))
            if key not in calls or entry.get("status") == "success":
                calls[key] = entry
    merged_calls = sorted(calls.values(), key=lambda item: str(item.get("at") or ""))
    latest["calls"] = merged_calls
    latest["creditsUsed"] = sum(int(item.get("credits", 0) or 0) for item in merged_calls)
    return validate_daily_cache(latest)


def atomic_write(path, data):
    fd, temp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def main():
    if len(sys.argv) != 4:
        raise SystemExit("Uso: merge_odds_publish.py <snapshot-data> <snapshot-cache> <latest-data-dir>")
    snapshot_data_path, snapshot_cache_path, latest_data_path = map(Path, sys.argv[1:])
    snapshot_data = json.loads(snapshot_data_path.read_text(encoding="utf-8"))
    snapshot_cache = json.loads(snapshot_cache_path.read_text(encoding="utf-8"))
    latest_data = json.loads(latest_data_path.read_text(encoding="utf-8"))
    latest_cache_path = latest_data_path.with_name("odds-cache.json")
    latest_cache = json.loads(latest_cache_path.read_text(encoding="utf-8")) if latest_cache_path.exists() else {}
    count = merge_odds(latest_data, snapshot_data)
    latest_cache = merge_cache(latest_cache, snapshot_cache)
    atomic_write(latest_data_path, latest_data)
    atomic_write(latest_cache_path, latest_cache)
    print(f"Odds merged into latest data.json: {count} matches; daily calls: {len(latest_cache.get('calls') or [])}/3")


if __name__ == "__main__":
    main()
