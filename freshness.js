(() => {
  "use strict";
  const DATA_URL = "data.json";
  const LINEUPS_URL = "lineups.json";
  const DATA_STALE_MS = 3 * 60 * 60 * 1000;
  const LINEUPS_STALE_MS = 3 * 60 * 60 * 1000;
  const CHECK_MS = 5 * 60 * 1000;
  const LIVE_STALE_MS = 60 * 60 * 1000;
  const LIVE_STATS_STALE_MS = 45 * 60 * 1000;
  const LIVE_STATUSES = ["1H", "HT", "2H", "ET", "BT", "LIVE", "P", "SUSP", "INT"];
  const sessionPredictionAt = new Date();
  const fmt = value => {
    if (!value) return "indisponível";
    const date = new Date(value);
    if (!Number.isFinite(date.getTime())) return "indisponível";
    return date.toLocaleString("pt-PT", { day: "2-digit", month: "2-digit", year: "2-digit", hour: "2-digit", minute: "2-digit" });
  };
  const age = value => {
    const n = Date.parse(value);
    return Number.isFinite(n) ? Date.now() - n : Infinity;
  };
  const create = () => {
    const status = document.querySelector(".status .wrap");
    if (!status || status.querySelector(".freshness-meta")) return status?.querySelector(".freshness-meta") || null;
    const meta = document.createElement("div");
    meta.className = "freshness-meta";
    meta.setAttribute("aria-live", "polite");
    meta.innerHTML = '<span class="freshness-state">A verificar atualidade dos dados…</span><span class="freshness-data">Dados reais: a consultar</span><span class="freshness-live">Em direto: a consultar</span><span class="freshness-pred">TOP 3: calculado nesta sessão · ' + fmt(sessionPredictionAt) + '</span><span class="freshness-lineups">Onzes: a consultar</span>';
    status.append(meta);
    return meta;
  };
  const update = async () => {
    const meta = create();
    if (!meta) return;
    const state = meta.querySelector(".freshness-state");
    const dataLabel = meta.querySelector(".freshness-data");
    const liveLabel = meta.querySelector(".freshness-live");
    const lineupLabel = meta.querySelector(".freshness-lineups");
    try {
      const [dataResponse, lineupResponse] = await Promise.all([
        fetch(DATA_URL, { cache: "no-store" }),
        fetch(LINEUPS_URL, { cache: "no-store" })
      ]);
      if (!dataResponse.ok) throw new Error("dados HTTP " + dataResponse.status);
      const data = await dataResponse.json();
      const lineups = lineupResponse.ok ? await lineupResponse.json() : null;
      const dataAt = data.updatedAt;
      const liveAt = data.liveUpdatedAt;
      const activeMatches = (data.matches || []).filter(match =>
        match.live && LIVE_STATUSES.includes(String(match.live.status || "").toUpperCase())
      );
      const activeLive = activeMatches.length > 0;
      const liveStatsAt = activeMatches.map(match => match.live.statsUpdatedAt).filter(Boolean).sort().pop();
      const ageData = age(dataAt);
      const ageLive = age(liveAt);
      const ageLiveStats = age(liveStatsAt);
      dataLabel.textContent = "Dados reais: " + fmt(dataAt);
      liveLabel.textContent = "Em direto: " + fmt(liveAt) + " · estatísticas: " + fmt(liveStatsAt);
      const staleLive = activeLive && ageLive > LIVE_STALE_MS;
      const staleLiveStats = activeLive && ageLiveStats > LIVE_STATS_STALE_MS;
      const checked = Object.values(lineups?.matches || {}).map(x => x.checkedAt).filter(Boolean).sort().pop();
      lineupLabel.textContent = "Onzes: última consulta " + fmt(checked);
      const staleData = ageData > DATA_STALE_MS || ageData < -5 * 60 * 1000;
      const staleLineups = !checked || age(checked) > LINEUPS_STALE_MS;
      const hasFuture = ageData < -5 * 60 * 1000;
      state.textContent = hasFuture ? "Relógio/dados com data futura" : staleData ? "Dados reais desatualizados" : staleLive ? "Placar em direto desatualizado" : staleLiveStats ? "Estatísticas live indisponíveis/desatualizadas" : staleLineups ? "Dados recentes · onzes a rever" : "Dados reais atualizados";
      meta.classList.toggle("is-stale", staleData || staleLineups || hasFuture || staleLive || staleLiveStats);
      meta.classList.toggle("is-fresh", !staleData && !staleLineups && !hasFuture && !staleLiveStats);
      meta.title = "Data e hora apresentadas no fuso local do dispositivo. Os onzes podem ser previstos ou oficiais, conforme a fonte.";
    } catch (error) {
      state.textContent = "Não foi possível verificar o servidor";
      dataLabel.textContent = "Dados reais: estado desconhecido (pode estar em cache)";
      liveLabel.textContent = "Em direto/estatísticas: estado desconhecido";
      lineupLabel.textContent = "Onzes: estado desconhecido";
      meta.classList.add("is-stale");
      meta.classList.remove("is-fresh");
    }
  };
  const start = () => {
    if (!create()) return;
    update();
    setInterval(update, CHECK_MS);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) update(); });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
  const observer = new MutationObserver(() => { if (create()) { update(); observer.disconnect(); } });
  observer.observe(document.documentElement, { childList: true, subtree: true });
})();