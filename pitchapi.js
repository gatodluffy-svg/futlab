(function(){
  const aliases={
 "sporting clube de portugal":"sporting cp","sporting cp":"sporting cp",
 "sporting clube de braga":"braga","braga":"braga",
 "sport lisboa e benfica":"benfica","sl benfica":"benfica","benfica":"benfica",
 "casa pia ac":"casa pia","casa pia":"casa pia",
 "estrela da amadora":"estrela amadora","estrela amadora":"estrela amadora",
 "vitoria guimaraes":"vitoria","vitoria sc":"vitoria","vitoria":"vitoria",
 "estoril praia":"estoril","estoril":"estoril"
};
const norm=s=>{
 const raw=String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
  .replace(/\b(football club|soccer club|fc|afc|cf|sc|club)\b/g," ")
  .replace(/[^a-z0-9]+/g," ").trim().replace(/\s+/g," ");
 return aliases[raw]||raw;
};
  let byName={}, pitchMatches={};
  const fmt=v=>(v===null||v===undefined||v==="")?"—":Number.isFinite(Number(v))?Number(v).toFixed(2):"—";
  const daysBetween=(a,b)=>{const x=Date.parse(a),y=Date.parse(b);return Number.isFinite(x)&&Number.isFinite(y)?Math.max(0,(x-y)/86400000):null;};
  function render(){
    document.querySelectorAll(".card.match.show-bets").forEach(card=>{
      if(card.querySelector(".pitch-xg-panel")) return;
      const lines=[...card.querySelectorAll(".team-line")];
      if(lines.length<2) return;
      const names=lines.map(el=>{const spans=[...el.querySelectorAll("span")];const name=spans.find(s=>!s.classList.contains("badge"))||spans[spans.length-1];return name?.textContent?.trim()||"";});
      const a=byName[norm(names[0])], b=byName[norm(names[1])];
      const fixture=Object.values(pitchMatches).find(m=>{
        const status=String(m.status||'').toLowerCase();
        return ['not_started','scheduled','upcoming'].includes(status)&&norm(m.home_team?.name)===norm(names[0])&&norm(m.away_team?.name)===norm(names[1]);
      });
      // Mostrar sempre o painel e a checklist, mesmo quando não há dados para uma das equipas.
      const panel=document.createElement("section");
      panel.className="pitch-xg-panel";
      const title=document.createElement("strong");
      title.textContent="Contexto estatístico · PitchAPI";
      panel.appendChild(title);
      const grid=document.createElement("div");
      grid.className="pitch-xg-grid";
      [[names[0],a],[names[1],b]].forEach(([name,t])=>{
        const item=document.createElement("div");
        item.className="pitch-xg-team";
        const heading=document.createElement("b"); heading.textContent=name;
        item.appendChild(heading);
        if(t){
          const p=document.createElement("span");
          p.textContent="Forma (últimos jogos): "+(t.form||"sem dados")+" · "+t.wins+"V "+t.draws+"E "+t.losses+"D";
          const q=document.createElement("small");
          q.textContent="xG "+fmt(t.xgFor)+" · xG sofrido "+fmt(t.xgAgainst)+" · golos "+fmt(t.goalsFor)+"/"+fmt(t.goalsAgainst);
          const r=document.createElement("small");
          r.textContent="Remates "+fmt(t.shotsFor)+"/jogo · xGOT "+fmt(t.xgotFor)+" · amostra xG "+(t.xgMatches||0)+" jogos";
          const venue=document.createElement("small");
          const split=t.home?.matches?"Casa":"";
          const away=t.away?.matches?"Fora":"";
          venue.textContent=[
            split?("Casa: xG "+fmt(t.home.xgFor)+" / xGA "+fmt(t.home.xgAgainst)):"",
            away?("Fora: xG "+fmt(t.away.xgFor)+" / xGA "+fmt(t.away.xgAgainst)):""
          ].filter(Boolean).join(" · ")||"Sem divisão casa/fora suficiente";
          const strength=document.createElement("small");
          strength.textContent="Elo "+fmt(t.elo)+" · força média dos adversários "+fmt(t.opponentStrength);
          const first=document.createElement("small");
          first.textContent="1.ª parte: xG "+fmt(t.xgFirstHalfFor)+" / xGA "+fmt(t.xgFirstHalfAgainst)+" ("+(t.firstHalfMatches||0)+" jogos com dados)";
          const rest=document.createElement("small");
          const restDays=fixture?daysBetween(fixture.time_utc,t.lastPlayed):null;
          rest.textContent=restDays===null?"Descanso: indisponível":"Descanso observado: "+restDays.toFixed(1)+" dias (competições cobertas)";
          item.append(p,q,r,venue,strength,first,rest);
        } else {
          const p=document.createElement("small"); p.textContent="Sem amostra avançada disponível";
          item.appendChild(p);
        }
        grid.appendChild(item);
      });
      panel.appendChild(grid);
      const lineupNote=document.createElement("small");
      lineupNote.className="pitch-xg-note";
      const lineups=fixture?.details?.lineups;
      const hCount=Array.isArray(lineups?.home?.starters)?lineups.home.starters.length:0;
      const aCount=Array.isArray(lineups?.away?.starters)?lineups.away.starters.length:0;
      if(hCount>0||aCount>0){
        const complete=hCount===11&&aCount===11;
        const confirmed=complete&&!!lineups.home.confirmed&&!!lineups.away.confirmed;
        const status=confirmed?"confirmados":complete?"previstos, ainda não oficiais":"parciais/incompletos";
        lineupNote.textContent="Alinhamentos "+status+": "+hCount+" titulares de "+names[0]+" e "+aCount+" de "+names[1]+".";
      }else{
        lineupNote.textContent="Alinhamentos: ainda não publicados/disponíveis para este jogo.";
      }
      panel.appendChild(lineupNote);
      const absences=document.createElement("small");
      absences.className="pitch-xg-note";
      absences.textContent="Lesões e suspensões: sem feed fiável disponível nesta integração; não são presumidas.";
      panel.appendChild(absences);
      // Make the data coverage visible alongside TOP 3; bets.js incorporates available xG metrics.
      const top3=card.querySelector(".top3bets");
      if(top3 && !top3.querySelector(".pitch-context-note")){
        const note=document.createElement("p");
        note.className="pitch-context-note";
        const describe=(name,t)=>{
          if(!t) return name+": sem amostra PitchAPI";
          const form=(t.form||"").split("").join(" · ") || "sem forma";
          return name+": "+form+" ("+(t.wins??0)+"V "+(t.draws??0)+"E "+(t.losses??0)+"D), xG "+fmt(t.xgFor)+", xGA "+fmt(t.xgAgainst)+", "+(t.xgMatches||0)+" jogos com xG";
        };
        note.textContent="Análise combinada — "+describe(names[0],a)+"; "+describe(names[1],b)+". Quando existe amostra xG suficiente, o TOP 3 combina estes dados com o modelo principal, com ponderação limitada. Sem dados suficientes, mantém a estimativa base." ;
        top3.insertBefore(note,top3.querySelector(".top3-list")||top3.firstChild);
      }
      const disclaimer=document.createElement("small");
      disclaimer.className="pitch-xg-note";
      disclaimer.textContent="Forma e métricas históricas. V = vitória, E = empate, D = derrota. xG mede qualidade das ocasiões; xGA, a qualidade concedida. Dados em falta não são tratados como zero.";
      panel.appendChild(disclaimer);
      const checklist=document.createElement("small");
      checklist.className="pitch-xg-note";
      checklist.textContent="Checklist: forma, golos, xG/xGA, remates, xGOT, xG da 1.ª parte, casa/fora, força relativa (Elo) e descanso observado. Alinhamentos são usados como contexto e só são chamados confirmados quando a API o indica. Lesões/suspensões e odds: sem fonte ligada. Calibração: consultar a amostra de backtest quando disponível.";
      panel.appendChild(checklist);
      if(backtest){
        const bt=document.createElement("small");
        bt.className="pitch-xg-note";
        bt.textContent=backtest.predictions<backtest.minimumForInterpretation
          ?"Backtest de referência xG: "+backtest.predictions+" previsões válidas; amostra ainda insuficiente para interpretar métricas."
          :"Backtest de referência xG: "+backtest.predictions+" previsões · Brier 1X2 "+fmt(backtest.brier1x2)+" · Log loss "+fmt(backtest.logLoss1x2)+". Não representa a calibração do TOP 3 completo.";
        panel.appendChild(bt);
      }
      const target=card.querySelector(".top3bets")||card.querySelector("footer")||card;
      target.insertAdjacentElement("afterend",panel);
    });
  }
  Promise.all([
    (window.FutLabPitchDataPromise||fetch("pitchapi-data.json",{cache:"no-store"}).then(r=>r.ok?r.json():null)),
    fetch("pitchapi-backtest.json",{cache:"no-store"}).then(r=>r.ok?r.json():null).catch(()=>null)
  ]).then(([data,backtest])=>{
    if(!data||!data.teams) return;
    window.FutLabBacktest=backtest;
    Object.values(data.teams).forEach(t=>{if(t.name) byName[norm(t.name)]=t;});
    pitchMatches=data.matches||{};
    window.FutLabTeamStats=byName;
    render();
    const root=document.getElementById("root");
    if(root) new MutationObserver(render).observe(root,{childList:true,subtree:true});
  }).catch(()=>{});
})();