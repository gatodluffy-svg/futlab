(function(){
  const aliases={
 "sporting clube de portugal":"sporting cp","sporting cp":"sporting cp",
 "sporting clube de braga":"braga","braga":"braga",
 "sport lisboa e benfica":"benfica","sl benfica":"benfica","benfica":"benfica",
 "casa pia ac":"casa pia","casa pia":"casa pia",
 "estrela da amadora":"estrela amadora","estrela amadora":"estrela amadora",
 "vitoria guimaraes":"vitoria","vitoria sc":"vitoria","vitoria":"vitoria",
 "estoril praia":"estoril","estoril":"estoril",
 "1 union berlin":"union berlin","1 fsv mainz 05":"mainz 05","ac milan":"milan","ac monza":"monza","acf fiorentina":"fiorentina","aj auxerre":"auxerre","as monaco":"monaco","as roma":"roma","academico de viseu":"academico viseu","angers sco":"angers","atalanta bc":"atalanta","bayer 04 leverkusen":"bayer leverkusen","bologna 1909":"bologna","ca osasuna":"osasuna","cd nacional":"nacional","cd santa clara":"santa clara","cs maritimo":"maritimo","cagliari calcio":"cagliari","atletico de madrid":"atletico madrid","como 1907":"como","es troyes ac":"troyes","internazionale milano":"inter","frosinone calcio":"frosinone","gd estoril praia":"estoril","genoa cfc":"genoa","le havre ac":"le havre","levante ud":"levante","lille osc":"lille","ogc nice":"nice","olympique lyonnais":"lyon","olympique de marseille":"marseille","parma calcio 1913":"parma","rc celta de vigo":"celta vigo","rc deportivo la coruna":"deportivo a coruna","rc strasbourg alsace":"strasbourg","rcd espanyol de barcelona":"espanyol","racing de lens":"lens","rayo vallecano de madrid":"rayo vallecano","real betis balompie":"real betis","real racing de santander":"racing santander","real sociedad de futbol":"real sociedad","paderborn 07":"paderborn","ss lazio":"lazio","ssc napoli":"napoli","sv 07 elversberg":"elversberg","sv werder bremen":"werder bremen","stade brestois 29":"brest","stade rennais 1901":"rennes","tsg 1899 hoffenheim":"hoffenheim","us lecce":"lecce","us sassuolo calcio":"sassuolo","udinese calcio":"udinese","vitoria":"vitoria","vitoria de guimaraes":"vitoria"
};
const norm=s=>{
 const raw=String(s||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase()
  .replace(/\b(football club|soccer club|fc|afc|cf|sc|club)\b/g," ")
  .replace(/[^a-z0-9]+/g," ").trim().replace(/\s+/g," ");
 return aliases[raw]||raw;
};
  let byName={}, pitchMatches={}, playerProfiles={}, providerStatus={};
  const fmt=v=>(v===null||v===undefined||v==="")?"—":Number.isFinite(Number(v))?Number(v).toFixed(2):"—";
  const daysBetween=(a,b)=>{const x=Date.parse(a),y=Date.parse(b);return Number.isFinite(x)&&Number.isFinite(y)?Math.max(0,(x-y)/86400000):null;};
  const playerProfile=(p,teamId)=>p?.player_id?playerProfiles[String(p.player_id)+":"+String(teamId||"")]:null;
  const lineupPlayerSummary=(side,teamId)=>{
    const starters=Array.isArray(side?.starters)?side.starters:[];
    const subs=Array.isArray(side?.subs)?side.subs:[];
    const withData=starters.map(p=>({player:p,profile:playerProfile(p,teamId)})).filter(x=>x.profile);
    const benchWithData=subs.filter(p=>playerProfile(p,teamId)).length;
    const ranked=[...withData].sort((x,y)=>{
      const score=z=>(Number(z.profile.per90?.xgChain)||0)+(Number(z.profile.per90?.xag)||0)*.5;
      return score(y)-score(x);
    }).slice(0,3);
    const impact=ranked.length?ranked.map(x=>{
      const pr=x.profile;
      return (x.player.name||pr.name)+" ("+pr.matches+" jogos, "+fmt(pr.averageMinutes)+" min/jogo, xG chain/90 "+fmt(pr.per90?.xgChain)+", xAG/90 "+fmt(pr.per90?.xag)+", 2.ª parte: "+fmt(pr.halvesPerMatch?.secondHalfGoals)+" golos e "+fmt(pr.halvesPerMatch?.secondHalfXg)+" xG/jogo)";
    }).join("; "):"sem amostra individual suficiente";
    return starters.length+" titulares, "+withData.length+" com dados individuais recentes; suplentes com histórico "+benchWithData+"/"+subs.length+". Principais contribuintes: "+impact+".";
  };
  function render(){
    const backtest=window.FutLabBacktest||null;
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
      const panel=document.createElement("details");
      panel.className="pitch-xg-panel pitch-data-details";
      const title=document.createElement("summary");
      title.textContent="Ver análise estatística completa e contexto do jogo";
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
          first.textContent="1.ª parte: xG "+fmt(t.xgFirstHalfFor)+" / xGA "+fmt(t.xgFirstHalfAgainst)+" ("+(t.firstHalfMatches||0)+" jogos) · 2.ª parte: xG "+fmt(t.xgSecondHalfFor)+" / xGA "+fmt(t.xgSecondHalfAgainst)+" ("+(t.secondHalfMatches||0)+" jogos).";
          const momentum=document.createElement("small");
          momentum.textContent="Controlo histórico do momentum (pressão acumulada a favor da equipa): "+(t.momentumControlPct===null||t.momentumControlPct===undefined?"—":fmt(t.momentumControlPct)+"%")+" · amostra "+(t.momentumMatches||0)+" jogos. Indicador descritivo, não previsão.";
          const rest=document.createElement("small");
          const restDays=fixture?daysBetween(fixture.time_utc,t.lastPlayed):null;
          rest.textContent=restDays===null?"Descanso: indisponível":"Descanso observado: "+restDays.toFixed(1)+" dias · jogos nos últimos 14 dias: "+(t.gamesLast14Days??"—");
          const territory=document.createElement("small");
          territory.textContent="Posse "+fmt(t.possession)+"% · controlo do último terço "+fmt(t.fieldTilt)+"% · entradas no último terço "+fmt(t.finalThirdEntries)+"/jogo · entradas na área "+fmt(t.boxEntries)+"/jogo · toques na área "+fmt(t.touchesOppBox)+"/jogo · posição média das ações "+fmt(t.avgActionX)+" m";
          const passing=document.createElement("small");
          passing.textContent="Passes "+fmt(t.passes)+"/jogo · precisão "+fmt(t.passAccuracy)+"% · passes no meio-campo próprio "+fmt(t.ownHalfPasses)+" · passes no meio-campo adversário "+fmt(t.passesInOppHalf)+" · progressivos "+fmt(t.progressivePasses)+"/jogo ("+fmt(t.progressivePassDistance)+" m) · passes-chave "+fmt(t.keyPasses)+"/jogo · passes para a área "+fmt(t.passesIntoBox)+"/jogo · bolas longas certas "+fmt(t.longBallsAccuracy)+"% · cruzamentos certos "+fmt(t.accurateCrosses)+" · passes de rutura "+fmt(t.throughBalls)+" · PPDA "+fmt(t.ppda);
          const efficiency=document.createElement("small");
          efficiency.textContent="Conversão de remates "+fmt(t.conversionRate)+"% · defesas do guarda-redes "+fmt(t.savePct)+"% · remates enquadrados "+fmt(t.shotsOnTarget)+"/jogo · grandes oportunidades "+fmt(t.bigChances)+"/jogo · cantos "+fmt(t.corners)+"/jogo";
          const setplay=document.createElement("small");
          setplay.textContent="xG total "+fmt(t.xgFor)+" · npxG (sem penáltis) "+fmt(t.npxgForRecent)+" · xG de bola parada "+fmt(t.xgSetPlay)+" · xG concedido em bolas paradas "+fmt(t.xgAgainstSetPlay)+" · xG de jogo corrido "+fmt(t.xgOpenPlay);
          const style=document.createElement("small");
          const styleName=(t.passesPerSequence>=4.2&&t.directSpeed<2)?"construção mais apoiada":(t.directSpeed>=2.1||t.directAttacks>=4)?"tendência mais vertical/direta":"estilo misto ou sem amostra suficiente";
          style.textContent="Indicadores táticos: "+styleName+" · passes por sequência "+fmt(t.passesPerSequence)+" · velocidade direta "+fmt(t.directSpeed)+" · duração das sequências "+fmt(t.sequenceTime)+" s · posição média das ações "+fmt(t.avgActionX)+" m · rede de passes: centralização "+fmt(t.passNetworkCentralization)+" ("+(t.passNetworkMatches||0)+" jogos), principal ligação "+(t.passNetworkHub||"—")+" · heatmap: "+fmt(t.heatmapAttackingThirdPct)+"% de ações no último terço ("+(t.heatmapMatches||0)+" jogos).";
          const impact=document.createElement("small");
          impact.textContent="Criação e pressão: xT "+fmt(t.xtTotal)+" · VAEP "+fmt(t.vaepTotal)+" (ofensivo "+fmt(t.vaepOffensive)+", defensivo "+fmt(t.vaepDefensive)+") · PV "+fmt(t.pvTotal)+" · xAG "+fmt(t.xag)+" · ações que criam remates "+fmt(t.sca)+"/jogo (passe vivo "+fmt(t.scaPassLive)+", bola parada "+fmt(t.scaPassDead)+", remate "+fmt(t.scaShot)+", condução "+fmt(t.scaTakeOn)+") · conduções progressivas "+fmt(t.progressiveCarries)+"/jogo · perdas recuperadas alto no campo "+fmt(t.highTurnovers)+"/jogo · recuperações em 5 s "+fmt(t.counterpressRegains5s)+"/jogo · tempo médio de recuperação "+fmt(t.ballRecoveryTime)+" s.";
          const physical=document.createElement("small");
          physical.textContent="Carga física média por jogo: "+fmt(t.distanceCoveredKm)+" km percorridos · "+fmt(t.runningDistanceKm)+" km a correr · "+fmt(t.sprintingDistanceKm)+" km em sprint · "+fmt(t.sprints)+" sprints. Dados coletivos, não minutos individuais.";
          const chance=document.createElement("small");
          chance.textContent="Qualidade e volume ofensivo: "+fmt(t.bigChances)+" grandes oportunidades/jogo · "+fmt(t.bigChancesMissed)+" falhadas · "+fmt(t.touchesOppBox)+" toques na área/jogo · "+fmt(t.shotsOnTarget)+" remates enquadrados · "+fmt(t.shotsOffTarget)+" fora · "+fmt(t.shotsOutsideBox)+" de fora da área · "+fmt(t.shotsWoodwork)+" aos ferros · "+fmt(t.offsides)+" foras de jogo · "+fmt(t.successfulDribbles)+" dribles bem-sucedidos.";
          const defensive=document.createElement("small");
          defensive.textContent="Duelos e defesa: "+fmt(t.duelsWon)+" duelos ganhos/jogo · "+fmt(t.groundDuelsWon)+" duelos no solo · "+fmt(t.aerialsWon)+" aéreos ganhos · "+fmt(t.tackles)+" desarmes · "+fmt(t.interceptions)+" interceções · "+fmt(t.clearances)+" alívios · "+fmt(t.blocks)+" bloqueios · "+fmt(t.fouls)+" faltas · "+fmt(t.yellowCards)+" amarelos.";
          const shotRow=document.createElement("small");
          shotRow.textContent="Perfil de remate (amostra de "+(t.shotProfileMatches||0)+" jogos): "+fmt(t.shotsInsideBoxPct)+"% dentro da área · "+fmt(t.setPieceShotPct)+"% de bola parada · "+fmt(t.fastBreakShotPct)+"% em transição rápida · "+fmt(t.headerShotPct)+"% de cabeça · pé direito "+fmt(t.rightFootShotPct)+"% · pé esquerdo "+fmt(t.leftFootShotPct)+"%.";
          item.append(p,q,r,venue,strength,first,momentum,rest,territory,passing,efficiency,setplay,style,impact,physical,chance,defensive,shotRow);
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
      const hSubs=Array.isArray(lineups?.home?.subs)?lineups.home.subs.length:Array.isArray(lineups?.home?.substitutes)?lineups.home.substitutes.length:0;
      const aSubs=Array.isArray(lineups?.away?.subs)?lineups.away.subs.length:Array.isArray(lineups?.away?.substitutes)?lineups.away.substitutes.length:0;
      if(hCount>0||aCount>0){
        const complete=hCount===11&&aCount===11;
        const confirmed=complete&&!!lineups.home.confirmed&&!!lineups.away.confirmed;
        const status=confirmed?"confirmados":complete?"previstos, ainda não oficiais":"parciais/incompletos";
        lineupNote.textContent="Alinhamentos "+status+": "+hCount+" titulares de "+names[0]+" e "+aCount+" de "+names[1]+". Suplentes listados: "+hSubs+" e "+aSubs+" respetivamente; a qualidade/profundidade do banco não é presumida.";
      }else{
        lineupNote.textContent="Alinhamentos: ainda não publicados/disponíveis para este jogo.";
      }
      panel.appendChild(lineupNote);
      const playerForm=document.createElement("small");
      playerForm.className="pitch-xg-note";
      playerForm.textContent="Forma individual recente (janela até 60 dias): "+names[0]+" — "+lineupPlayerSummary(lineups?.home,fixture?.home_team?.id)+" "+names[1]+" — "+lineupPlayerSummary(lineups?.away,fixture?.away_team?.id);
      panel.appendChild(playerForm);
      const apiFootball=fixture?.context?.apiFootball||{};
      const apiFootballStatus=providerStatus.apiFootball||{};
      const absences=document.createElement("small");
      absences.className="pitch-xg-note";
      if(Array.isArray(apiFootball.injuries)){
        const missing=apiFootball.injuries.filter(x=>(x.player?.type||"").toLowerCase().includes("missing"));
        const doubtful=apiFootball.injuries.filter(x=>(x.player?.type||"").toLowerCase().includes("question"));
        const describe=x=>(x.player?.name||"Jogador")+" ("+(x.player?.reason||x.player?.type||"motivo não indicado")+")";
        absences.textContent=missing.length?"Ausências reportadas: "+missing.map(describe).join("; ")+". "+(doubtful.length?"Dúvidas: "+doubtful.map(describe).join("; "):""):"A API-Football não devolveu ausências registadas; isso não confirma que o plantel esteja completo.";
      }else if(apiFootball.injuriesUnavailable){
        absences.textContent="Lesões/castigos: "+apiFootball.injuriesUnavailable+".";
      }else if(apiFootballStatus.fixturesStatus==="plan_limited"){
        absences.textContent="Lesões/castigos: indisponíveis porque o plano API-Football associado não autoriza dados da época atual. É necessária uma subscrição com acesso à época 2026/27.";
      }else{
        absences.textContent="Lesões/castigos: API-Football ainda não está configurada. Para ativar, adicionar o segredo APIFOOTBALL_KEY ao GitHub; nunca colocar a chave no site.";
      }
      panel.appendChild(absences);
      // Avaliação transparente: robustez da análise e cobertura dos dados são dimensões diferentes.
      const top3=card.querySelector(".top3bets");
      if(top3 && !top3.querySelector(".pitch-assessment")){
        const level=value=>{
          if(value<20)return {label:"Muito baixa",color:"#9b1c1c"};
          if(value<40)return {label:"Baixa",color:"#e36b6b"};
          if(value<60)return {label:"Moderada",color:"#d39a32"};
          if(value<80)return {label:"Boa",color:"#91c99a"};
          return {label:"Muito boa",color:"#247747"};
        };
        const has=(v)=>v!==null&&v!==undefined&&Number.isFinite(Number(v));
        const teamCoverage=(t,lineup,teamId)=>{
          if(!t)return {coverage:0,robustness:0,available:0,total:29,xg:0};
          const starters=Array.isArray(lineup?.starters)?lineup.starters:[];
          const playerSamples=starters.filter(p=>playerProfile(p,teamId)).length;
          const checks=[
            (t.matches||0)>=3,
            has(t.goalsFor)&&has(t.goalsAgainst),
            (t.xgMatches||0)>=1&&has(t.xgFor)&&has(t.xgAgainst),
            has(t.shotsFor)&&has(t.shotsAgainst),
            has(t.xgotFor)&&has(t.xgotAgainst),
            !!((t.home?.matches||0)+(t.away?.matches||0)),
            has(t.elo),
            (t.firstHalfMatches||0)>=1&&has(t.xgFirstHalfFor)&&has(t.xgFirstHalfAgainst),
            !!t.lastPlayed,
            has(t.possession)&&has(t.fieldTilt),
            has(t.finalThirdEntries)&&has(t.boxEntries),
            has(t.passAccuracy)&&has(t.passesIntoBox),
            has(t.ppda)&&has(t.directSpeed),
            has(t.conversionRate)||has(t.savePct),
            has(t.xgSetPlay)||has(t.xgAgainstSetPlay),
            has(t.xtTotal)&&has(t.xag),
            has(t.progressiveCarries)&&has(t.highTurnovers),
            has(t.counterpressRegains5s)||has(t.ballRecoveryTime),
            has(t.sequenceTime)&&has(t.directAttacks),
            (t.shotProfileMatches||0)>=3&&has(t.shotsInsideBoxPct),
            has(t.distanceCoveredKm)&&has(t.sprints),
            has(t.bigChances)&&has(t.touchesOppBox),
            has(t.npxgForRecent)&&has(t.npxgAgainstRecent),
            has(t.progressivePassDistance)&&has(t.passes),
            (t.passNetworkMatches||0)>=2&&has(t.passNetworkCentralization),
            (t.heatmapMatches||0)>=2&&has(t.heatmapAttackingThirdPct),
            (t.secondHalfMatches||0)>=3&&has(t.xgSecondHalfFor)&&has(t.xgSecondHalfAgainst),
            (t.momentumMatches||0)>=2&&has(t.momentumControlPct),
            starters.length>=7&&playerSamples>=5
          ];
          const available=checks.filter(Boolean).length;
          const coverage=available/checks.length*100;
          const robustnessRaw=
            35*Math.min((t.xgMatches||0)/8,1)+
            15*Math.min((t.matches||0)/5,1)+
            10*((t.home?.xgMatches||0)>=2||(t.away?.xgMatches||0)>=2?1:0)+
            10*(has(t.xgotFor)&&has(t.xgotAgainst)?1:0)+
            10*(has(t.elo)?1:0)+
            5*((t.firstHalfMatches||0)>=3?1:0)+
            5*(t.lastPlayed?1:0)+
            5*(has(t.possession)&&has(t.fieldTilt)?1:0)+
            5*((t.saveMatches||0)>=3&&has(t.savePct)?1:0)+
            5*(has(t.xgSetPlay)&&has(t.xgAgainstSetPlay)?1:0)+
            5*(has(t.xtTotal)&&has(t.xag)?1:0)+
            5*(has(t.npxgForRecent)&&has(t.npxgAgainstRecent)?1:0)+
            5*((t.matches||0)>=5&&has(t.goalsForRecent)&&has(t.goalsAgainstRecent)?1:0)+
            5*has(t.formPointsWeighted);
          const robustness=robustnessRaw/130*100;
          return {coverage,robustness,available,total:checks.length,xg:t.xgMatches||0};
        };
        const hc=teamCoverage(a,lineups?.home,fixture?.home_team?.id),ac=teamCoverage(b,lineups?.away,fixture?.away_team?.id);
        const coverage=(hc.coverage+ac.coverage)/2;
        const robustness=(hc.robustness+ac.robustness)/2;
        const covLevel=level(coverage),robLevel=level(robustness);
        const assessment=document.createElement("div");
        assessment.className="pitch-assessment";
        const heading=document.createElement("strong");
        heading.textContent="Qualidade da análise";
        assessment.appendChild(heading);
        const makeRow=(label,result,detail)=>{
          const row=document.createElement("div");row.className="pitch-assessment-row";
          const left=document.createElement("span");left.textContent=label;
          const right=document.createElement("span");right.className="pitch-level";
          right.style.background=result.color;right.textContent=result.label;
          row.append(left,right);assessment.appendChild(row);
          const small=document.createElement("small");small.textContent=detail;assessment.appendChild(small);
        };
        makeRow("Confiança da análise",robLevel,
          "Baseada na dimensão das amostras e na consistência dos indicadores — não é a probabilidade da aposta.");
        makeRow("Cobertura dos dados",covLevel,
          "Indicadores disponíveis: "+(hc.available+ac.available)+" de "+(hc.total+ac.total)+
          " · amostra xG: "+hc.xg+" jogos ("+names[0]+") e "+ac.xg+" jogos ("+names[1]+").");
        const note=document.createElement("small");
        note.className="pitch-assessment-note";
        note.textContent="Escala: muito baixa → baixa → moderada → boa → muito boa. Dados em falta reduzem a avaliação; não são estimados nem tratados como zero.";
        assessment.appendChild(note);
        const disclaimer=top3.querySelector(".top3-disclaimer");
        if(disclaimer)disclaimer.insertAdjacentElement("afterend",assessment);
        else top3.appendChild(assessment);
      }
      const disclaimer=document.createElement("small");
      disclaimer.className="pitch-xg-note";
      disclaimer.textContent="Forma e métricas históricas. V = vitória, E = empate, D = derrota. xG mede qualidade das ocasiões; xGA, a qualidade concedida. Dados em falta não são tratados como zero.";
      panel.appendChild(disclaimer);
      const checklist=document.createElement("small");
      checklist.className="pitch-xg-note";
      checklist.textContent="Entram atualmente nas probabilidades TOP 3: xG/xGA e npxG, xGOT, forma e golos recentes, divisão casa/fora, Elo, xT/xAG, xG de bolas paradas, percentagem de defesas validada, posse/controlo territorial e descanso. A primeira parte usa xG específico quando há amostra. Dados recolhidos mas apenas contextuais (não alteram ainda as probabilidades): H2H, classificação, momentum, heatmaps, rede de passes, carga física, duelos/cartões, estilo tático, forma individual, árbitro, estádio, meteorologia, lesões, odds e previsão externa. Alinhamentos só são confirmados quando a API o indica. A confiança avalia a robustez dos inputs do modelo; a cobertura inclui também indicadores contextuais. O backtest ainda não valida o TOP 3 completo.";
      panel.appendChild(checklist);
      if(backtest){
        const bt=document.createElement("small");
        bt.className="pitch-xg-note";
        const one=backtest.markets?.["1x2"];
        const over=backtest.markets?.over25;
        const btts=backtest.markets?.btts;
        bt.textContent=backtest.markets
          ?"Backtest histórico walk-forward (baseline independente, não o TOP 3): "+backtest.predictions+" previsões · Brier 1X2 "+fmt(one?.brier)+" · Log Loss 1X2 "+fmt(one?.logLoss)+" · Brier Over 2,5 "+fmt(over?.brier)+" · Brier Ambas Marcam "+fmt(btts?.brier)+". "+(backtest.predictions<backtest.minimumForInterpretation?"Amostra abaixo do mínimo de "+backtest.minimumForInterpretation+" para interpretação.":"Métricas apenas diagnósticas; não provam rentabilidade.")
          :"Backtest PitchAPI xG: "+backtest.predictions+" previsões · Brier 1X2 "+fmt(backtest.brier1x2)+" · Log Loss "+fmt(backtest.logLoss1x2)+". Não representa a calibração do TOP 3 completo.";
        panel.appendChild(bt);
      }
      const pitchBaseline=window.FutLabPitchBaseline||null;
      if(pitchBaseline){
        const bt=document.createElement("small");
        bt.className="pitch-xg-note";
        bt.textContent="Baseline xG com métricas PitchAPI: "+pitchBaseline.predictions+" previsões · Brier 1X2 "+fmt(pitchBaseline.brier1x2)+" · Log Loss 1X2 "+fmt(pitchBaseline.logLoss1x2)+". Modelo de referência separado do histórico de resultados e do TOP 3 live.";
        panel.appendChild(bt);
      }
      // Contexto de competição e H2H, recolhido por jogo e sem inferir motivação.
      const context=fixture?.context||{};
      const extra=document.createElement("details");
      extra.className="pitch-context";
      const summaryEl=document.createElement("summary");
      summaryEl.textContent="Contexto do jogo · classificação, H2H, estádio e arbitragem";
      extra.appendChild(summaryEl);
      const contextBody=document.createElement("div");
      contextBody.className="pitch-context-body";
      const table=context.standings;
      if(table?.home||table?.away){
        const row=document.createElement("small");
        const sideText=(x)=>x?(x.position+".º · "+x.points+" pts · "+x.played+" jogos · DG "+(x.goalDifference>0?"+":"")+x.goalDifference):"classificação indisponível";
        row.textContent="Classificação ("+(table.league||"liga")+"): "+names[0]+" — "+sideText(table.home)+"; "+names[1]+" — "+sideText(table.away)+".";
        contextBody.appendChild(row);
      }else{
        const row=document.createElement("small");row.textContent="Classificação: indisponível para este jogo.";contextBody.appendChild(row);
      }
      const meta=context.summary||{};
      const objectName=v=>typeof v==="string"?v:(v&&typeof v==="object"?(v.name||v.short_name||v.title||""):"");
      const referee=objectName(meta.referee);
      const stadium=objectName(meta.stadium)||objectName(meta.venue);
      const city=meta.stadium?.city||meta.venue?.city||meta.city||"";
      const surface=meta.stadium?.surface||meta.stadium?.pitch_type||meta.venue?.surface||"";
      const dimensions=meta.stadium?.dimensions||meta.venue?.dimensions||"";
      const capacity=meta.stadium?.capacity||meta.venue?.capacity||"";
      const venueDetails=apiFootball.venueDetails||{};
      const venueRow=document.createElement("small");
      venueRow.textContent="Árbitro: "+(referee||"não indicado pela API")+". Estádio: "+(stadium||apiFootball.venue?.name||"não indicado pela API")+(city?" · "+city:"")+(venueDetails.surface?" · piso: "+venueDetails.surface:"")+(venueDetails.capacity?" · capacidade: "+Number(venueDetails.capacity).toLocaleString("pt-PT"):"")+". Dimensões do relvado e condição real: sem dados confirmados.";
      contextBody.appendChild(venueRow);
      const travel=apiFootball.travel;
      const travelRow=document.createElement("small");
      travelRow.textContent=travel
        ?"Deslocação geográfica aproximada (linha reta): "+(travel.homeTeamCity||"cidade da equipa da casa indisponível")+" → estádio "+(travel.homeDistanceKm===null?"—":fmt(travel.homeDistanceKm)+" km")+"; "+(travel.awayTeamCity||"cidade da equipa visitante indisponível")+" → estádio "+(travel.awayDistanceKm===null?"—":fmt(travel.awayDistanceKm)+" km")+". Não é distância de estrada/voo."
        :"Distância de viagem: sem cidades de origem confirmadas.";
      contextBody.appendChild(travelRow);
      const profile=context.refereeProfile;
      const profileRow=document.createElement("small");
      profileRow.textContent=profile
        ?"Perfil do árbitro ("+(profile.matches<5?"amostra pequena de ":"amostra de ")+profile.matches+" jogos): "+profile.avgYellowCards+" amarelos/jogo · "+profile.avgRedCards+" vermelhos/jogo · "+profile.penaltiesPerMatch+" penáltis/jogo."
        :"Perfil disciplinar do árbitro: sem amostra histórica suficiente/disponível.";
      contextBody.appendChild(profileRow);
      const h2h=context.h2h||{};
      let h2hRows=[];
      if(Array.isArray(h2h))h2hRows=h2h;
      else if(Array.isArray(h2h.recent_matches))h2hRows=h2h.recent_matches;
      else for(const key of ["matches","history","meetings","results","head_to_head","h2h"]){
        if(Array.isArray(h2h[key])){h2hRows=h2h[key];break;}
      }
      const cutoff=Date.now()-3*365.25*24*60*60*1000;
      const played=h2hRows.filter(x=>{
        if(!x||x.finished===false||x.score_home===null||x.score_home===undefined||x.score_away===null||x.score_away===undefined)return false;
        const stamp=Date.parse(x.date||x.time_utc||"");
        return Number.isFinite(stamp)&&stamp>=cutoff;
      }).slice(0,5);
      if(played.length){
        const hrow=document.createElement("small");
        hrow.textContent="H2H nos últimos 3 anos ("+(h2h.total_matches??played.length)+" confrontos no histórico; "+(h2h.home_wins??"—")+" vitórias casa, "+(h2h.draws??"—")+" empates, "+(h2h.away_wins??"—")+" vitórias fora): "+played.map(x=>{
          const hn=objectName(x.home_team)||objectName(x.home)||x.home_name||"Casa";
          const an=objectName(x.away_team)||objectName(x.away)||x.away_name||"Fora";
          const date=x.date||x.time_utc||"";
          return (date?String(date).slice(0,10)+" · ":"")+hn+" "+x.score_home+"–"+x.score_away+" "+an;
        }).join(" | ")+".";
        contextBody.appendChild(hrow);
      }else{
        const hrow=document.createElement("small");
        hrow.textContent=h2h&&Number(h2h.total_matches)>0
          ?"H2H histórico: "+h2h.total_matches+" jogos · "+(h2h.home_wins??"—")+" vitórias casa · "+(h2h.draws??"—")+" empates · "+(h2h.away_wins??"—")+" vitórias fora; sem resultados recentes dentro dos últimos 3 anos."
          :h2h&&Number(h2h.total_matches)===0
          ?"H2H: a PitchAPI não encontrou confrontos anteriores entre estas equipas."
          :"H2H: histórico recente não disponível na resposta da API.";
        contextBody.appendChild(hrow);
      }
      if(apiFootballStatus.fixturesStatus==="plan_limited"){
        const providerNotice=document.createElement("small");
        providerNotice.className="pitch-xg-note";
        providerNotice.textContent="Estado da API-Football: o plano atual não permite consultar a época 2026/27. A integração foi pausada para não gastar quota; lesões, odds e previsões externas só ficam disponíveis com um plano que inclua a época atual.";
        contextBody.appendChild(providerNotice);
      }
      const externalOdds=apiFootball.odds||[];
      const oddsBooks=externalOdds.flatMap(x=>x.bookmakers||[]);
      const oddsMarkets=oddsBooks.flatMap(book=> (book.bets||[]).map(bet=>({book:book.name,name:bet.name,values:bet.values||[]})));
      const oddsRow=document.createElement("small");
      oddsRow.textContent=oddsMarkets.length
        ?"Odds de mercado (referência externa, não entram automaticamente no modelo): "+oddsBooks.length+" casas · "+oddsMarkets.slice(0,4).map(m=>m.book+" — "+m.name+": "+m.values.slice(0,4).map(v=>v.value+" "+v.odd).join(", ")).join(" | ")
        :apiFootball.oddsUnavailable?"Odds pré-jogo: "+apiFootball.oddsUnavailable+".":apiFootballStatus.fixturesStatus==="plan_limited"?"Odds pré-jogo: indisponíveis no plano API-Football atual para a época 2026/27.":"Odds pré-jogo: sem cotações devolvidas pela API-Football ou integração ainda não configurada.";
      contextBody.appendChild(oddsRow);
      const predictionRows=apiFootball.prediction||[];
      const prediction=predictionRows[0]?.predictions;
      const predictionRow=document.createElement("small");
      predictionRow.textContent=prediction
        ?"Modelo independente API-Football (comparação, não combinado): vencedor previsto "+(prediction.winner?.name||"—")+" · probabilidades "+(prediction.percent?.home||"—")+" casa / "+(prediction.percent?.draw||"—")+" empate / "+(prediction.percent?.away||"—")+" fora · "+(prediction.advice||"sem conselho textual")+"."
        :apiFootball.predictionUnavailable?"Previsão externa: "+apiFootball.predictionUnavailable+".":apiFootballStatus.fixturesStatus==="plan_limited"?"Previsão externa independente: indisponível no plano API-Football atual para a época 2026/27.":"Previsão externa independente: indisponível.";
      contextBody.appendChild(predictionRow);
      const weather=fixture?.context?.weather;
      const weatherRow=document.createElement("small");
      weatherRow.textContent=weather
        ?"Meteorologia prevista em "+weather.city+": "+weather.description+" · "+fmt(weather.temperatureC)+" °C · probabilidade de precipitação "+fmt(weather.precipitationProbability)+"% · vento "+fmt(weather.windKmh)+" km/h (rajadas "+fmt(weather.windGustKmh)+"). Fonte: Open-Meteo. Não descreve o estado do relvado."
        :"Meteorologia: sem coordenadas/cidade do estádio confirmadas para este jogo.";
      contextBody.appendChild(weatherRow);
      const limitations=document.createElement("small");
      limitations.textContent="Ainda sem dados fiáveis sobre estado real do relvado, dimensões, lotação, minutos acumulados de todos os jogadores, profundidade qualitativa do banco, regressos não comunicados, viagens efetivas, ambiente interno ou motivação subjetiva. A forma individual só é apresentada quando existem estatísticas de jogadores e alinhamento disponível. O perfil do árbitro é calculado apenas nos jogos com eventos e amostra identificada; não é uma previsão disciplinar.";
      contextBody.appendChild(limitations);
      extra.appendChild(contextBody);
      panel.appendChild(extra);
      const target=card.querySelector(".top3bets")||card.querySelector("footer")||card;
      target.insertAdjacentElement("afterend",panel);
    });
  }
  Promise.all([
    (window.FutLabPitchDataPromise||fetch("pitchapi-app.json",{cache:"no-store"}).then(r=>r.ok?r.json():null)),
    fetch("pitchapi-backtest.json",{cache:"no-store"}).then(r=>r.ok?r.json():null).catch(()=>null),
    fetch("pitchapi-baseline.json",{cache:"no-store"}).then(r=>r.ok?r.json():null).catch(()=>null)
  ]).then(([data,backtest,pitchBaseline])=>{
    if(!data||!data.teams) return;
    window.FutLabBacktest=backtest;
    window.FutLabPitchBaseline=pitchBaseline;
    providerStatus=data.providerStatus||{};
    Object.values(data.teams).forEach(t=>{if(t.name) byName[norm(t.name)]=t;});
    pitchMatches=data.matches||{};
    playerProfiles=data.playerProfiles||{};
    window.FutLabPlayerProfiles=playerProfiles;
    window.FutLabTeamStats=byName;
    render();
    const root=document.getElementById("root");
    if(root) new MutationObserver(render).observe(root,{childList:true,subtree:true});
  }).catch(()=>{});
})();