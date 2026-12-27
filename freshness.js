(() => {
  "use strict";
  const DATA_URL = "data.json";
  const DATA_STALE_MS = 3 * 60 * 60 * 1000;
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

  function summarize(data, now = Date.now()) {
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

    const dataAge = age(data?.updatedAt, now);
    const staleData = dataAge > DATA_STALE_MS || dataAge < -5 * 60 * 1000;
    const staleLive = calendarLive.length > 0 &&
      (liveAge > LIVE_STALE_MS || missingLiveFeed > 0);
    const staleLiveStats = activeLive.length > 0 && freshStats < activeLive.length;
    const futureTimestamp = dataAge < -5 * 60 * 1000;

    let state = "Calendário atualizado recentemente";
    if (futureTimestamp) state = "Relógio ou dados com data futura";
    else if (staleData) state = "Calendário de jogos desatualizado";
    else if (staleLive) state = "Há jogos em curso sem dados live recentes";
    else if (staleLiveStats) state = "Estatísticas de jogos em direto desatualizadas";


    const dataLabel = "Jogos e resultados: " + matches.length.toLocaleString("pt-PT") +
      " jogos em " + leagues.size + " ligas · atualizado " + fmt(data?.updatedAt);
    const liveLabel = calendarLive.length === 0
      ? "Em direto: sem jogos em curso neste momento · última verificação " + (liveAt ? fmt(liveAt) : "indisponível")
      : "Em direto: " + activeLive.length + "/" + calendarLive.length + " jogos com feed" +
        (missingLiveFeed ? " · " + missingLiveFeed + " sem feed" : "") +
        " · última resposta " + (liveAt ? fmt(liveAt) : "indisponível") +
        (staleLive ? " · dados atrasados" : "") +
        (activeLive.length ? " · estatísticas recentes " + freshStats + "/" + activeLive.length : "");
    return {
      state,
      stale: {
        data: staleData,
        live: staleLive,
        liveStats: staleLiveStats,
        futureTimestamp
      },
      labels: {
        data: dataLabel,
        live: liveLabel,
        prediction: "TOP 3: previsões calculadas ao abrir esta sessão · " + fmt(sessionPredictionAt)
      },
      counts: {
        matches: matches.length,
        leagues: leagues.size,
        calendarLive: calendarLive.length,
        activeLive: activeLive.length,
        missingLiveFeed,
        freshStats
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
      '<span class="freshness-pred">TOP 3: a calcular</span>';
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
      const data = await getJson(DATA_URL);
      const state = meta.querySelector(".freshness-state");
      if (!data) {
        state.textContent = "Não foi possível verificar o calendário";
        meta.querySelector(".freshness-data").textContent = "Calendário: estado desconhecido";
        meta.querySelector(".freshness-live").textContent = "Em direto: estado desconhecido";
        meta.classList.add("is-stale");
        meta.classList.remove("is-fresh");
        return;
      }

      const result = summarize(data);
      state.textContent = result.state;
      meta.querySelector(".freshness-data").textContent = result.labels.data;
      meta.querySelector(".freshness-live").textContent = result.labels.live;
      meta.querySelector(".freshness-pred").textContent = result.labels.prediction;
      const isStale = Object.values(result.stale).some(Boolean);
      meta.classList.toggle("is-stale", isStale);
      meta.classList.toggle("is-fresh", !isStale);
      meta.title = "As datas são apresentadas no fuso local do dispositivo.";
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
