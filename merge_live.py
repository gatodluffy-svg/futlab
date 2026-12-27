#!/usr/bin/env python3
"""Copia os dados ao vivo de ORIGEM para DESTINO sem mexer no resto.

Uso: merge_live.py DESTINO ORIGEM
"""
import json, sys
from pathlib import Path

target_path, source_path = Path(sys.argv[1]), Path(sys.argv[2])
target = json.loads(target_path.read_text(encoding="utf-8"))
source = json.loads(source_path.read_text(encoding="utf-8"))
live = {m["id"]: m["live"] for m in source.get("matches", []) if m.get("live")}
for match in target.get("matches", []):
    new, old = live.get(match.get("id")), match.get("live")
    if new and (not old or str(new.get("updatedAt", "")) >= str(old.get("updatedAt", ""))):
        match["live"] = new
for key in ("liveUpdatedAt", "liveSource", "apiSportsLiveCache"):
    if key in source:
        target[key] = source[key]
target_path.write_text(json.dumps(target, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
