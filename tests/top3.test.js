const assert = require("node:assert/strict");
global.window = global;
require("../bets.js");

const match = { id: "unit-1", home: "Casa Teste", away: "Fora Teste", date: "2027-01-01T20:00:00Z" };
const input = { probs: [55, 25, 20], lh: 1.65, la: 0.9, over25: 0.48, btts: 0.42 };
const picks = window.FutLabTop3(match, input, false);

assert.equal(picks.length, 3, "TOP3 devolve exatamente três escolhas");
assert.deepEqual(picks.map(x => x.rank), [1, 2, 3], "ordem e rank são consistentes");
assert.equal(new Set(picks.map(x => x.market)).size, 3, "não repete mercados");
for (const pick of picks) {
  assert.ok(Number.isFinite(pick.prob), "probabilidade é numérica");
  assert.ok(pick.prob >= 0 && pick.prob <= 100, "probabilidade está entre 0 e 100");
  assert.ok(typeof pick.label === "string" && pick.label.length > 0, "mercado tem rótulo");
  assert.ok(typeof pick.reason === "string" && pick.reason.length > 0, "mercado tem explicação");
}
assert.ok(picks.every((x, i) => i === 0 || picks[i - 1].prob >= x.prob), "TOP3 ordenado por probabilidade decrescente");
assert.ok(picks.some(x => x.label.includes("Casa Teste")), "rótulos usam equipa correta");
const fractional = window.FutLabTop3(match, { ...input, probs: [0.55, 0.25, 0.20], lh: 0.1, la: 0.1, over25: 0.5, btts: 0.5 }, false);
assert.equal(fractional.find(x => x.market === "Resultado").prob, 55, "normaliza probabilidades expressas como frações");
assert.deepEqual(window.FutLabTop3(match, { ...input, probs: [0, 0, 0] }, false), [], "rejeita distribuição sem probabilidade");
assert.deepEqual(window.FutLabTop3(match, { ...input, probs: [-0.1, 0.6, 0.5] }, false), [], "rejeita probabilidades negativas");
console.log("TOP3 MODEL TESTS: PASS");

const liveWithoutStats = { ...match, live: { status: "1H", elapsed: 24, stats: [] } };
assert.deepEqual(window.FutLabTop3(liveWithoutStats, input, false), [], "não apresenta mercados pré-jogo como sugestões live sem estatísticas");
const liveWithStats = { ...match, live: { status: "1H", elapsed: 24, statsUpdatedAt: new Date().toISOString(), stats: [
  { team: "Casa Teste", corners: 4, shotsTotal: 8 },
  { team: "Fora Teste", corners: 1, shotsTotal: 5 }
] } };
const livePicks = window.FutLabTop3(liveWithStats, input, false);
assert.ok(livePicks.length > 0 && livePicks.length <= 2, "live devolve no máximo duas sugestões");
assert.ok(livePicks.every(x => x.reason.startsWith("LIVE · ")), "todas as sugestões live estão identificadas");
const staleLive = { ...match, live: { ...liveWithStats.live, status: "STALE" } };
assert.deepEqual(window.FutLabTop3(staleLive, input, false), [], "não sugere apostas num jogo sem estado live confirmado");

assert.ok(window.FutLabTop3(liveWithStats, null, false).length > 0, "mercados live não dependem de previsão pré-jogo");
assert.deepEqual(window.FutLabTop3(staleLive, null, false), [], "um estado antigo sem confirmação também não sugere mercados");

const staleStatsLive = { ...liveWithStats, live: {
  ...liveWithStats.live,
  statsUpdatedAt: new Date(Date.now() - 46 * 60 * 1000).toISOString()
} };
assert.deepEqual(window.FutLabTop3(staleStatsLive, input, false), [], "não usa estatísticas live com mais de 45 minutos");
const noStatsTimeLive = { ...liveWithStats, live: { ...liveWithStats.live, statsUpdatedAt: null } };
assert.deepEqual(window.FutLabTop3(noStatsTimeLive, input, false), [], "não apresenta TOP2 sem data de atualização das estatísticas");
