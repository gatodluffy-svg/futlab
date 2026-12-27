#!/usr/bin/env python3
"""Refresh FutLab live scores via API-Sports with a persistent daily quota/cache."""
import datetime, json, os, urllib.request, tempfile, re, unicodedata, time
from pathlib import Path

KEY=os.environ.get("APIFOOTBALL_KEY","").strip()
BASE="https://v3.football.api-sports.io"
UTC=datetime.timezone.utc
NOW=datetime.datetime.now(UTC)
TODAY=NOW.date().isoformat()
LIVE_DAILY_LIMIT=40
STATS_DAILY_LIMIT=10
LIVE_TTL_SECONDS=25*60
STATS_TTL_SECONDS=2*60*60
if not KEY:
    print("Live sync skipped: APIFOOTBALL_KEY missing.")
    raise SystemExit(0)

def norm(s):
    s=unicodedata.normalize("NFKD",str(s or "")); s="".join(c for c in s if not unicodedata.combining(c)).lower()
    s=re.sub(r"\\b(football club|soccer club|fc|afc|cf|sc|club)\\b"," ",s)
    return re.sub(r"\\s+"," ",re.sub(r"[^a-z0-9]+"," ",s)).strip()

def parse_dt(s):
    try:
        return datetime.datetime.fromisoformat(str(s).replace("Z","+00:00")).astimezone(UTC)
    except Exception:
        return None

def request_json(endpoint, params=None, timeout=30):
    url=BASE+"/"+endpoint.lstrip("/")
    if params:
        from urllib.parse import urlencode
        url += "?"+urlencode(params)
    req=urllib.request.Request(url,headers={"x-apisports-key":KEY,"Accept":"application/json","User-Agent":"FutLab/1.0"})
    with urllib.request.urlopen(req,timeout=timeout) as response:
        payload=json.loads(response.read().decode("utf-8"))
    if payload.get("errors"):
        raise RuntimeError("API-Sports error: "+str(payload["errors"])[:180])
    return payload.get("response") or []

def fixture_stats(fid):
    result=[]
    for teamrow in request_json("fixtures/statistics",{"fixture":fid},timeout=20):
        team=(teamrow.get("team") or {}).get("name"); vals={}
        for item in teamrow.get("statistics") or []:
            key=str(item.get("type") or "").lower(); val=item.get("value")
            if isinstance(val,str) and val.endswith("%"): val=val[:-1]
            try: val=float(val) if val is not None else None
            except (TypeError,ValueError): val=None
            if "corner" in key: vals["corners"]=val
            elif "total shots" in key: vals["shotsTotal"]=val
            elif "shots on goal" in key: vals["shotsOnTarget"]=val
            elif "possession" in key: vals["possession"]=val
            elif "yellow cards" in key: vals["yellowCards"]=val
            elif "red cards" in key: vals["redCards"]=val
        result.append({"team":team,**vals})
    return result

p=json.loads(Path("data.json").read_text(encoding="utf-8"))
cache=p.setdefault("apiSportsLiveCache",{})
key_hash=__import__("hashlib").sha256(KEY.encode()).hexdigest()
if cache.get("keyHash")!=key_hash:
    cache.clear(); cache["keyHash"]=key_hash
if cache.get("quotaDate")!=TODAY:
    cache["quotaDate"]=TODAY; cache["liveCalls"]=0; cache["statsCalls"]=0
last_live=parse_dt(cache.get("liveFetchedAt"))
if last_live and (NOW-last_live).total_seconds()<LIVE_TTL_SECONDS:
    rows=cache.get("liveRows") or []
    print("Using live endpoint cache; last fetch",cache.get("liveFetchedAt"))
elif int(cache.get("liveCalls",0))>=LIVE_DAILY_LIMIT:
    rows=cache.get("liveRows") or []
    print("Daily live endpoint budget reached; reusing cached scores.")
else:
    try:
        rows=request_json("fixtures",{"live":"all"})
        cache["liveRows"]=rows; cache["liveFetchedAt"]=NOW.isoformat()
        cache["liveCalls"]=int(cache.get("liveCalls",0))+1
        print("Live fixtures fetched directly from API-Sports.")
    except Exception as exc:
        rows=cache.get("liveRows") or []
        print("Live request failed; using cached response:",str(exc)[:180])

updated=0
for row in rows:
    teams=row.get("teams") or {}; h=teams.get("home") or {}; a=teams.get("away") or {}; fx=row.get("fixture") or {}
    score=row.get("goals") or {}; status=fx.get("status") or {}; kickoff=parse_dt(fx.get("date"))
    events=[{"minute":(x.get("time") or {}).get("elapsed"),"extra":(x.get("time") or {}).get("extra"),"team":(x.get("team") or {}).get("name"),"player":(x.get("player") or {}).get("name"),"assist":(x.get("assist") or {}).get("name"),"type":x.get("type"),"detail":x.get("detail")} for x in row.get("events") or []]
    for m in p.get("matches") or []:
        if norm(m.get("home"))!=norm(h.get("name")) or norm(m.get("away"))!=norm(a.get("name")): continue
        md=parse_dt(m.get("date"))
        if kickoff and md and abs((kickoff-md).total_seconds())>21600: continue
        fid=str(fx.get("id") or "")
        stat_cache=cache.setdefault("fixtureStats",{}).get(fid,{})
        stat_time=parse_dt(stat_cache.get("fetchedAt"))
        stats=stat_cache.get("data") or []
        can_refresh=(not stat_time or (NOW-stat_time).total_seconds()>=STATS_TTL_SECONDS)
        if can_refresh and int(cache.get("statsCalls",0))<STATS_DAILY_LIMIT:
            try:
                stats=fixture_stats(fid)
                cache.setdefault("fixtureStats",{})[fid]={"fetchedAt":NOW.isoformat(),"data":stats}
                cache["statsCalls"]=int(cache.get("statsCalls",0))+1
            except Exception as exc:
                print("Live stats unavailable; using cached stats:",str(exc)[:140])
        m["live"]={"stats":stats,"fixtureId":fx.get("id"),"status":status.get("short"),"statusLong":status.get("long"),"elapsed":status.get("elapsed"),"extra":status.get("extra"),"updatedAt":NOW.isoformat(),"homeScore":score.get("home"),"awayScore":score.get("away"),"events":events}
        updated+=1; break
p["liveUpdatedAt"]=NOW.isoformat(); p["liveSource"]="API-Sports"
fd,tmp=tempfile.mkstemp(prefix="live-",suffix=".json",dir=".")
try:
    with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump(p,f,ensure_ascii=False,separators=(",",":"))
    os.replace(tmp,"data.json")
finally:
    if os.path.exists(tmp): os.unlink(tmp)
print(json.dumps({"apiLiveFixtures":len(rows),"updatedMatches":updated,"liveCallsToday":cache.get("liveCalls"),"statsCallsToday":cache.get("statsCalls"),"liveDailyCap":LIVE_DAILY_LIMIT,"statsDailyCap":STATS_DAILY_LIMIT},ensure_ascii=False))
