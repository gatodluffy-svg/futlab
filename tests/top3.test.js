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


// Supabase: historical frequencies are shown only with a usable home/away sample.
const contextMatch = { ...match, id: "ctx-1", league: "L1" };
global.FutLabModelContext = {
  teams: {
    "L1|Casa Teste": { home: { matches: 6, scoredAtLeastOneMatches: 5, wonOrDrewMatches: 4, over15Matches: 4, avgGoalsFor: 1.8, avgGoalsAgainst: 1.0 } },
    "L1|Fora Teste": { away: { matches: 6, scoredAtLeastOneMatches: 4, wonOrDrewMatches: 3, over15Matches: 5, avgGoalsFor: 1.4, avgGoalsAgainst: 1.7 } }
  },
  weather: {}
};
const richPicks = window.FutLabTop3(contextMatch, { ...input, lh: 2.1, la: 2.0, probs: [34, 33, 33] }, false);
assert.ok(richPicks.some(x => x.market === "Golos casa · 1+" && x.historical?.successes === 5 && x.historical?.total === 6),
  "Casa +0.5 mostra frequência real quando há pelo menos cinco jogos");
assert.ok(richPicks.some(x => x.market === "Golos fora · 1+" && x.historical?.successes === 4 && x.historical?.total === 6),
  "Fora +0.5 mostra frequência real quando há pelo menos cinco jogos");
assert.ok(richPicks.some(x => x.market === "Golos totais · O1.5" && x.historical?.successes === 9 && x.historical?.total === 12),
  "Mais de 1,5 mostra a frequência combinada observada");
assert.ok(richPicks.every(x => x.reason.includes("Histórico observado:")), "frequência fica ao lado da probabilidade estimada");

// Dupla hipótese: a frequência 1X/X2 usa o histórico da condição casa/fora correcta.
const doublePicks = window.FutLabTop3(contextMatch, { ...input, lh: 1, la: 1, probs: [55, 25, 20] }, false);
const doublePick = doublePicks.find(x => x.market === "Dupla hipótese");
assert.ok(doublePick && doublePick.historical, "dupla hipótese exibe frequência observada quando existe amostra");
assert.equal(doublePick.historical.successes, 4, "1X/X2 usa vitórias ou empates observados");

// Amostras pequenas: sem frequência estimada e sem ajuste Supabase nas lambdas.
global.FutLabModelContext = {
  teams: {
    "L1|Casa Teste": { home: { matches: 4, scoredAtLeastOneMatches: 3, wonOrDrewMatches: 3, over15Matches: 2, avgGoalsFor: 2.8, avgGoalsAgainst: 0.5 } },
    "L1|Fora Teste": { away: { matches: 4, scoredAtLeastOneMatches: 3, wonOrDrewMatches: 2, over15Matches: 3, avgGoalsFor: 2.4, avgGoalsAgainst: 0.8 } }
  },
  weather: {}
};
const smallSamplePicks = window.FutLabTop3(contextMatch, { ...input, lh: 2.1, la: 2.0, probs: [34, 33, 33] }, false);
assert.ok(smallSamplePicks.every(x => !x.historical), "não apresenta frequências com menos de cinco jogos");
assert.ok(smallSamplePicks.every(x => !x.reason.includes("Supabase:")), "não aplica ajuste Supabase com amostra pequena");

// Open-Meteo: só aplica ajuste para previsão recente e alinhada com a hora do encontro.
global.FutLabModelContext = {
  teams: {},
  weather: {
    "ctx-1": {
      updatedAt: new Date().toISOString(),
      forecastFor: contextMatch.date,
      precipitationProbability: 80,
      precipitationMm: 2.2,
      windSpeedKmh: 48,
      weatherCode: 95
    }
  }
};
const weatherPicks = window.FutLabTop3(contextMatch, { ...input, lh: 2.1, la: 2.0, probs: [34, 33, 33] }, false);
assert.ok(weatherPicks.some(x => x.reason.includes("Open-Meteo:")), "Open-Meteo ajusta suavemente quando a previsão é válida");
global.FutLabModelContext.weather["ctx-1"].updatedAt = new Date(Date.now() - 72 * 3600000).toISOString();
const staleWeatherPicks = window.FutLabTop3(contextMatch, { ...input, lh: 2.1, la: 2.0, probs: [34, 33, 33] }, false);
assert.ok(staleWeatherPicks.every(x => !x.reason.includes("Open-Meteo:")), "meteorologia antiga não afecta as previsões");


// Rest is calculated from official finished fixtures already present in data.json.
global.FutLabCalendarMatches = [
  { id: "prev-home", date: "2026-12-29T10:00:00Z", home: "Casa Teste", away: "Outro", status: "FINISHED", hg: 1, ag: 0 },
  { id: "prev-away", date: "2026-12-27T20:00:00Z", home: "Outro", away: "Fora Teste", status: "FINISHED", hg: 0, ag: 1 },
  { id: "not-final", date: "2026-12-31T10:00:00Z", home: "Casa Teste", away: "Outro", status: "SCHEDULED", hg: null, ag: null }
];
assert.ok(Math.abs(window.FutLabRestDaysFromCalendar(
  { id: "rest-test", date: "2027-01-01T20:00:00Z" }, "Casa Teste"
) - 3.4166667) < 0.001, "descanso casa vem do último jogo oficial concluído");
assert.ok(Math.abs(window.FutLabRestDaysFromCalendar(
  { id: "rest-test", date: "2027-01-01T20:00:00Z" }, "Fora Teste"
) - 5) < 0.001, "descanso fora usa a partida oficial anterior da equipa visitante");
assert.equal(window.FutLabFatigueFactor(4), 0, "quatro dias completos não geram penalização");
assert.equal(window.FutLabFatigueFactor(3), 0.005, "três dias geram ajuste pequeno de 0,5%");
assert.equal(window.FutLabFatigueFactor(0), 0.015, "penalização de fadiga tem limite de 1,5%");
assert.equal(window.FutLabFatigueFactor(null), 0, "sem histórico não inventa fadiga");
global.FutLabCalendarMatches = [];


// Missing calendar history means no fatigue adjustment, even if an external team object carries lastPlayed.
global.FutLabCalendarMatches = [];
assert.equal(window.FutLabRestDaysFromCalendar(
  { id: "no-rest-data", date: "2027-01-01T20:00:00Z" }, "Casa Teste"
), null, "sem jogo anterior oficial em data.json o descanso fica desconhecido");


// Fallback without PitchAPI keeps the original 1X2 probabilities but adjusts goal lambdas for short rest.
global.FutLabModelContext = { teams: {}, weather: {} };
global.FutLabTeamStats = {};
global.FutLabCalendarMatches = [
  { id: "last-home", date: "2026-12-30T20:00:00Z", home: "Casa Fallback", away: "Outro", status: "FINISHED", hg: 2, ag: 1 },
  { id: "last-away", date: "2026-12-27T20:00:00Z", home: "Outro", away: "Fora Fallback", status: "FINISHED", hg: 0, ag: 1 }
];
const fallbackMatch = { id: "fallback-fatigue", league: "L1", home: "Casa Fallback", away: "Fora Fallback", date: "2027-01-01T20:00:00Z" };
const fallbackInput = { probs: [0, 100, 0], lh: 2, la: 1, over25: 0.3, btts: 0.4 };
const restedFallback = window.FutLabTop3(fallbackMatch, fallbackInput, false);
global.FutLabCalendarMatches = [
  { id: "last-home", date: "2026-12-31T20:00:00Z", home: "Casa Fallback", away: "Outro", status: "FINISHED", hg: 2, ag: 1 },
  { id: "last-away", date: "2026-12-27T20:00:00Z", home: "Outro", away: "Fora Fallback", status: "FINISHED", hg: 0, ag: 1 }
];
const tiredFallback = window.FutLabTop3(fallbackMatch, fallbackInput, false);
assert.equal(tiredFallback.find(x => x.market === "Resultado").prob, 100,
  "fadiga não altera as probabilidades 1X2 base quando falta PitchAPI");
assert.ok(
  tiredFallback.find(x => x.market === "Golos casa · 1+")?.prob <
  restedFallback.find(x => x.market === "Golos casa · 1+")?.prob,
  "fallback reduz apenas a probabilidade de golos da equipa com descanso inferior a quatro dias"
);
assert.ok(tiredFallback.some(x => x.reason.includes("Fadiga:")),
  "o ajuste de fadiga no fallback é explicitado");
global.FutLabCalendarMatches = [];


// Betclic is the execution price for EV/TOP 3; market average is used only when Betclic lacks a market.
const betclicOddsMatch = {
  id: "betclic-priority",
  home: "Casa Teste Odds",
  away: "Fora Teste Odds",
  odds: {
    source: "The Odds API",
    updatedAt: new Date().toISOString(),
    bookmakers: [
      { key: "pinnacle", title: "Pinnacle", markets: {
        h2h: { outcomes: [
          { name: "Casa Teste Odds", price: 3.2 },
          { name: "Draw", price: 3.4 },
          { name: "Fora Teste Odds", price: 2.3 }
        ]},
        totals: { outcomes: [
          { name: "Over", point: 2.5, price: 1.9 },
          { name: "Under", point: 2.5, price: 2.0 }
        ]}
      }},
      { key: "betclic_fr", title: "Betclic FR", markets: {
        h2h: { outcomes: [
          { name: "Casa Teste Odds", price: 2.8 },
          { name: "Draw", price: 3.2 },
          { name: "Fora Teste Odds", price: 2.9 }
        ]}
      }},
      { key: "betclic_pt", title: "Betclic", markets: {
        h2h: { outcomes: [
          { name: "Casa Teste Odds", price: 2.4 },
          { name: "Draw", price: 3.0 },
          { name: "Fora Teste Odds", price: 3.2 }
        ]}
      }},
      { key: "book-b", title: "Book B", markets: {
        totals: { outcomes: [
          { name: "Over", point: 2.5, price: 2.1 },
          { name: "Under", point: 2.5, price: 1.8 }
        ]}
      }}
    ]
  }
};
const betclicOddsSummary = window.FutLabOddsForMatch(betclicOddsMatch);
const betclicHome = betclicOddsSummary.h2h.find(x => x.key === "home");
assert.equal(betclicHome.price, 2.4, "a cotação Betclic PT tem prioridade sobre a melhor odd de outras casas");
assert.equal(betclicHome.bookmaker, "Betclic", "a casa apresentada é Betclic");
assert.equal(betclicHome.priceSource, "Betclic", "a origem da cotação é Betclic");
const betclicResultQuote = window.FutLabOddsForPick(betclicOddsMatch, {
  market: "Resultado", label: "Vitória de Casa Teste Odds", prob: 55
});
assert.equal(betclicResultQuote.price, 2.4, "o EV usa a cotação Betclic");
assert.ok(Math.abs(betclicResultQuote.ev - 32) < 0.001, "o EV é calculado com a odd Betclic, sem alterar a probabilidade do modelo");
const marketFallbackQuote = window.FutLabOddsForPick(betclicOddsMatch, {
  market: "Golos", label: "Mais de 2,5 golos", prob: 60
});
assert.equal(marketFallbackQuote.price, 2.0, "sem mercado de golos Betclic, usa a média das odds disponíveis");
assert.equal(marketFallbackQuote.bookmaker, "Média do mercado", "o fallback identifica claramente a média do mercado");
assert.equal(marketFallbackQuote.priceSource, "market-average", "o fallback fica identificável na estrutura");
console.log("BETCLIC ODDS PRIORITY TESTS: PASS");


// A partial Betclic market is treated as not yet open: use the non-Betclic market average as a whole.
const partialBetclicMatch = {
  id: "betclic-partial",
  home: "Casa Parcial",
  away: "Fora Parcial",
  odds: {
    source: "The Odds API",
    bookmakers: [
      { key: "betclic_pt", title: "Betclic PT", markets: {
        h2h: { outcomes: [
          { name: "Casa Parcial", price: 2.1 },
          { name: "Fora Parcial", price: 3.1 }
        ]}
      }},
      { key: "pinnacle", title: "Pinnacle", markets: {
        h2h: { outcomes: [
          { name: "Casa Parcial", price: 3.2 },
          { name: "Draw", price: 3.4 },
          { name: "Fora Parcial", price: 2.3 }
        ]}
      }},
      { key: "winamax_fr", title: "Winamax", markets: {
        h2h: { outcomes: [
          { name: "Casa Parcial", price: 2.8 },
          { name: "Draw", price: 3.2 },
          { name: "Fora Parcial", price: 2.9 }
        ]}
      }}
    ]
  }
};
const partialFallback = window.FutLabOddsForMatch(partialBetclicMatch);
assert.equal(partialFallback.h2h.find(x => x.key === "home").price, 3.0,
  "um h2h parcial da Betclic não deve ser misturado; usa a média do mercado completo");
assert.equal(partialFallback.h2h.find(x => x.key === "home").bookmaker, "Média do mercado",
  "o fallback é identificado quando a Betclic ainda não disponibiliza o mercado completo");
assert.equal(partialFallback.h2h.find(x => x.key === "home").priceSource, "market-average",
  "o fallback de mercado fica explícito na cotação");
console.log("BETCLIC PARTIAL MARKET FALLBACK TESTS: PASS");


// Cup and European fixtures contribute to rest days even when the target is a league match.
global.FutLabCalendarMatches = [
  { id: "cup-last", league: "CUP", date: "2026-12-31T14:00:00Z", home: "Casa Teste", away: "Outra Equipa", status: "FINISHED", hg: 2, ag: 1 },
  { id: "league-older", league: "L1", date: "2026-12-29T20:00:00Z", home: "Casa Teste", away: "Rival", status: "FINISHED", hg: 1, ag: 0 },
  { id: "away-last", league: "CUP", date: "2026-12-27T20:00:00Z", home: "Outra", away: "Fora Teste", status: "FINISHED", hg: 0, ag: 1 }
];
const cupRestMatch = { id: "cup-rest-target", league: "L1", home: "Casa Teste", away: "Fora Teste", date: "2027-01-01T20:00:00Z" };
assert.ok(Math.abs(window.FutLabRestDaysFromCalendar(cupRestMatch, "Casa Teste") - 1.25) < 0.001,
  "dias de descanso usa a última partida oficial de qualquer competição, incluindo taças");
assert.ok(Math.abs(window.FutLabRestDaysFromCalendar(cupRestMatch, "Fora Teste") - 5) < 0.001,
  "a última partida conhecida de cada equipa continua a ser independente");
console.log("CUP COMPETITION REST DAYS TESTS: PASS");
