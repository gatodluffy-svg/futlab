import json, os, time, datetime, urllib.request, urllib.parse, urllib.error, unicodedata, re, tempfile
from pathlib import Path
from api_quota import (
    EXTERNAL_ODDS_PREDICTION_LIMIT, EXTERNAL_DAILY_REQUESTS,
    should_refresh_fixture_cache, is_plan_access_error,
)

DATA_PATH = Path("pitchapi-data.json")
API_FOOTBALL_KEY = os.environ.get("APIFOOTBALL_KEY", "").strip()
API_FOOTBALL_DISABLED = False
API_FOOTBALL_PLAN_LIMITED = False
API_FOOTBALL_BASE = "https://v3.football.api-sports.io"
OPEN_METEO_GEO = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST = "https://api.open-meteo.com/v1/forecast"
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date()
LOOKAHEAD_DAYS = 7
MAX_ODDS_AND_PREDICTIONS = EXTERNAL_ODDS_PREDICTION_LIMIT
MAX_API_FOOTBALL_REQUESTS = EXTERNAL_DAILY_REQUESTS
API_FOOTBALL_DELAY = 6.2  # Free tier: 10 requests/minute.
LEAGUES = {
    "Premier League": (39, "GB"),
    "La Liga": (140, "ES"),
    "Serie A": (135, "IT"),
    "Bundesliga": (78, "DE"),
    "Ligue 1": (61, "FR"),
    "Liga Portugal": (94, "PT"),
}
ALIASES = {
    "sporting clube de portugal": "sporting cp",
    "sporting lisbon": "sporting cp",
    "sporting cp": "sporting cp",
    "sport lisboa e benfica": "benfica",
    "sl benfica": "benfica",
    "benfica": "benfica",
    "sporting clube de braga": "braga",
    "braga": "braga",
    "vitoria guimaraes": "vitoria",
    "vitoria sc": "vitoria",
    "vitoria": "vitoria",
    "estrela da amadora": "estrela amadora",
    "estrela amadora": "estrela amadora",
    "casa pia ac": "casa pia",
    "casa pia": "casa pia",
    "estoril praia": "estoril",
    "estoril": "estoril",
}

def norm_name(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).lower()
    value = re.sub(r"\b(football club|soccer club|fc|afc|cf|sc|club)\b", " ", value)
    value = re.sub(r"[^a-z0-9]+", " ", value).strip()
    value = re.sub(r"\s+", " ", value)
    return ALIASES.get(value, value)

def parse_dt(value):
    if isinstance(value, dict):
        value = value.get("date") or value.get("time_utc")
    if not value:
        return None
    try:
        dt = datetime.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone.utc)
        return dt.astimezone(datetime.timezone.utc)
    except (TypeError, ValueError):
        return None

def get_json(url, headers=None, timeout=25):
    req = urllib.request.Request(url, headers=headers or {"User-Agent": "FutLab/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))

def api_football(endpoint, params):
    global API_FOOTBALL_DISABLED, API_FOOTBALL_PLAN_LIMITED
    if not API_FOOTBALL_KEY or API_FOOTBALL_DISABLED:
        return None
    if "api_cache" in globals():
        if api_cache.get("quotaDate") != TODAY.isoformat():
            api_cache["quotaDate"] = TODAY.isoformat()
            api_cache["apiCallsToday"] = 0
        calls = int(api_cache.get("apiCallsToday", 0))
        if calls >= MAX_API_FOOTBALL_REQUESTS:
            API_FOOTBALL_DISABLED = True
            print("API-Football: limite diário interno atingido; sem mais pedidos neste ciclo.")
            return None
        api_cache["apiCallsToday"] = calls + 1
        api_cache["lastAttemptAt"] = NOW.isoformat()
    url = API_FOOTBALL_BASE + "/" + endpoint.lstrip("/") + "?" + urllib.parse.urlencode(params)
    headers = {"x-apisports-key": API_FOOTBALL_KEY, "Accept": "application/json", "User-Agent": "FutLab/1.0"}
    try:
        payload = get_json(url, headers=headers)
        time.sleep(API_FOOTBALL_DELAY)
        if payload.get("errors"):
            if "api_cache" in globals():
                api_cache["lastErrorAt"] = NOW.isoformat()
                api_cache["lastError"] = str(payload["errors"])[:240]
            if is_plan_access_error(payload["errors"]):
                API_FOOTBALL_PLAN_LIMITED = True
                API_FOOTBALL_DISABLED = True
                if "api_cache" in globals():
                    api_cache["fixturesStatus"] = "plan_limited"
                    api_cache["planLimitDetectedAt"] = NOW.isoformat()
                    api_cache["fixturesRetryAfter"] = (
                        NOW + datetime.timedelta(hours=24)
                    ).isoformat()
                print(
                    "API-Football: o plano atual não permite consultar a época "
                    "corrente; pedidos adicionais suspensos durante 24 horas."
                )
            else:
                print("API-Football devolveu erros em", endpoint, ":", str(payload["errors"])[:240])
            return None
        if "api_cache" in globals():
            api_cache["lastSuccessAt"] = NOW.isoformat()
            api_cache.pop("lastError", None)
        response = payload.get("response")
        return response if isinstance(response, list) else None
    except urllib.error.HTTPError as exc:
        time.sleep(API_FOOTBALL_DELAY)
        if "api_cache" in globals():
            api_cache["lastErrorAt"] = NOW.isoformat()
            api_cache["lastError"] = f"HTTP {exc.code} em {endpoint}"
        if exc.code in (401, 403, 429):
            API_FOOTBALL_DISABLED = True
            if "api_cache" in globals():
                api_cache["blockedUntil"] = (NOW + datetime.timedelta(hours=12)).isoformat()
            print("API-Football", endpoint, "HTTP", exc.code, "- integração suspensa temporariamente para proteger a quota.")
            return None
        if 500 <= exc.code < 600:
            print("API-Football", endpoint, "HTTP", exc.code, "- manter cache anterior e tentar mais tarde.")
            return None
        print("API-Football", endpoint, "HTTP", exc.code)
        return None
    except Exception as exc:
        time.sleep(API_FOOTBALL_DELAY)
        if "api_cache" in globals():
            api_cache["lastErrorAt"] = NOW.isoformat()
            api_cache["lastError"] = str(exc)[:180]
        print("API-Football", endpoint, "falhou:", str(exc)[:180])
        return None

def open_meteo(url, params):
    try:
        return get_json(url + "?" + urllib.parse.urlencode(params))
    except Exception as exc:
        print("Open-Meteo falhou:", str(exc)[:180])
        return None

def atomic_json(path, value):
    fd, tmp = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)

def geocode_city(city, country_code, weather_cache):
    if not city or not country_code:
        return None
    place_key = norm_name(city) + "|" + country_code
    place = (weather_cache.get("places") or {}).get(place_key)
    if place:
        return place
    geo = open_meteo(OPEN_METEO_GEO, {"name": city, "count": 10, "language": "en", "format": "json"})
    candidates = (geo or {}).get("results") or []
    exact = [x for x in candidates if str(x.get("country_code","")).upper() == country_code]
    if not exact:
        return None
    found = exact[0]
    place = {"latitude":found.get("latitude"),"longitude":found.get("longitude"),
             "name":found.get("name"),"country":found.get("country"),"country_code":country_code,
             "geocodedAt":NOW.isoformat()}
    weather_cache.setdefault("places", {})[place_key] = place
    return place

def haversine_km(a, b):
    if not a or not b:
        return None
    try:
        from math import radians, sin, cos, asin, sqrt
        lat1, lon1 = radians(float(a["latitude"])), radians(float(a["longitude"]))
        lat2, lon2 = radians(float(b["latitude"])), radians(float(b["longitude"]))
        dlat, dlon = lat2-lat1, lon2-lon1
        h = sin(dlat/2)**2 + cos(lat1)*cos(lat2)*sin(dlon/2)**2
        return round(6371*2*asin(sqrt(h)),1)
    except (KeyError,TypeError,ValueError):
        return None

def weather_label(code):
    labels = {
        0:"céu limpo",1:"maioritariamente limpo",2:"parcialmente nublado",3:"encoberto",
        45:"nevoeiro",48:"nevoeiro com gelo",51:"chuvisco ligeiro",53:"chuvisco moderado",
        55:"chuvisco intenso",56:"chuvisco gelado ligeiro",57:"chuvisco gelado intenso",
        61:"chuva ligeira",63:"chuva moderada",65:"chuva intensa",66:"chuva gelada ligeira",
        67:"chuva gelada intensa",71:"neve ligeira",73:"neve moderada",75:"neve intensa",
        77:"grãos de neve",80:"aguaceiros ligeiros",81:"aguaceiros moderados",82:"aguaceiros fortes",
        85:"aguaceiros de neve ligeiros",86:"aguaceiros de neve fortes",95:"trovoada",
        96:"trovoada com granizo ligeiro",99:"trovoada com granizo forte"
    }
    try:
        return labels.get(int(code), "condição meteorológica variável")
    except (TypeError, ValueError):
        return None

if not DATA_PATH.exists():
    raise SystemExit("pitchapi-data.json não existe.")
data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
records = data.get("matches") or {}
providers = data.setdefault("providers", {})
api_cache = providers.setdefault("apiFootball", {})
weather_cache = providers.setdefault("openMeteo", {})
if api_cache.get("quotaDate") != TODAY.isoformat():
    api_cache["quotaDate"] = TODAY.isoformat()
    api_cache["apiCallsToday"] = 0
api_cache.setdefault("fixturesStatus", "not_checked")
api_cache.setdefault("teamsStatus", "not_checked")
api_cache.setdefault("injuriesStatus", "not_checked")
upcoming = []
for mid, match in records.items():
    if str(match.get("status", "")).lower() not in ("not_started", "scheduled", "upcoming"):
        continue
    dt = parse_dt(match.get("time_utc") or match.get("date"))
    if dt and NOW <= dt <= NOW + datetime.timedelta(days=LOOKAHEAD_DAYS):
        upcoming.append((dt, mid, match))
upcoming.sort(key=lambda item: item[0])

# Public data must never retain a credential-derived fingerprint.
api_cache.pop("keyHash", None)
# Recupera a limitação de plano detetada no ciclo anterior sem voltar a consumir quota.
if is_plan_access_error(api_cache.get("lastError")):
    if api_cache.get("fixturesStatus") != "plan_limited":
        detected_at = parse_dt(api_cache.get("lastErrorAt")) or NOW
        api_cache["fixturesStatus"] = "plan_limited"
        api_cache["planLimitDetectedAt"] = detected_at.isoformat()
        api_cache["fixturesRetryAfter"] = (
            detected_at + datetime.timedelta(hours=24)
        ).isoformat()
    retry_at = parse_dt(api_cache.get("fixturesRetryAfter"))
    if retry_at and NOW < retry_at:
        API_FOOTBALL_PLAN_LIMITED = True
        API_FOOTBALL_DISABLED = True
if not API_FOOTBALL_KEY:
    print("APIFOOTBALL_KEY não configurada: lesões, odds e previsões externas ficam desativadas.")
    print("A integração Open-Meteo também aguarda a cidade do estádio devolvida pelo fornecedor de fixtures.")
    providers["apiFootball"] = api_cache
    data["providers"] = providers
    data["updatedAt"] = NOW.isoformat()
    atomic_json(DATA_PATH, data)
    raise SystemExit(0)
blocked_until = parse_dt(api_cache.get("blockedUntil"))
if blocked_until and NOW < blocked_until:
    print("API-Football em pausa até", blocked_until.isoformat(), "para respeitar autenticação/limites.")
    raise SystemExit(0)

# 1) Fixtures API-Football: uma resposta vazia válida é diferente de falha.
fixture_cache_date = api_cache.get("fixturesFetchedDate")
fixture_retry_after = parse_dt(api_cache.get("fixturesRetryAfter"))
refresh_fixtures = should_refresh_fixture_cache(
    fixture_cache_date,
    TODAY.isoformat(),
    len(upcoming),
    api_cache.get("fixtures"),
    api_cache.get("fixturesStatus"),
    api_cache.get("fixturesAttemptedAt"),
    api_cache.get("fixturesRetryAfter"),
    NOW,
)
if refresh_fixtures:
    ext_fixtures_new = []
    coverage_new = {}
    fixtures_complete = True
    season = TODAY.year if TODAY.month >= 7 else TODAY.year - 1
    date_from = TODAY.isoformat()
    date_to = (TODAY + datetime.timedelta(days=LOOKAHEAD_DAYS)).isoformat()
    api_cache["fixturesAttemptedAt"] = NOW.isoformat()
    for league_name, (league_id, country_code) in LEAGUES.items():
        league_rows = api_football("leagues", {"id":league_id,"season":season})
        if API_FOOTBALL_DISABLED:
            fixtures_complete = False
            break
        if league_rows is None:
            fixtures_complete = False
        elif league_rows:
            seasons = league_rows[0].get("seasons") or []
            season_row = next((x for x in seasons if x.get("year")==season), {})
            coverage_new[str(league_id)] = season_row.get("coverage") or {}
        rows = api_football("fixtures", {
            "league": league_id, "season": season, "from": date_from, "to": date_to, "timezone": "UTC"
        })
        if API_FOOTBALL_DISABLED:
            fixtures_complete = False
            break
        if rows is None:
            fixtures_complete = False
        else:
            for row in rows:
                row["_futlab_league"] = league_name
                ext_fixtures_new.append(row)
        time.sleep(0.15)
    if fixtures_complete:
        api_cache["fixtures"] = ext_fixtures_new
        api_cache["coverage"] = coverage_new
        api_cache["fixturesFetchedDate"] = TODAY.isoformat()
        api_cache["fixturesStatus"] = "success"
        api_cache["fixturesFetchedAt"] = NOW.isoformat()
        api_cache.pop("fixturesRetryAfter", None)
        api_cache.pop("planLimitDetectedAt", None)
    elif API_FOOTBALL_PLAN_LIMITED:
        api_cache["fixturesStatus"] = "plan_limited"
        retry_at = parse_dt(api_cache.get("fixturesRetryAfter"))
        if not retry_at or retry_at <= NOW:
            api_cache["fixturesRetryAfter"] = (
                NOW + datetime.timedelta(hours=24)
            ).isoformat()
        print("API-Football: plano sem acesso à época atual; cache anterior preservada.")
    else:
        api_cache["fixturesStatus"] = "partial_failure"
        api_cache["fixturesRetryAfter"] = (NOW + datetime.timedelta(hours=6)).isoformat()
        print("API-Football fixtures: resposta parcial/falhada; cache válida anterior preservada.")
    ext_fixtures = api_cache.get("fixtures") or []
else:
    ext_fixtures = api_cache.get("fixtures") or []
    if fixture_cache_date != TODAY.isoformat() and fixture_retry_after and NOW < fixture_retry_after:
        api_cache["fixturesStatus"] = "stale_cache" if ext_fixtures else "retry_backoff"

# 2) Team and venue profiles: only fetch when fixtures are available.
team_retry_after = parse_dt(api_cache.get("teamsRetryAfter"))
refresh_teams = bool(ext_fixtures) and api_cache.get("teamsFetchedDate") != TODAY.isoformat() and (
    not team_retry_after or NOW >= team_retry_after
)
if refresh_teams:
    team_profiles_new = {}
    teams_complete = True
    season = TODAY.year if TODAY.month >= 7 else TODAY.year - 1
    api_cache["teamsAttemptedAt"] = NOW.isoformat()
    for league_name, (league_id, country_code) in LEAGUES.items():
        rows = api_football("teams", {"league":league_id,"season":season})
        if rows is None:
            teams_complete = False
        else:
            for row in rows:
                team = row.get("team") or {}
                if team.get("id"):
                    team_profiles_new[str(team["id"])] = {"team":team,"venue":row.get("venue") or {}}
        time.sleep(0.15)
    if teams_complete:
        api_cache["teams"] = team_profiles_new
        api_cache["teamsFetchedDate"] = TODAY.isoformat()
        api_cache["teamsStatus"] = "success"
        api_cache.pop("teamsRetryAfter", None)
    else:
        api_cache["teamsStatus"] = "partial_failure"
        api_cache["teamsRetryAfter"] = (NOW + datetime.timedelta(hours=6)).isoformat()
        print("API-Football teams: resposta parcial/falhada; perfis anteriores preservados.")
team_profiles = api_cache.get("teams") or {}

# Match by competition, normalized home/away names and kickoff time (±4 hours).
mapped = {}
for dt, mid, match in upcoming:
    league_name = match.get("league")
    league_info = LEAGUES.get(league_name)
    if not league_info:
        continue
    league_id = league_info[0]
    home_name = norm_name((match.get("home_team") or {}).get("name"))
    away_name = norm_name((match.get("away_team") or {}).get("name"))
    candidates = []
    for ext in ext_fixtures:
        if ((ext.get("league") or {}).get("id") != league_id):
            continue
        teams = ext.get("teams") or {}
        if norm_name((teams.get("home") or {}).get("name")) != home_name:
            continue
        if norm_name((teams.get("away") or {}).get("name")) != away_name:
            continue
        ext_dt = parse_dt((ext.get("fixture") or {}).get("date"))
        if ext_dt and abs((ext_dt - dt).total_seconds()) <= 4 * 3600:
            candidates.append((abs((ext_dt - dt).total_seconds()), ext))
    if candidates:
        ext = min(candidates, key=lambda x:x[0])[1]
        mapped[mid] = ext

# 3) Lesões: guardar resultado vazio apenas quando todas as consultas necessárias
# terminaram corretamente. Uma falha parcial nunca significa "sem lesões".
injuries_fetched = api_cache.get("injuriesFetchedAt")
injuries_retry_after = parse_dt(api_cache.get("injuriesRetryAfter"))
refresh_injuries = True
if injuries_fetched:
    last = parse_dt(injuries_fetched)
    refresh_injuries = not last or (NOW-last).total_seconds() >= 24*3600
if injuries_retry_after and NOW < injuries_retry_after:
    refresh_injuries = False
if refresh_injuries and mapped:
    injury_ids = []
    eligible_coverage = False
    for _, mid, _ in upcoming:
        if len(injury_ids) >= 60:
            break
        ext = mapped.get(mid)
        if not ext:
            continue
        league_id = str((ext.get("league") or {}).get("id") or "")
        if (api_cache.get("coverage",{}).get(league_id,{}) or {}).get("injuries",False):
            eligible_coverage = True
            fixture_id = str((ext.get("fixture") or {}).get("id") or "")
            if fixture_id:
                injury_ids.append(fixture_id)
    if injury_ids:
        injury_map_new = {}
        injuries_complete = True
        for start in range(0, len(injury_ids), 20):
            rows = api_football("injuries", {"ids": "-".join(injury_ids[start:start+20])})
            if rows is None:
                injuries_complete = False
                continue
            for row in rows:
                fixture_id = str((row.get("fixture") or {}).get("id") or "")
                if fixture_id:
                    injury_map_new.setdefault(fixture_id, []).append(row)
            time.sleep(0.15)
        if injuries_complete:
            api_cache["injuriesByFixture"] = injury_map_new
            api_cache["injuriesFetchedAt"] = NOW.isoformat()
            api_cache["injuriesStatus"] = "success"
            api_cache.pop("injuriesRetryAfter", None)
        else:
            api_cache["injuriesStatus"] = "partial_failure"
            api_cache["injuriesRetryAfter"] = (NOW + datetime.timedelta(hours=6)).isoformat()
            print("API-Football injuries: lote parcial/falhado; cache anterior preservada.")
    elif not eligible_coverage:
        api_cache["injuriesStatus"] = "not_covered"
    else:
        api_cache["injuriesStatus"] = "no_eligible_fixtures"


# 4) Odds and independent predictions are context only. Shared request ceiling:
# 18 league/fixture/team calls + up to 3 injury batches + 4 odds + 4 predictions.

for dt, mid, match in upcoming:
    ext = mapped.get(mid)
    if not ext:
        continue
    fixture_id = str((ext.get("fixture") or {}).get("id") or "")
    if not fixture_id:
        continue
    context = match.setdefault("context", {})
    external = context.setdefault("apiFootball", {})
    external["fixtureId"] = fixture_id
    external["venue"] = (ext.get("fixture") or {}).get("venue") or {}
    external["league"] = ext.get("league") or {}
    ext_teams = ext.get("teams") or {}
    home_ext_id = str((ext_teams.get("home") or {}).get("id") or "")
    away_ext_id = str((ext_teams.get("away") or {}).get("id") or "")
    home_profile = team_profiles.get(home_ext_id) or {}
    away_profile = team_profiles.get(away_ext_id) or {}
    external["homeTeamVenue"] = home_profile.get("venue") or {}
    external["awayTeamVenue"] = away_profile.get("venue") or {}
    fixture_venue_id = str((external.get("venue") or {}).get("id") or "")
    home_venue = home_profile.get("venue") or {}
    external["venueDetails"] = home_venue if fixture_venue_id and str(home_venue.get("id") or "") == fixture_venue_id else {}
    league_info = LEAGUES.get(match.get("league"))
    country_code = league_info[1] if league_info else None
    match_city = (external.get("venue") or {}).get("city")
    match_place = geocode_city(match_city,country_code,weather_cache) if match_city else None
    home_city = (home_profile.get("venue") or {}).get("city")
    away_city = (away_profile.get("venue") or {}).get("city")
    home_place = geocode_city(home_city,country_code,weather_cache) if home_city else None
    away_place = geocode_city(away_city,country_code,weather_cache) if away_city else None
    external["travel"] = {
        "homeTeamCity":home_city,"awayTeamCity":away_city,"matchCity":match_city,
        "homeDistanceKm":haversine_km(home_place,match_place),
        "awayDistanceKm":haversine_km(away_place,match_place),
        "method":"distância geográfica em linha reta entre cidades; não é rota rodoviária/aérea"
    }
    injuries = (api_cache.get("injuriesByFixture") or {}).get(fixture_id)
    coverage = api_cache.get("coverage",{}).get(str((ext.get("league") or {}).get("id") or ""),{}) or {}
    if injuries is not None:
        external["injuries"] = injuries
    elif api_cache.get("injuriesStatus") == "success" and api_cache.get("injuriesFetchedAt") and coverage.get("injuries",False):
        external["injuries"] = []
    elif not coverage.get("injuries",False):
        external["injuriesUnavailable"] = "sem cobertura declarada para esta liga/época"
    else:
        external["injuriesUnavailable"] = "consulta sem resposta completa validada; ausência não confirmada"
    external["injuriesFetchedAt"] = api_cache.get("injuriesFetchedAt")

    mapped_order = [candidate_id for _,candidate_id,_ in upcoming if mapped.get(candidate_id)]
    league_id = str((ext.get("league") or {}).get("id") or "")
    coverage = api_cache.get("coverage",{}).get(league_id,{}) or {}
    if (len(mapped_order) <= MAX_ODDS_AND_PREDICTIONS or mid in mapped_order[:MAX_ODDS_AND_PREDICTIONS]):
        for field, endpoint, coverage_key in (("odds","odds","odds"),("prediction","predictions","predictions")):
            if not coverage.get(coverage_key,False):
                external[field+"Unavailable"] = "sem cobertura declarada para esta liga/época"
                continue
            fetched = external.get(field + "FetchedAt")
            last = parse_dt(fetched) if fetched else None
            retry_after = parse_dt(external.get(field + "RetryAfter"))
            if last and (NOW-last).total_seconds() < 24*3600:
                continue
            if retry_after and NOW < retry_after:
                continue
            result = api_football(endpoint, {"fixture": fixture_id})
            if result is not None:
                external[field] = result
                external[field + "FetchedAt"] = NOW.isoformat()
                external.pop(field + "RetryAfter", None)
            else:
                external[field + "RetryAfter"] = (NOW + datetime.timedelta(hours=6)).isoformat()
            time.sleep(0.15)

    # 4) Weather by the venue city. Open-Meteo needs a place coordinate; it is
    # never guessed from a club name. Geocoding is country-checked before use.
    venue = external.get("venue") or {}
    city = venue.get("city")
    place = geocode_city(city,country_code,weather_cache) if city and country_code else None
    if place and isinstance(place.get("latitude"),(int,float)) and isinstance(place.get("longitude"),(int,float)):
        place_key = norm_name(city) + "|" + country_code
        forecasts = weather_cache.setdefault("forecasts", {})
        forecast = forecasts.get(place_key)
        last_forecast = parse_dt((forecast or {}).get("fetchedAt"))
        if not last_forecast or (NOW-last_forecast).total_seconds() >= 6*3600:
            payload = open_meteo(OPEN_METEO_FORECAST, {
                "latitude":place["latitude"],"longitude":place["longitude"],
                "hourly":"temperature_2m,precipitation_probability,precipitation,wind_speed_10m,wind_gusts_10m,weather_code",
                "forecast_days":7,"timezone":"UTC"
            })
            if payload and payload.get("hourly"):
                forecasts[place_key] = {"fetchedAt":NOW.isoformat(),"hourly":payload["hourly"],"timezone":payload.get("timezone")}
                forecast = forecasts[place_key]
        if forecast and forecast.get("hourly"):
            hourly = forecast["hourly"]
            times = hourly.get("time") or []
            if times:
                nearest = min(range(len(times)), key=lambda i:abs(((parse_dt(times[i]) or dt)-dt).total_seconds()))
                delta = abs(((parse_dt(times[nearest]) or dt)-dt).total_seconds())
                if delta <= 90*60:
                    def at(key):
                        values = hourly.get(key) or []
                        return values[nearest] if nearest < len(values) else None
                    code = at("weather_code")
                    context["weather"] = {
                        "source":"Open-Meteo","city":place.get("name"),"country":place.get("country"),
                        "forecastTime":times[nearest],"temperatureC":at("temperature_2m"),
                        "precipitationProbability":at("precipitation_probability"),
                        "precipitationMm":at("precipitation"),"windKmh":at("wind_speed_10m"),
                        "windGustKmh":at("wind_gusts_10m"),"weatherCode":code,
                        "description":weather_label(code),"fetchedAt":NOW.isoformat()
                    }
    context["apiFootball"]["lastUpdated"] = api_cache.get("lastSuccessAt")

data["providers"] = providers
data["updatedAt"] = NOW.isoformat()
atomic_json(DATA_PATH, data)
print(json.dumps({
    "apiFootballStatus":api_cache.get("fixturesStatus", "not_checked"),
    "apiFootballFixtures":len(ext_fixtures),
    "mappedUpcoming":len(mapped),
    "injuriesStatus":api_cache.get("injuriesStatus", "not_checked"),
    "injuriesFixtures":len(api_cache.get("injuriesByFixture") or {}),
    "coverageLeagues":len(api_cache.get("coverage") or {}),
    "apiFootballCallsToday":api_cache.get("apiCallsToday", 0),
    "apiFootballLastSuccessAt":api_cache.get("lastSuccessAt"),
    "weatherPlaces":len(weather_cache.get("places") or {}),
    "weatherForecastPlaces":len(weather_cache.get("forecasts") or {}),
    "oddsAndPredictionsLimit":MAX_ODDS_AND_PREDICTIONS,
    "estimatedApiFootballDailyRequestCeiling":EXTERNAL_DAILY_REQUESTS
}, ensure_ascii=False))
