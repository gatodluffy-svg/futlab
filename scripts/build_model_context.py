#!/usr/bin/env python3
"""Build a compact public model context from Supabase history and Open-Meteo.
A manual repository change to this file also refreshes aggregates after data refreshes and bot-authored backfills.

The service-role key is used only in GitHub Actions. Only team-level aggregates and
kickoff weather are published; raw Supabase rows and credentials are never written.
"""
import datetime as dt
import json
import os
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / "data.json"
OUTPUT_PATH = ROOT / "model-context.json"
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip()
SUPABASE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "").strip()
UTC = dt.timezone.utc
LISBON = ZoneInfo("Europe/Lisbon")
PAGE_SIZE = 1000
WEATHER_LOOKAHEAD_DAYS = 7
MAX_COORDINATES_PER_REQUEST = 25
USER_AGENT = "FutLab/1.0 (model-context; Open-Meteo attribution)"

# City-centre coordinates are adequate for a stadium forecast and avoid false precision.
CITY_COORDS = {
    "funchal": (32.65, -16.91), "braga": (41.55, -8.43), "barcelos": (41.53, -8.62),
    "arouca": (40.93, -8.25), "porto": (41.16, -8.63), "lisboa": (38.72, -9.14),
    "amadora": (38.75, -9.24), "vila das aves": (41.36, -8.41), "viseu": (40.66, -7.91),
    "tondela": (40.52, -8.08), "alverca": (38.90, -9.04), "ponta delgada": (37.74, -25.67),
    "famalicao": (41.41, -8.52), "estoril": (38.71, -9.40), "moreira de conegos": (41.38, -8.34),
    "vila do conde": (41.35, -8.74), "guimaraes": (41.44, -8.30),
    "london": (51.51, -0.13), "manchester": (53.48, -2.24), "liverpool": (53.41, -2.98),
    "birmingham": (52.49, -1.90), "newcastle": (54.98, -1.61), "brighton": (50.82, -0.14),
    "bournemouth": (50.72, -1.88), "sunderland": (54.91, -1.38), "nottingham": (52.95, -1.15),
    "leeds": (53.80, -1.55), "burnley": (53.79, -2.25), "ipswich": (52.06, 1.15),
    "hull": (53.75, -0.34), "coventry": (52.41, -1.51), "wolverhampton": (52.59, -2.13),
    "brentford": (51.49, -0.31), "aston villa": (52.51, -1.88), "fulham": (51.47, -0.21),
    "crystal palace": (51.40, -0.09), "everton": (53.44, -2.97), "arsenal": (51.55, -0.11),
    "barcelona": (41.39, 2.17), "madrid": (40.42, -3.70), "bilbao": (43.26, -2.93),
    "sevilla": (37.39, -5.99), "valencia": (39.47, -0.38), "villarreal": (39.94, -0.10),
    "girona": (41.98, 2.82), "elche": (38.27, -0.70), "getafe": (40.31, -3.73),
    "vitoria-gasteiz": (42.85, -2.67), "palma": (39.57, 2.65), "oviedo": (43.36, -5.85),
    "santander": (43.46, -3.81), "pamplona": (42.81, -1.65), "vigo": (42.24, -8.72),
    "coruna": (43.36, -8.41), "barcelona espanyol": (41.38, 2.12),
    "milan": (45.46, 9.19), "rome": (41.90, 12.50), "turin": (45.07, 7.69),
    "florence": (43.77, 11.25), "bologna": (44.49, 11.34), "naples": (40.85, 14.27),
    "bergamo": (45.70, 9.67), "cagliari": (39.22, 9.12), "como": (45.81, 9.08),
    "genoa": (44.41, 8.93), "parma": (44.80, 10.33), "udine": (46.07, 13.24),
    "cremona": (45.13, 10.02), "pisa": (43.72, 10.40), "monza": (45.58, 9.27),
    "sassuolo": (44.55, 10.78), "lecce": (40.35, 18.17), "verona": (45.44, 10.99),
    "venice": (45.44, 12.33), "frosinone": (41.64, 13.35),
    "munich": (48.14, 11.58), "berlin": (52.52, 13.40), "dortmund": (51.51, 7.46),
    "frankfurt": (50.11, 8.68), "hamburg": (53.55, 9.99), "leipzig": (51.34, 12.37),
    "cologne": (50.94, 6.96), "mainz": (50.00, 8.27), "leverkusen": (51.03, 7.00),
    "monchengladbach": (51.18, 6.44), "augsburg": (48.37, 10.90), "freiburg": (47.999, 7.84),
    "paderborn": (51.72, 8.75), "elversberg": (49.31, 7.14), "bremen": (53.08, 8.80),
    "stuttgart": (48.78, 9.18), "wolfsburg": (52.42, 10.79), "hoffenheim": (49.24, 8.88),
    "paris": (48.86, 2.35), "monaco": (43.74, 7.43), "angers": (47.47, -0.55),
    "troyes": (48.30, 4.08), "lorient": (47.75, -3.37), "metz": (49.12, 6.18),
    "nantes": (47.22, -1.55), "le havre": (49.49, 0.11), "le mans": (48.00, 0.20),
    "lille": (50.63, 3.06), "nice": (43.70, 7.27), "lyon": (45.76, 4.84),
    "marseille": (43.30, 5.37), "strasbourg": (48.58, 7.75), "lens": (50.43, 2.83),
    "brest": (48.39, -4.49), "rennes": (48.11, -1.68), "toulouse": (43.60, 1.44),
}

TEAM_CITY = {
    "CS Marítimo": "funchal", "CS Maritimo": "funchal", "CD Nacional": "funchal",
    "Sporting Clube de Braga": "braga", "Gil Vicente FC": "barcelos", "FC Arouca": "arouca",
    "FC Porto": "porto", "Sporting Clube de Portugal": "lisboa", "Sport Lisboa e Benfica": "lisboa",
    "Casa Pia AC": "lisboa", "CF Estrela da Amadora": "amadora", "AVS": "vila das aves",
    "Académico de Viseu FC": "viseu", "CD Tondela": "tondela", "FC Alverca": "alverca",
    "CD Santa Clara": "ponta delgada", "FC Famalicão": "famalicao", "GD Estoril Praia": "estoril",
    "Moreirense FC": "moreira de conegos", "Rio Ave FC": "vila do conde", "Vitória SC": "guimaraes",
    "Arsenal FC": "arsenal", "Chelsea FC": "london", "Tottenham Hotspur FC": "london",
    "West Ham United FC": "london", "Fulham FC": "fulham", "Brentford FC": "brentford",
    "Crystal Palace FC": "crystal palace", "Manchester City FC": "manchester",
    "Manchester United FC": "manchester", "AFC Bournemouth": "bournemouth",
    "Aston Villa FC": "aston villa", "Brighton & Hove Albion FC": "brighton",
    "Burnley FC": "burnley", "Coventry City FC": "coventry", "Everton FC": "everton",
    "Hull City AFC": "hull", "Ipswich Town FC": "ipswich", "Leeds United FC": "leeds",
    "Liverpool FC": "liverpool", "Newcastle United FC": "newcastle", "Nottingham Forest FC": "nottingham",
    "Sunderland AFC": "sunderland", "Wolverhampton Wanderers FC": "wolverhampton",
    "FC Barcelona": "barcelona", "Real Madrid CF": "madrid", "Club Atlético de Madrid": "madrid",
    "Athletic Club": "bilbao", "Sevilla FC": "sevilla", "Valencia CF": "valencia",
    "Villarreal CF": "villarreal", "Girona FC": "girona", "Elche CF": "elche", "Getafe CF": "getafe",
    "Deportivo Alavés": "vitoria-gasteiz", "RCD Mallorca": "palma", "Real Oviedo": "oviedo",
    "Real Racing Club de Santander": "santander", "CA Osasuna": "pamplona", "RC Celta de Vigo": "vigo",
    "RC Deportivo La Coruña": "coruna", "RCD Espanyol de Barcelona": "barcelona espanyol",
    "AC Milan": "milan", "FC Internazionale Milano": "milan", "AS Roma": "rome", "SS Lazio": "rome",
    "Juventus FC": "turin", "Torino FC": "turin", "ACF Fiorentina": "florence",
    "Bologna FC 1909": "bologna", "SSC Napoli": "naples", "Atalanta BC": "bergamo",
    "Cagliari Calcio": "cagliari", "Como 1907": "como", "Genoa CFC": "genoa",
    "Parma Calcio 1913": "parma", "Udinese Calcio": "udine", "US Cremonese": "cremona",
    "AC Pisa 1909": "pisa", "AC Monza": "monza", "US Sassuolo Calcio": "sassuolo",
    "US Lecce": "lecce", "Hellas Verona FC": "verona", "Venezia FC": "venice", "Frosinone Calcio": "frosinone",
    "FC Bayern München": "munich", "Borussia Dortmund": "dortmund", "RB Leipzig": "leipzig",
    "1. FC Union Berlin": "berlin", "Hertha BSC": "berlin", "Eintracht Frankfurt": "frankfurt",
    "Hamburger SV": "hamburg", "FC St. Pauli 1910": "hamburg", "1. FC Köln": "cologne",
    "1. FSV Mainz 05": "mainz", "Bayer 04 Leverkusen": "leverkusen",
    "Borussia Mönchengladbach": "monchengladbach", "FC Augsburg": "augsburg",
    "SC Freiburg": "freiburg", "SC Paderborn 07": "paderborn", "SV 07 Elversberg": "elversberg",
    "SV Werder Bremen": "bremen", "VfB Stuttgart": "stuttgart", "VfL Wolfsburg": "wolfsburg",
    "TSG 1899 Hoffenheim": "hoffenheim", "Paris Saint-Germain FC": "paris", "Paris FC": "paris",
    "AS Monaco FC": "monaco", "Angers SCO": "angers", "ES Troyes AC": "troyes",
    "FC Lorient": "lorient", "FC Metz": "metz", "FC Nantes": "nantes", "Le Havre AC": "le havre",
    "Le Mans FC": "le mans", "Lille OSC": "lille", "OGC Nice": "nice",
    "Olympique Lyonnais": "lyon", "Olympique de Marseille": "marseille",
    "RC Strasbourg Alsace": "strasbourg", "Racing Club de Lens": "lens",
    "Stade Brestois 29": "brest", "Stade Rennais FC 1901": "rennes", "Toulouse FC": "toulouse",
}


def parse_dt(value):
    try:
        stamp = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=UTC)
        return stamp.astimezone(UTC)
    except (TypeError, ValueError):
        return None


def normalize_name(value):
    import unicodedata
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    for token in ("football club", "soccer club", "fc", "afc", "cf", "sc", "club", "clube"):
        text = text.replace(token, " ")
    return " ".join("".join(c if c.isalnum() else " " for c in text).split())


def number(value):
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip().replace("%", "").replace(",", ".")
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else None
    except (TypeError, ValueError):
        return None


def _supabase_response_status(response):
    status = getattr(response, "status", None)
    if status is None:
        getcode = getattr(response, "getcode", None)
        status = getcode() if callable(getcode) else 200
    try:
        return int(status)
    except (TypeError, ValueError):
        return 0


def _safe_url_label(value):
    """Return a URL without query/fragment data, which could contain credentials."""
    parsed = urllib.parse.urlsplit(str(value or ""))
    if not parsed.scheme or not parsed.netloc:
        return "URL indisponível"
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", ""))


def _supabase_url_checks(url):
    parsed = urllib.parse.urlsplit(str(url or "").strip())
    host = (parsed.hostname or "").lower()
    return {
        "https": parsed.scheme.lower() == "https",
        "projectHost": host.endswith(".supabase.co"),
        "rootPath": parsed.path in ("", "/"),
        "hasQuery": bool(parsed.query),
    }


def _decode_supabase_batch(response, raw, offset, endpoint):
    """Decode a PostgREST page without treating an empty 2xx response as JSON."""
    status = _supabase_response_status(response)
    headers = getattr(response, "headers", {}) or {}
    content_type = headers.get("Content-Type", headers.get("content-type", ""))
    geturl = getattr(response, "geturl", None)
    response_url = geturl() if callable(geturl) else endpoint
    if status == 204 or not raw or not raw.strip():
        print(
            "Supabase histórico sem conteúdo "
            f"(HTTP {status}, Content-Type {content_type or 'indisponível'}, offset {offset}); "
            "a leitura termina sem dados adicionais."
        )
        return [], True

    try:
        batch = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(
            "Supabase devolveu uma resposta não-JSON "
            f"(HTTP {status}, Content-Type {content_type or 'indisponível'}, offset {offset}, "
            f"endpoint {_safe_url_label(endpoint)}, resposta {_safe_url_label(response_url)}, "
            f"base URL checks {_supabase_url_checks(endpoint)})."
        ) from error

    if not isinstance(batch, list):
        raise RuntimeError(
            "Supabase devolveu um formato de histórico inesperado "
            f"(HTTP {status}, Content-Type {content_type or 'indisponível'}, offset {offset})."
        )
    return batch, False


def get_supabase_history(url, key, opener=urllib.request.urlopen):
    if not url or not key:
        return []
    endpoint = url.rstrip("/") + "/rest/v1/futlab_match_history"
    rows = []
    start = 0
    while True:
        params = urllib.parse.urlencode({
            "select": "match_id,league_code,kickoff,home_team,away_team,home_score,away_score,statistics",
            "order": "kickoff.asc",
            "limit": PAGE_SIZE,
            "offset": start,
        })
        request = urllib.request.Request(
            endpoint + "?" + params,
            headers={
                "apikey": key,
                "Authorization": "Bearer " + key,
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with opener(request, timeout=30) as response:
                raw = response.read()
                batch, terminal = _decode_supabase_batch(response, raw, start, endpoint + "?" + params)
        except urllib.error.HTTPError as error:
            raise RuntimeError(
                f"Supabase REST falhou (HTTP {error.code}, offset {start})."
            ) from error
        if terminal:
            break
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
        start += PAGE_SIZE
    print(f"Supabase histórico: {len(rows)} registos lidos.")
    return rows

def stat_for(statistics, team):
    key = normalize_name(team)
    for row in statistics or []:
        if normalize_name(row.get("team")) == key:
            return row
    return {}


def aggregate_history(rows):
    team_samples = defaultdict(lambda: {"home": [], "away": []})
    league_samples = defaultdict(lambda: {
        "home": {"sotFor": [], "sotAgainst": []},
        "away": {"sotFor": [], "sotAgainst": []},
    })
    for row in rows:
        league = row.get("league_code")
        home, away = row.get("home_team"), row.get("away_team")
        if not league or not home or not away:
            continue
        hg, ag = number(row.get("home_score")), number(row.get("away_score"))
        if hg is None or ag is None:
            continue
        statistics = row.get("statistics") or []
        hs, ass = stat_for(statistics, home), stat_for(statistics, away)
        home_sot, away_sot = number(hs.get("shotsOnTarget")), number(ass.get("shotsOnTarget"))
        teams = ((home, "home", hg, ag, home_sot, away_sot, hs),
                 (away, "away", ag, hg, away_sot, home_sot, ass))
        for team, venue, goals_for, goals_against, sot_for, sot_against, own_stats in teams:
            sample = {
                "kickoff": row.get("kickoff"),
                "goalsFor": goals_for,
                "goalsAgainst": goals_against,
                "scoredAtLeastOne": goals_for >= 1,
                "wonOrDrew": goals_for >= goals_against,
                "over15": goals_for + goals_against >= 2,
                "shotsOnTargetFor": sot_for,
                "shotsOnTargetAgainst": sot_against,
                "possession": number(own_stats.get("possession")),
            }
            team_samples[f"{league}|{team}"][venue].append(sample)
            if sot_for is not None and sot_against is not None:
                league_samples[league][venue]["sotFor"].append(sot_for)
                league_samples[league][venue]["sotAgainst"].append(sot_against)

    def summarize(samples):
        samples = sorted(samples, key=lambda x: str(x.get("kickoff") or ""))[-12:]
        keys = ("goalsFor", "goalsAgainst", "shotsOnTargetFor", "shotsOnTargetAgainst", "possession")
        result = {"matches": len(samples)}
        result["scoredAtLeastOneMatches"] = sum(1 for row in samples if row.get("scoredAtLeastOne") is True)
        result["wonOrDrewMatches"] = sum(1 for row in samples if row.get("wonOrDrew") is True)
        result["over15Matches"] = sum(1 for row in samples if row.get("over15") is True)
        for key in keys:
            values = [number(row.get(key)) for row in samples]
            values = [value for value in values if value is not None]
            result["avg" + key[0].upper() + key[1:]] = round(sum(values) / len(values), 3) if values else None
            if key.startswith("shots"):
                result[key + "Samples"] = len(values)
        return result

    teams = {key: {venue: summarize(samples) for venue, samples in venues.items()}
             for key, venues in team_samples.items()}
    league_averages = {}
    for league, venues in league_samples.items():
        league_averages[league] = {}
        for venue, metrics in venues.items():
            league_averages[league][venue] = {}
            for metric, values in metrics.items():
                league_averages[league][venue]["avg" + metric[0].upper() + metric[1:]] = (
                    round(sum(values) / len(values), 3) if values else None
                )
    return teams, league_averages


def weather_code_label(code):
    labels = {
        0: "céu limpo", 1: "maioritariamente limpo", 2: "parcialmente nublado", 3: "nublado",
        45: "nevoeiro", 48: "nevoeiro com geada", 51: "chuvisco ligeiro",
        53: "chuvisco moderado", 55: "chuvisco intenso", 61: "chuva ligeira",
        63: "chuva moderada", 65: "chuva intensa", 71: "neve ligeira",
        73: "neve moderada", 75: "neve intensa", 80: "aguaceiros ligeiros",
        81: "aguaceiros moderados", 82: "aguaceiros fortes", 95: "trovoada",
        96: "trovoada com granizo ligeiro", 99: "trovoada com granizo forte",
    }
    return labels.get(int(code), "condições variáveis") if code is not None else "sem descrição"


def weather_for_matches(matches, now, opener=urllib.request.urlopen):
    upcoming = []
    for match in matches or []:
        kickoff = parse_dt(match.get("date"))
        if kickoff and now <= kickoff <= now + dt.timedelta(days=WEATHER_LOOKAHEAD_DAYS):
            city = TEAM_CITY.get(match.get("home"))
            coords = CITY_COORDS.get(city) if city else None
            if coords:
                upcoming.append((match, kickoff, city, coords))
    unique = {}
    for _, _, city, coords in upcoming:
        unique[coords] = city
    locations = list(unique.items())
    weather = {}
    for start in range(0, len(locations), MAX_COORDINATES_PER_REQUEST):
        batch = locations[start:start + MAX_COORDINATES_PER_REQUEST]
        if not batch:
            continue
        params = urllib.parse.urlencode({
            "latitude": ",".join(str(item[0][0]) for item in batch),
            "longitude": ",".join(str(item[0][1]) for item in batch),
            "hourly": "temperature_2m,precipitation_probability,precipitation,wind_speed_10m,weather_code",
            "timezone": "Europe/Lisbon",
            "forecast_days": WEATHER_LOOKAHEAD_DAYS,
            "wind_speed_unit": "kmh",
            "precipitation_unit": "mm",
        })
        request = urllib.request.Request(
            "https://api.open-meteo.com/v1/forecast?" + params,
            headers={"Accept": "application/json", "User-Agent": USER_AGENT},
        )
        with opener(request, timeout=35) as response:
            payload = json.loads(response.read().decode("utf-8"))
        results = payload if isinstance(payload, list) else [payload]
        forecast_by_coord = {}
        for result in results:
            lat = number(result.get("latitude"))
            lon = number(result.get("longitude"))
            if lat is not None and lon is not None:
                forecast_by_coord[(round(lat, 2), round(lon, 2))] = result
        for match, kickoff, city, coords in upcoming:
            if coords not in {item[0] for item in batch}:
                continue
            result = forecast_by_coord.get((round(coords[0], 2), round(coords[1], 2)))
            if not result:
                continue
            hourly = result.get("hourly") or {}
            times = hourly.get("time") or []
            local_kickoff = kickoff.astimezone(LISBON).replace(tzinfo=None)
            nearest = min(range(len(times)), key=lambda i: abs(
                (dt.datetime.fromisoformat(times[i]) - local_kickoff).total_seconds()
            )) if times else None
            if nearest is None:
                continue
            forecast_time = dt.datetime.fromisoformat(times[nearest]).replace(tzinfo=LISBON)
            if abs((forecast_time - kickoff.astimezone(LISBON)).total_seconds()) > 90 * 60:
                continue
            def value(key):
                values = hourly.get(key) or []
                return number(values[nearest]) if nearest < len(values) else None
            code = value("weather_code")
            weather[str(match.get("id"))] = {
                "source": "Open-Meteo",
                "city": city,
                "forecastFor": kickoff.isoformat(),
                "forecastTime": forecast_time.isoformat(),
                "temperatureC": value("temperature_2m"),
                "precipitationProbability": value("precipitation_probability"),
                "precipitationMm": value("precipitation"),
                "windSpeedKmh": value("wind_speed_10m"),
                "weatherCode": int(code) if code is not None else None,
                "description": weather_code_label(code),
                "updatedAt": now.isoformat(),
            }
    return weather


def atomic_write(path, data):
    fd, temporary = tempfile.mkstemp(prefix=path.stem + "-", suffix=".json", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, ensure_ascii=False, separators=(",", ":"))
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def build_context(data, history_rows, now, weather_fetcher=weather_for_matches):
    teams, league_averages = aggregate_history(history_rows)
    weather = weather_fetcher(data.get("matches") or [], now)
    return {
        "source": "Supabase + Open-Meteo",
        "updatedAt": now.isoformat(),
        "supabaseHistoryMatches": len(history_rows),
        "teams": teams,
        "leagueAverages": league_averages,
        "weather": weather,
        "weatherAttribution": "Meteorologia: Open-Meteo (CC BY 4.0).",
    }


def main():
    if not DATA_PATH.exists():
        raise SystemExit("data.json em falta.")
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    now = dt.datetime.now(UTC)
    history = get_supabase_history(SUPABASE_URL, SUPABASE_KEY) if SUPABASE_URL and SUPABASE_KEY else []
    context = build_context(data, history, now)
    atomic_write(OUTPUT_PATH, context)
    print(json.dumps({
        "supabaseHistoryMatches": context["supabaseHistoryMatches"],
        "teamVenueSummaries": len(context["teams"]),
        "weatherMatches": len(context["weather"]),
        "updatedAt": context["updatedAt"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
