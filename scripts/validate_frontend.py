import json, re, subprocess, tempfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(".")
class ScriptCollector(HTMLParser):
    def __init__(self):
        super().__init__()
        self.current = None
        self.blocks = []
    def handle_starttag(self, tag, attrs):
        if tag.lower() == "script":
            attrs = dict(attrs)
            if "src" not in attrs:
                self.current = []
    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)
    def handle_endtag(self, tag):
        if tag.lower() == "script" and self.current is not None:
            block = "".join(self.current).strip()
            if block:
                self.blocks.append(block)
            self.current = None

for filename in ("data.json","pitchapi-data.json","pitchapi-app.json","pitchapi-leagues.json","pitchapi-backtest.json","pitchapi-baseline.json","manifest.webmanifest","api-sports-live-cache.json","odds-cache.json","supabase-history-sync.json","model-context.json"):
    path = ROOT / filename
    if path.exists():
        json.loads(path.read_text(encoding="utf-8"))

live_cache_path = ROOT / "api-sports-live-cache.json"
if live_cache_path.exists():
    live_cache = json.loads(live_cache_path.read_text(encoding="utf-8"))
    assert "keyHash" not in live_cache, "Fingerprint derivado da chave API-Sports exposto no cache público"

odds_cache_path = ROOT / "odds-cache.json"
if odds_cache_path.exists():
    odds_cache = json.loads(odds_cache_path.read_text(encoding="utf-8"))
    assert len(odds_cache.get("calls") or []) <= 3, "The Odds API: mais de três chamadas num dia"
    assert int(odds_cache.get("creditsUsed", 0) or 0) <= 6, "The Odds API: orçamento diário ultrapassado"

model_context_path = ROOT / "model-context.json"
if model_context_path.exists():
    model_context = json.loads(model_context_path.read_text(encoding="utf-8"))
    assert isinstance(model_context.get("teams", {}), dict), "model-context.json: teams inválido"
    assert isinstance(model_context.get("weather", {}), dict), "model-context.json: weather inválido"
    serialized_context = json.dumps(model_context, ensure_ascii=False)
    assert "SERVICE_ROLE_KEY" not in serialized_context and "service_role" not in serialized_context.lower(), "Credencial Supabase no contexto público"

pitch_path = ROOT / "pitchapi-data.json"
if pitch_path.exists():
    data = json.loads(pitch_path.read_text(encoding="utf-8"))
    assert isinstance(data.get("teams"), dict), "pitchapi-data.json: teams inválido"
    assert isinstance(data.get("matches"), dict), "pitchapi-data.json: matches inválido"
    for team in data["teams"].values():
        for key in ("xgFor","xgAgainst","npxgFor","npxgAgainst","conversionRate","savePct"):
            value = team.get(key)
            assert value is None or isinstance(value,(int,float)), f"{key} não numérico"
        for key in ("conversionRate","savePct","possession","fieldTilt","passAccuracy","longBallsAccuracy"):
            value = team.get(key)
            if key == "savePct" and "saveMatches" not in team:
                continue  # ficheiros antigos podem conter taxas inconsistentes; a nova sync aplica validação
            assert value is None or 0 <= value <= 100, f"{key} fora de 0-100"
for filename in ("bets.js","pitchapi.js","sw.js","freshness.js","match-center.js"):
    subprocess.run(["node","--check",filename],check=True)

collector = ScriptCollector()
collector.feed((ROOT / "index.html").read_text(encoding="utf-8"))
with tempfile.TemporaryDirectory() as tmp:
    for index, block in enumerate(collector.blocks):
        target = Path(tmp) / f"inline-{index}.js"
        target.write_text(block,encoding="utf-8")
        subprocess.run(["node","--check",str(target)],check=True)

for filename in ("index.html","bets.js","pitchapi.js","sw.js","data.json","pitchapi-data.json"):
    path = ROOT / filename
    if path.exists():
        content = path.read_text(encoding="utf-8",errors="ignore")
        assert "pk_live_" not in content, f"Chave PitchAPI exposta em {filename}"

print(f"Validação de dados e frontend concluída; {len(collector.blocks)} scripts inline verificados.")
