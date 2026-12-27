(() => {
  "use strict";
  const DATA_URL = "data.json";
  const LINEUPS_URL = "lineups.json";
  const PITCHAPI_URL = "pitchapi-app.json";
  const DATA_STALE_MS = 3 * 60 * 60 * 1000;
  const LINEUPS_STALE_MS = 3 * 60 * 60 * 1000;
  const CHECK_MS = 5 * 60 * 1000;
  const LIVE_STALE_MS = 45 * 60 * 1000;
  const LIVE_STATS_STALE_MS = 45 * 60 * 1000;
  const LIVE_STATUSES = new Set(["1H", "HT", "2H", "ET", "BT", "LIVE", "P", "SUSP", "INT"]);
  const CALENDAR_LIVE_STATUSES = new Set(["IN_PLAY", "PAUSED", "EXTRA_TIME", "PENALTY_SHOOTOUT", "LIVE"]);
  const sessionPredictionAt = new Date();

  const fmt = value => {
    if (!value) return "indisponível";
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return "indisponível";
    return date.toLocaleString("pt-PT", {
      day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit"
    });
  };
  const age = (value, now = Date.now()) => {
    const time = Date.parse(value);
    return Number.isFinite(time) ? now - time : Infinity;
  };

  function summarize(data, lineups, pitchData, now = Date.now()) {
    const matches = Array.isArray(data?.matches) ? data.matches : [];
    const leagues = new Set(matches.map(match => match.league).filter(Boolean));
    const calendarLive = matches.filter(match =>
      CALENDAR_LIVE_STATUSES.has(String(match.status || "").toUpperCase())
    );
    const activeLive = matches.filter(match =>
      match.live && LIVE_STATUSES.has(String(match.live.status || "").toUpperCase())
    );
    const liveAt = data?.liveUpdatedAt;
    const liveAge = age(liveAt, now);
    const missingLiveFeed = calendarLive.filter(match =>
      !match.live || !LIVE_STATUSES.has(String(match.live.status || "").toUpperCase())
    ).length;
    const freshStats = activeLive.filter(match =>
      age(match.live.statsUpdatedAt, now) <= LIVE_STATS_STALE_MS
    ).length;

    const lineupMatches = lineups?.matches && typeof lineups.matches === "object" ? lineups.matches : {};
    const history = lineups?.history && typeof lineups.history === "object" ? lineups.history : {};
    const checkedAt = lineups?.lastCheckedAt || lineups?.updatedAt || null;
    const confirmedLineups = Object.values(lineupMatches).filter(entry =>
      entry?.home?.confirmed && entry?.away?.confirmed
    ).length;
    // A recent file heartbeat does not make old cached predictions fresh.
    const staleLineupEntries = Object.values(lineupMatches).filter(entry => {
      if (entry?.home?.confirmed && entry?.away?.confirmed) return false;
      const checkedAge = age(entry?.checkedAt, now);
      return checkedAge > LINEUPS_STALE_MS || checkedAge < -5 * 60 * 1000;
    }).length;

    const teamCount = Object.keys(pitchData?.teams || {}).length;
    const profileCount = Object.keys(pitchData?.playerProfiles || {}).length;
    const pitchMatches = Object.keys(pitchData?.matches || {}).length;

    const dataAge = age(data?.updatedAt, now);
    const pitchAge = age(pitchData?.updatedAt, now);
    const lineupAge = age(checkedAt, now);
    const quotaPauseTime = Date.parse(pitchData?.quotaPauseUntil || "");
    const pitchQuotaPaused = Number.isFinite(quotaPauseTime) && quotaPauseTime > now;
    const staleData = dataAge > DATA_STALE_MS || dataAge < -5 * 60 * 1000;
    const stalePitch = !pitchData || pitchAge > DATA_STALE_MS || pitchAge < -5 * 60 * 1000;
    const staleLineups = !checkedAt || lineupAge > LINEUPS_STALE_MS || lineupAge < -5 * 60 * 1000 || staleLineupEntries > 0;
    const staleLive = calendarLive.length > 0 &&
      (liveAge > LIVE_STALE_MS || missingLiveFeed > 0);
    const staleLiveStats = activeLive.length > 0 && freshStats < activeLive.length;
    const futureTimestamp = dataAge < -5 * 60 * 1000 || pitchAge < -5 * 60 * 1000;

    let state = "Fontes de dados dentro dos limites de atualização";
    if (futureTimestamp) state = "Relógio ou dados com data futura";
    else if (staleData) state = "Calendário de jogos desatualizado";
    else if (pitchQuotaPaused) state = "PitchAPI temporariamente suspensa por limite de quota até " + fmt(pitchData.quotaPauseUntil);
    else if (stalePitch) state = "Análise PitchAPI desatualizada/indisponível";
    else if (staleLive) state = "Há jogos em curso sem dados live recentes";
    else if (staleLiveStats) state = "Estatísticas de jogos live desatualizadas";
    else if (staleLineups) state = "Dados recentes · consulta aos onzes a rever";

    const dataLabel = "Calendário: " + matches.length.toLocaleString("pt-PT") +
      " jogos · " + leagues.size + " ligas · " + fmt(data?.updatedAt);
    const liveLabel = "Em direto: " + calendarLive.length + " jogos em curso · " +
      activeLive.length + " com feed live · " +
      (liveAt ? "última resposta " + fmt(liveAt) : "sem resposta live válida") +
      (missingLiveFeed ? " · sem feed em " + missingLiveFeed : "") +
      (staleLive ? " · desatualizado" : "") +
      (activeLive.length ? " · estatísticas recentes " + freshStats + "/" + activeLive.length : "");
    const lineupLabel = "Onzes: " + Object.keys(lineupMatches).length +
      " jogos na janela · " + confirmedLineups + " confirmados · histórico de " +
      Object.keys(history).length + " equipas · última verificação " + fmt(checkedAt) +
      (staleLineupEntries ? " · " + staleLineupEntries + " previsões antigas" : "");
    const pitchLabel = "PitchAPI: " + teamCount + " equipas · " +
      profileCount.toLocaleString("pt-PT") + " perfis · " + pitchMatches +
      " jogos futuros · snapshot " + fmt(pitchData?.updatedAt) +
      (pitchQuotaPaused ? " · pausa por quota até " + fmt(pitchData.quotaPauseUntil) : "");

    return {
      state,
      stale: {
        data: staleData,
        pitch: stalePitch || pitchQuotaPaused,
        pitchQuotaPaused,
        lineups: staleLineups,
        live: staleLive,
        liveStats: staleLiveStats,
        futureTimestamp
      },
      labels: {
        data: dataLabel,
        live: liveLabel,
        prediction: "TOP 3: calculado nesta sessão · " + fmt(sessionPredictionAt),
        lineups: lineupLabel,
        pitch: pitchLabel
      },
      counts: {
        matches: matches.length,
        leagues: leagues.size,
        calendarLive: calendarLive.length,
        activeLive: activeLive.length,
        missingLiveFeed,
        freshStats,
        lineups: Object.keys(lineupMatches).length,
        confirmedLineups,
        staleLineupEntries,
        historyTeams: Object.keys(history).length,
        teams: teamCount,
        profiles: profileCount,
        pitchMatches,
        pitchQuotaPaused
      }
    };
  }

  const utils = { summarize, age, fmt };
  if (typeof module !== "undefined" && module.exports) module.exports = utils;
  if (typeof window !== "undefined") window.FutLabFreshnessUtils = utils;
  if (typeof document === "undefined") return;

  let updating = false;
  const create = () => {
    const status = document.querySelector(".status .wrap");
    if (!status || status.querySelector(".freshness-meta")) {
      return status?.querySelector(".freshness-meta") || null;
    }
    const meta = document.createElement("div");
    meta.className = "freshness-meta";
    meta.setAttribute("aria-live", "polite");
    meta.innerHTML =
      '<span class="freshness-state">A verificar atualidade dos dados…</span>' +
      '<span class="freshness-data">Calendário: a consultar</span>' +
      '<span class="freshness-live">Em direto: a consultar</span>' +
      '<span class="freshness-pred">TOP 3: a calcular</span>' +
      '<span class="freshness-lineups">Onzes: a consultar</span>' +
      '<span class="freshness-pitch">PitchAPI: a consultar</span>';
    status.append(meta);
    return meta;
  };

  const getJson = async url => {
    try {
      const response = await fetch(url, { cache: "no-store" });
      return response.ok ? await response.json() : null;
    } catch (error) {
      return null;
    }
  };

  const update = async () => {
    if (updating) return;
    const meta = create();
    if (!meta) return;
    updating = true;
    try {
      const [data, lineups, pitchData] = await Promise.all([
        getJson(DATA_URL), getJson(LINEUPS_URL), getJson(PITCHAPI_URL)
      ]);
      const state = meta.querySelector(".freshness-state");
      if (!data) {
        state.textContent = "Não foi possível verificar o calendário";
        meta.querySelector(".freshness-data").textContent = "Calendário: estado desconhecido";
        meta.querySelector(".freshness-live").textContent = "Em direto: estado desconhecido";
        meta.querySelector(".freshness-lineups").textContent = "Onzes: estado desconhecido";
        meta.querySelector(".freshness-pitch").textContent = pitchData
          ? "PitchAPI: " + fmt(pitchData.updatedAt)
          : "PitchAPI: estado desconhecido";
        meta.classList.add("is-stale");
        meta.classList.remove("is-fresh");
        return;
      }

      const result = summarize(data, lineups, pitchData);
      state.textContent = result.state;
      meta.querySelector(".freshness-data").textContent = result.labels.data;
      meta.querySelector(".freshness-live").textContent = result.labels.live;
      meta.querySelector(".freshness-pred").textContent = result.labels.prediction;
      meta.querySelector(".freshness-lineups").textContent = result.labels.lineups;
      meta.querySelector(".freshness-pitch").textContent = result.labels.pitch;
      const isStale = Object.values(result.stale).some(Boolean);
      meta.classList.toggle("is-stale", isStale);
      meta.classList.toggle("is-fresh", !isStale);
      meta.title = "As datas são apresentadas no fuso local do dispositivo. Os onzes podem ser previstos ou oficiais, conforme a fonte.";
    } finally {
      updating = false;
    }
  };

  const start = () => {
    if (!create()) return;
    update();
    setInterval(update, CHECK_MS);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) update();
    });
  };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
  const observer = new MutationObserver(() => {
    if (create()) {
      update();
      observer.disconnect();
    }
  });
  observer.observe(document.documentElement, { childList: true, subtree: true });
})();
