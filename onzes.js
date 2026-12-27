// Onze inicial (lineups.json) e histórico de acerto do TOP 3 (validation.json).
(function () {
  "use strict";
  let lineups = null, validation = null;
  const norm = s => (window.FutLabNorm || (x => String(x || "").toLowerCase()))(s);
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };

  const style = el("style");
  style.textContent = ".onze{margin-top:10px;padding-top:10px;border-top:1px solid rgba(127,127,127,.25);font-size:13px;line-height:1.45}" +
    ".onze strong{display:block}.onze p{margin:6px 0 0}.onze summary{cursor:pointer;padding:10px 0}.onze .aviso{color:#a15c00;font-weight:600}" +
    ".onze-hist{display:block;font-size:12px;opacity:.75;margin-top:2px}";
  document.head.appendChild(style);

  function market(label, home, away) {
    const team = label.startsWith(home) ? "casa" : "fora";
    if (/marca pelo menos 1 golo/.test(label)) return "Golos " + team + " · 1+";
    if (/marca 2 ou mais golos/.test(label)) return "Golos " + team + " · 2+";
    if (/marca na 1\.ª parte/.test(label)) return "Golo " + team + " 1.ª parte";
    if (/de 2,5 golos/.test(label)) return "Golos";
    if (/marcam/.test(label)) return "Ambas marcam";
    if (label === "Empate" || label.startsWith("Vitória de ")) return "Resultado";
    return / ou /.test(label) ? "Dupla hipótese" : null;
  }

  function history(section, home, away) {
    if (!validation) return;
    section.querySelectorAll(".top3-list li").forEach(li => {
      const label = li.querySelector("strong")?.textContent || "";
      const prob = parseFloat((li.querySelector("b")?.textContent || "").replace(",", "."));
      const data = validation.markets[market(label, home, away)];
      if (!data || !Number.isFinite(prob)) return;
      const bucket = data.buckets.find(b => prob >= b.lo && (prob < b.hi || b.hi === 100));
      const near = bucket && bucket.n >= 30;
      const text = near
        ? "Histórico: apostas deste tipo entre " + bucket.lo + "% e " + bucket.hi + "% acertaram " + Math.round(bucket.observed) + "% (" + bucket.n + " casos)."
        : "Histórico: poucos casos nesta faixa; este tipo de aposta acertou " + Math.round(data.observed) + "% no geral (" + data.n + " casos).";
      let line = li.querySelector(".onze-hist");
      if (!line) li.appendChild(line = el("small", "onze-hist"));
      if (line.textContent !== text) line.textContent = text;
    });
  }

  function compare(team, side, usual) {
    const names = side.starters.map(p => p.name).join(", ");
    const box = el("p");
    box.appendChild(el("strong", "", team + (side.formation ? " · " + side.formation : "")));
    box.appendChild(el("span", "", names || "sem onze"));
    if (!usual || usual.players.length === 0) {
      box.appendChild(el("span", "onze-hist", "Sem histórico suficiente para comparar com o onze habitual."));
      return { box, missing: 0 };
    }
    const today = new Set(side.starters.map(p => p.id));
    const missing = usual.players.filter(p => !today.has(p.id));
    const level = missing.length >= 5 ? "muita rotação" : missing.length >= 3 ? "alguma rotação" : "onze habitual";
    box.appendChild(el("span", "onze-hist", "Comparado com os últimos " + usual.games + " jogos: " + level +
      (missing.length ? ". Habituais fora do onze: " + missing.map(p => p.name).join(", ") + "." : ".")));
    return { box, missing: missing.length };
  }

  function lineupBlock(section, home, away) {
    if (!lineups) return;
    const match = Object.values(lineups.matches || {}).find(m => norm(m.homeName) === norm(home) && norm(m.awayName) === norm(away));
    const sig = match ? match.checkedAt + JSON.stringify(match.usual) : "sem";
    let block = section.querySelector(".onze");
    if (block && block.dataset.sig === sig) return;
    const open = !!block?.querySelector("details")?.open;
    if (!block) section.appendChild(block = el("div", "onze"));
    block.dataset.sig = sig;
    block.replaceChildren();
    if (!match) { block.appendChild(el("span", "", "Onze inicial: ainda não disponível para este jogo.")); return; }
    const confirmed = match.home.confirmed && match.away.confirmed;
    const cached = match.source === "PitchAPI cache";
    const checkedTime = Date.parse(match.checkedAt || "");
    const checkedAge = Date.now() - checkedTime;
    const stalePrediction = !confirmed &&
      (!Number.isFinite(checkedTime) || checkedAge > 3 * 60 * 60 * 1000 || checkedAge < -5 * 60 * 1000);
    const time = Number.isFinite(checkedTime)
      ? new Date(checkedTime).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" })
      : "hora indisponível";
    const heading = confirmed ? "Onze inicial confirmado"
      : cached ? "Onze previsto em cache" : "Onze previsto, ainda não oficial";
    block.appendChild(el("strong", "", heading + " · " + time));
    if (stalePrediction) {
      block.appendChild(el("p", "aviso",
        "Esta previsão não foi atualizada há mais de 3 horas (ou tem uma data inválida). Pode já não corresponder às escolhas atuais."));
    }
    const h = compare(home, match.home, match.usual?.home), a = compare(away, match.away, match.usual?.away);
    const rotated = [[home, h.missing], [away, a.missing]].filter(x => x[1] >= 3).map(x => x[0]);
    const known = match.usual?.home?.players.length && match.usual?.away?.players.length;
    const assessment = rotated.length
      ? "Cuidado: " + rotated.join(" e ") + " muda vários titulares. O TOP 3 não conta com isso e é menos fiável."
      : stalePrediction
        ? "Como esta previsão está antiga, não é possível avaliar a rotação atual nem validar o TOP 3 com estes onzes."
        : known ? "Os onzes são próximos do habitual: não há aqui motivo extra para desconfiar do TOP 3."
          : "Não dá para avaliar se este onze muda o TOP 3.";
    block.appendChild(el("p", rotated.length || stalePrediction ? "aviso" : "", assessment));
    const details = el("details");
    details.open = open;
    details.appendChild(el("summary", "", "Ver os dois onzes"));
    details.append(h.box, a.box);
    block.appendChild(details);
  }

  function render() {
    document.querySelectorAll(".top3bets[data-home]").forEach(section => {
      const { home, away } = section.dataset;
      history(section, home, away);
      lineupBlock(section, home, away);
    });
  }

  const get = url => fetch(url, { cache: "no-store" }).then(r => r.ok ? r.json() : null).catch(() => null);
  const refresh = () => get("lineups.json").then(d => { if (d) lineups = d; render(); });
  get("validation.json").then(d => { validation = d; render(); });
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 120000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  const root = document.getElementById("root");
  if (root) new MutationObserver(render).observe(root, { childList: true, subtree: true });
})();
