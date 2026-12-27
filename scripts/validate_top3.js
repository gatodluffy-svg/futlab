// Valida as percentagens do TOP 3 com resultados reais, por ordem cronológica:
// cada jogo é previsto só com os jogos anteriores, tal como na app. Escreve validation.json.
// Uso: node scripts/validate_top3.js   (precisa do Playwright)
const { chromium } = require('playwright'), http = require('http'), fs = require('fs'), path = require('path');
const root = path.resolve(__dirname, '..');
const srv = http.createServer((q, r) => {
  const name = q.url.split('?')[0].slice(1) || 'index.html';
  fs.readFile(path.join(root, path.basename(name)), (e, d) => {
    if (e) { r.writeHead(404); return r.end(); }
    r.writeHead(200, { 'content-type': name.endsWith('.js') ? 'text/javascript' : name.endsWith('.json') ? 'application/json' : 'text/html; charset=utf-8' });
    r.end(d);
  });
}).listen(0, async () => {
  const browser = await chromium.launch();
  const page = await (await browser.newContext({ serviceWorkers: 'block' })).newPage();
  // Sem as estatísticas PitchAPI: são médias atuais e usá-las em jogos passados seria espreitar o futuro.
  await page.route(u => !u.href.startsWith('http://localhost') || u.pathname.includes('pitchapi-data'), x => x.abort());
  await page.goto(`http://localhost:${srv.address().port}/`);
  await page.waitForFunction(() => window.__FL && window.FutLabTop3);
  const out = await page.evaluate(async () => {
    const data = await (await fetch('data.json')).json();
    const model = new window.__FL.uc(data.matches);
    const rows = [], one = [];
    const settle = (m, x) => {
      const { market, label } = x, h = m.hg, a = m.ag;
      if (market === 'Resultado') return label === 'Empate' ? h === a : label === 'Vitória de ' + m.home ? h > a : a > h;
      if (market === 'Dupla hipótese') return label === m.home + ' ou empate' ? h >= a : label === 'Empate ou ' + m.away ? a >= h : h !== a;
      if (market === 'Golos') return label.startsWith('Mais') ? h + a > 2 : h + a < 3;
      if (market === 'Ambas marcam') return label === 'Ambas marcam' ? h > 0 && a > 0 : h === 0 || a === 0;
      if (market === 'Golos casa · 1+') return h >= 1;
      if (market === 'Golos casa · 2+') return h >= 2;
      if (market === 'Golos fora · 1+') return a >= 1;
      if (market === 'Golos fora · 2+') return a >= 2;
      if (market === 'Golo casa 1.ª parte') return Number.isInteger(m.hth) ? m.hth >= 1 : null;
      if (market === 'Golo fora 1.ª parte') return Number.isInteger(m.hta) ? m.hta >= 1 : null;
      return null;
    };
    const played = data.matches.filter(m => m.hg !== null).sort((x, y) => x.date.localeCompare(y.date));
    for (const m of played) {
      const p = window.__FL.cc(model, m);
      if (!p) continue;
      const actual = m.hg > m.ag ? 0 : m.hg === m.ag ? 1 : 2;
      const probs = p.probs.map(Number), sum = probs[0] + probs[1] + probs[2];
      one.push({ ll: -Math.log(Math.max(1e-9, probs[actual] / sum)), hit: probs.indexOf(Math.max(...probs)) === actual, home: actual === 0 });
      for (const pick of window.FutLabTop3(m, p, false)) {
        const hit = settle(m, pick);
        if (hit !== null) rows.push({ market: pick.market, prob: pick.prob, hit, date: m.date });
      }
    }
    const mean = a => a.reduce((x, y) => x + y, 0) / a.length;
    const summary = list => ({ n: list.length, predicted: +mean(list.map(r => r.prob)).toFixed(1), observed: +(100 * mean(list.map(r => +r.hit))).toFixed(1) });
    const buckets = list => [[0, 50], [50, 60], [60, 70], [70, 80], [80, 90], [90, 101]]
      .map(([lo, hi]) => ({ lo, hi: Math.min(hi, 100), rows: list.filter(r => r.prob >= lo && r.prob < hi) }))
      .filter(b => b.rows.length).map(b => ({ lo: b.lo, hi: b.hi, ...summary(b.rows) }));
    const markets = {};
    for (const name of [...new Set(rows.map(r => r.market))]) {
      const list = rows.filter(r => r.market === name);
      markets[name] = { ...summary(list), buckets: buckets(list) };
    }
    return {
      generatedAt: new Date().toISOString(),
      method: 'Cronológico: cada jogo previsto só com jogos anteriores; modelo base, sem o ajuste PitchAPI.',
      matches: one.length, from: played.find(m => window.__FL.cc(model, m)).date.slice(0, 10), to: played.at(-1).date.slice(0, 10),
      result1x2: { logLoss: +mean(one.map(x => x.ll)).toFixed(4), logLossUniform: +Math.log(3).toFixed(4),
        accuracy: +(100 * mean(one.map(x => +x.hit))).toFixed(1), alwaysHome: +(100 * mean(one.map(x => +x.home))).toFixed(1) },
      overall: { ...summary(rows), buckets: buckets(rows) }, markets,
    };
  });
  fs.writeFileSync(path.join(root, 'validation.json'), JSON.stringify(out));
  console.log(JSON.stringify(out, null, 1));
  await browser.close(); srv.close();
});
