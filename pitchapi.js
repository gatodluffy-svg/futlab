(function(){
  const norm=s=>String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
    .replace(/\b(football club|soccer club|fc|afc|cf|sc|club)\b/g," ")
    .replace(/[^a-z0-9]+/g," ").trim().replace(/\s+/g," ");
  let byName={};
  function render(){
    document.querySelectorAll(".card.match").forEach(card=>{
      if(card.querySelector(".pitch-xg-panel")) return;
      const lines=[...card.querySelectorAll(".team-line")];
      if(lines.length<2) return;
      const names=lines.map(el=>el.querySelector("span")?.textContent?.trim()||"");
      const a=byName[norm(names[0])], b=byName[norm(names[1])];
      if(!a&&!b) return;
      const panel=document.createElement("section");
      panel.className="pitch-xg-panel";
      const title=document.createElement("strong");
      title.textContent="Dados avançados · PitchAPI";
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
          p.textContent="xG "+Number(t.xgFor).toFixed(2)+" · xG sofrido "+Number(t.xgAgainst).toFixed(2);
          const q=document.createElement("small");
          q.textContent="Média dos últimos "+t.matches+" jogos · "+Number(t.shotsFor).toFixed(1)+" remates/jogo";
          item.append(p,q);
        } else {
          const p=document.createElement("small"); p.textContent="Sem amostra xG suficiente";
          item.appendChild(p);
        }
        grid.appendChild(item);
      });
      panel.appendChild(grid);
      const disclaimer=document.createElement("small");
      disclaimer.className="pitch-xg-note";
      disclaimer.textContent="Estatísticas históricas; não são uma garantia nem uma previsão isolada.";
      panel.appendChild(disclaimer);
      const target=card.querySelector(".top3bets")||card.querySelector("footer")||card;
      target.insertAdjacentElement("afterend",panel);
    });
  }
  fetch("pitchapi-data.json",{cache:"no-store"}).then(r=>r.ok?r.json():null).then(data=>{
    if(!data||!data.teams) return;
    Object.values(data.teams).forEach(t=>{if(t.name) byName[norm(t.name)]=t;});
    render();
    const root=document.getElementById("root");
    if(root) new MutationObserver(render).observe(root,{childList:true,subtree:true});
  }).catch(()=>{});
})();