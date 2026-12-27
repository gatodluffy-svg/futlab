#!/usr/bin/env python3
"""Refresh live match scores/events for FutLab using API-Football live=all."""
import datetime, json, os, urllib.request, tempfile, re, unicodedata
from pathlib import Path
KEY=os.environ.get("APIFOOTBALL_KEY","").strip()
PROXY=os.environ.get("APIFOOTBALL_PROXY","").strip()
if not KEY or not PROXY:
 print("Live sync skipped: APIFOOTBALL_KEY/APIFOOTBALL_PROXY missing."); raise SystemExit(0)
def norm(s):
 s=unicodedata.normalize("NFKD",str(s or "")); s="".join(c for c in s if not unicodedata.combining(c)).lower()
 s=re.sub(r"\b(football club|soccer club|fc|afc|cf|sc|club)\b"," ",s)
 return re.sub(r"\s+"," ",re.sub(r"[^a-z0-9]+"," ",s)).strip()
def dt(s):
 try:return datetime.datetime.fromisoformat(str(s).replace("Z","+00:00")).astimezone(datetime.timezone.utc)
 except:return None
p=json.loads(Path("data.json").read_text(encoding="utf-8"))
req=urllib.request.Request("https://v3.football.api-sports.io/fixtures?live=all",headers={"x-apisports-key":KEY,"Accept":"application/json","User-Agent":"FutLab/1.0"})
opener=urllib.request.build_opener(urllib.request.ProxyHandler({"https":PROXY}))
with opener.open(req,timeout=30) as r: api=json.loads(r.read().decode("utf-8"))
if api.get("errors"): raise SystemExit("API live error: "+str(api["errors"])[:200])
rows=api.get("response") or []; updated=0\n# Estatísticas por fixture live (1 pedido por jogo; respeitar limite da API).\ndef fixture_stats(fid):\n req=urllib.request.Request("https://v3.football.api-sports.io/fixtures/statistics?fixture="+str(fid),headers={"x-apisports-key":KEY,"Accept":"application/json","User-Agent":"FutLab/1.0"})\n with opener.open(req,timeout=20) as r: data=json.loads(r.read().decode("utf-8"))\n result=[]\n for teamrow in data.get("response") or []:\n  team=(teamrow.get("team") or {}).get("name"); vals={}\n  for item in teamrow.get("statistics") or []:\n   key=str(item.get("type") or "").lower(); val=item.get("value")\n   if isinstance(val,str) and val.endswith("%"): val=val[:-1]\n   try: val=float(val) if val is not None else None\n   except: val=None\n   if "corner" in key: vals["corners"]=val\n   elif "total shots" in key: vals["shotsTotal"]=val\n   elif "shots on goal" in key: vals["shotsOnTarget"]=val\n   elif "possession" in key: vals["possession"]=val\n   elif "yellow cards" in key: vals["yellowCards"]=val\n   elif "red cards" in key: vals["redCards"]=val\n  result.append({"team":team,**vals})\n return result
for row in rows:
 teams=row.get("teams") or {}; h=teams.get("home") or {}; a=teams.get("away") or {}; fx=row.get("fixture") or {}
 score=row.get("goals") or {}; status=fx.get("status") or {}; kickoff=dt(fx.get("date"))
 events=[{"minute":(e.get("time") or {}).get("elapsed"),"extra":(e.get("time") or {}).get("extra"),"team":(e.get("team") or {}).get("name"),"player":(e.get("player") or {}).get("name"),"assist":(e.get("assist") or {}).get("name"),"type":e.get("type"),"detail":e.get("detail")} for e in row.get("events") or []]
 for m in p.get("matches") or []:
  if norm(m.get("home"))!=norm(h.get("name")) or norm(m.get("away"))!=norm(a.get("name")): continue
  md=dt(m.get("date"))
  if kickoff and md and abs((kickoff-md).total_seconds())>21600: continue
  try: live_stats=fixture_stats(fx.get("id"))\n  except Exception as exc: live_stats=[]; print("Live stats unavailable for fixture",fx.get("id"),str(exc)[:120])\n  m["live"]={"stats":live_stats,"fixtureId":fx.get("id"),"status":status.get("short"),"statusLong":status.get("long"),"elapsed":status.get("elapsed"),"extra":status.get("extra"),"updatedAt":datetime.datetime.now(datetime.timezone.utc).isoformat(),"homeScore":score.get("home"),"awayScore":score.get("away"),"events":events}
  updated+=1; break
p["liveUpdatedAt"]=datetime.datetime.now(datetime.timezone.utc).isoformat(); p["liveSource"]="API-Football"
fd,tmp=tempfile.mkstemp(prefix="live-",suffix=".json",dir=".")
try:
 with os.fdopen(fd,"w",encoding="utf-8") as f:json.dump(p,f,ensure_ascii=False,separators=(",",":"))
 os.replace(tmp,"data.json")
finally:
 if os.path.exists(tmp):os.unlink(tmp)
print(f"API returned {len(rows)} live fixtures; FutLab updated {updated}.")
