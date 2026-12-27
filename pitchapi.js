(function(){
  const norm=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
    .replace(/\b(football club|soccer club|fc|afc|cf|sc|club)\b/g," ")
    .replace(/[^a-z0-9]+/g," ").trim().replace(/\s+/g," ");
  let byName={};
  const fmt=v=>(v===null||v===undefined||v==="")?"—":Number.isFinite(Number(v))?Number(v).toFixed(2):"—";
  function render(){
    document.querySelectorAll(".card.match").forEach(card=>{
      if(card.querySelector(".pitch-xg-panel")) return;
      const lines=[...card.querySelectorAll(".team-line")];
      if(lines.length<2) return;
      const names=lines.map(el=>el.querySelector("span")?.textContent?.trim()||"");
      const a=byName[norm(names[0])], b=byName[norm(names[1])];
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
          r.textContent="Remates "+fmt(t.shotsFor)+"/jogo · xGOT "+fmt(t.xgotFor)+" · amostra "+t.matches+" jogos";
          const venue=document.createElement("small");
          const split=t.home?.matches?"Casa":"";
          const away=t.away?.matches?"Fora":"";
          venue.textContent=[
            split?("Casa: xG "+fmt(t.home.xgFor)+" / xGA "+fmt(t.home.xgAgainst)):"",
            away?("Fora: xG "+fmt(t.away.xgFor)+" / xGA "+fmt(t.away.xgAgainst)):""
          ].filter(Boolean).join(" · ")||"Sem divisão casa/fora suficiente";
          item.append(p,q,r,venue);
        } else {
          const p=document.createElement("small"); p.textContent="Sem amostra avançada disponível";
          item.appendChild(p);
        }
        grid.appendChild(item);
      });
      panel.appendChild(grid);
      // Make the data coverage visible alongside TOP 3; bets.js incorporates available xG metrics.
      const top3=card.querySelector(".top3bets");
      if(top3 && !top3.querySelector(".pitch-context-note")){
        const note=document.createElement("p");
        note.className="pitch-context-note";
        const describe=(name,t)=>{
          if(!t) return name+": sem amostra PitchAPI";
          const form=(t.form||"").split("").join(" · ") || "sem forma";
          return name+": "+form+" ("+(t.wins??0)+"V "+(t.draws??0)+"E "+(t.losses??0)+"D), xG "+fmt(t.xgFor)+", xGA "+fmt(t.xgAgainst)+", "+t.matches+" jogos";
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
      checklist.textContent="Checklist: forma, golos, xG/xGA, remates, xGOT e casa/fora (consoante a amostra). Ainda por integrar/validar: força dos adversários, descanso, lesões e suspensões, alinhamentos confirmados, odds e calibração histórica.";
      panel.appendChild(checklist);
      const target=card.querySelector(".top3bets")||card.querySelector("footer")||card;
      target.insertAdjacentElement("afterend",panel);
    });
  }
  (window.FutLabPitchDataPromise||fetch("pitchapi-data.json",{cache:"no-store"}).then(r=>r.ok?r.json():null)).then(data=>{
    if(!data||!data.teams) return;
    Object.values(data.teams).forEach(t=>{if(t.name) byName[norm(t.name)]=t;});
    window.FutLabTeamStats=byName;
    render();
    const root=document.getElementById("root");
    if(root) new MutationObserver(render).observe(root,{childList:true,subtree:true});
  }).catch(()=>{});
})();