(function(g){
"use strict";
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
const finite=v=>typeof v==="number"&&Number.isFinite(v);
const clamp=(v,a,b)=>Math.max(a,Math.min(b,v));
function poisson(lambda){
 const out=[Math.exp(-lambda)];
 for(let i=1;i<=30;i++)out[i]=out[i-1]*lambda/i;
 const sum=out.reduce((a,b)=>a+b,0);
 return out.map(v=>v/sum);
}
function getTeam(name){
 const all=g.FutLabTeamStats||{};
 return all[norm(name)]||Object.values(all).find(t=>norm(t.name)===norm(name))||null;
}
const HISTORY_MIN_MATCHES=5;
function historyVenue(match,name,venue){
 const context=g.FutLabModelContext,teams=context&&context.teams;
 if(!teams||!match||!match.league)return null;
 const prefix=String(match.league)+"|";
 const direct=teams[prefix+name];
 if(direct&&direct[venue])return direct[venue];
 for(const key of Object.keys(teams)){
  if(key.startsWith(prefix)&&norm(key.slice(prefix.length))===norm(name)){
   return teams[key]&&teams[key][venue]||null;
  }
 }
 return null;
}
function applyModelContext(match,homeLambda,awayLambda){
 let lh=homeLambda,la=awayLambda;
 const notes=[];
 if(!finite(lh)||!finite(la)||lh<=0||la<=0)return {lh,la,notes};
 const homeHistory=historyVenue(match,match.home,"home"),awayHistory=historyVenue(match,match.away,"away");
 const homeN=homeHistory&&finite(homeHistory.matches)?homeHistory.matches:0;
 const awayN=awayHistory&&finite(awayHistory.matches)?awayHistory.matches:0;
 if(homeN>=HISTORY_MIN_MATCHES&&awayN>=HISTORY_MIN_MATCHES&&
    finite(homeHistory.avgGoalsFor)&&finite(awayHistory.avgGoalsAgainst)&&
    finite(awayHistory.avgGoalsFor)&&finite(homeHistory.avgGoalsAgainst)){
  const observedHome=(homeHistory.avgGoalsFor+awayHistory.avgGoalsAgainst)/2;
  const observedAway=(awayHistory.avgGoalsFor+homeHistory.avgGoalsAgainst)/2;
  const weight=Math.min(.04,.04*Math.min(homeN,awayN)/10);
  lh=clamp(lh*(1-weight)+observedHome*weight,.15,4.2);
  la=clamp(la*(1-weight)+observedAway*weight,.15,4.2);
  notes.push("Supabase: ajuste suave de "+(weight*100).toFixed(1)+"% com "+homeN+" jogos em casa e "+awayN+" fora.");
 }
 const context=g.FutLabModelContext,weather=context&&context.weather&&context.weather[String(match&&match.id)];
 if(weather&&weather.updatedAt&&weather.forecastFor&&match&&match.date){
  const updated=Date.parse(weather.updatedAt),kickoff=Date.parse(match.date),forecast=Date.parse(weather.forecastFor),now=Date.now();
  const recent=Number.isFinite(updated)&&now-updated<=48*3600000&&updated<=now+5*60000;
  const aligned=Number.isFinite(kickoff)&&Number.isFinite(forecast)&&Math.abs(kickoff-forecast)<=3*3600000;
  if(recent&&aligned){
   let penalty=0;
   if(finite(weather.precipitationProbability)&&finite(weather.precipitationMm)&&weather.precipitationProbability>=70&&weather.precipitationMm>=1.5)penalty+=.01;
   if(finite(weather.windSpeedKmh)&&weather.windSpeedKmh>=45)penalty+=.01;
   if(finite(weather.weatherCode)&&[65,75,82,86,95,96,99].includes(weather.weatherCode))penalty+=.01;
   penalty=Math.min(penalty,.03);
   if(penalty>0){
    const factor=1-penalty;
    lh=clamp(lh*factor,.15,4.2);la=clamp(la*factor,.15,4.2);
    notes.push("Open-Meteo: ajuste meteorológico prudente de "+(penalty*100).toFixed(1)+"%.");
   }
  }
 }
 return {lh,la,notes};
}
function daysBetween(dateA,dateB){
 const a=Date.parse(dateA),b=Date.parse(dateB);
 return Number.isFinite(a)&&Number.isFinite(b)?Math.max(0,(a-b)/86400000):null;
}
function restDaysFromCalendar(match,team){
 const rows=Array.isArray(g.FutLabCalendarMatches)?g.FutLabCalendarMatches:[];
 const target=Date.parse(match&&match.date);
 if(!Number.isFinite(target)||!team)return null;
 let latest=null;
 for(const previous of rows){
  if(!previous||String(previous.id)===String(match.id))continue;
  const kickoff=Date.parse(previous.date||"");
  if(!Number.isFinite(kickoff)||kickoff>=target||![norm(previous.home),norm(previous.away)].includes(norm(team)))continue;
  const status=String(previous.status||"").toUpperCase();
  const liveStatus=String((previous.live||{}).status||"").toUpperCase();
  const officialFinal=["FINISHED","AWARDED"].includes(status)||["FT","AET","PEN"].includes(liveStatus);
  const homeScore=(previous.live||{}).homeScore??previous.hg,awayScore=(previous.live||{}).awayScore??previous.ag;
  if(!officialFinal||homeScore===null||homeScore===undefined||awayScore===null||awayScore===undefined||
     !Number.isFinite(Number(homeScore))||!Number.isFinite(Number(awayScore)))continue;
  if(latest===null||kickoff>latest)latest=kickoff;
 }
 return latest===null?null:Math.max(0,(target-latest)/86400000);
}
function fatigueFactor(restDays){
 return finite(restDays)&&restDays<4?clamp((4-restDays)*.005,0,.015):0;
}
g.FutLabRestDaysFromCalendar=restDaysFromCalendar;
g.FutLabFatigueFactor=fatigueFactor;
function statsModel(match,p){
 const h=getTeam(match.home),a=getTeam(match.away);
 if(!h||!a||!finite(h.xgFor)||!finite(a.xgFor)||!finite(h.xgAgainst)||!finite(a.xgAgainst)||(h.xgMatches||0)<3||(a.xgMatches||0)<3)return null;
 const hVenue=h.home&&h.home.xgMatches>=2?h.home:null;
 const aVenue=a.away&&a.away.xgMatches>=2?a.away:null;
 const hAttackBase=hVenue&&finite(hVenue.xgFor)?hVenue.xgFor:(finite(h.xgForRecent)?h.xgForRecent:h.xgFor);
 const aDefBase=aVenue&&finite(aVenue.xgAgainst)?aVenue.xgAgainst:(finite(a.xgAgainstRecent)?a.xgAgainstRecent:a.xgAgainst);
 const aAttackBase=aVenue&&finite(aVenue.xgFor)?aVenue.xgFor:(finite(a.xgForRecent)?a.xgForRecent:a.xgFor);
 const hDefBase=hVenue&&finite(hVenue.xgAgainst)?hVenue.xgAgainst:(finite(h.xgAgainstRecent)?h.xgAgainstRecent:h.xgAgainst);
 // Exclui parte do xG de penáltis para não deixar poucos penáltis recentes dominar a estimativa.
 const blendNonPenalty=(base,npxg)=>finite(base)&&finite(npxg)?base*.8+npxg*.2:base;
 const hAttack=blendNonPenalty(hAttackBase,h.npxgForRecent);
 const aDef=blendNonPenalty(aDefBase,a.npxgAgainstRecent);
 const aAttack=blendNonPenalty(aAttackBase,a.npxgForRecent);
 const hDef=blendNonPenalty(hDefBase,h.npxgAgainstRecent);
 if(!finite(hAttack)||!finite(aAttack)||!finite(aDef)||!finite(hDef))return null;
 // xGOT modera a qualidade da finalização, com um limite para não sobrevalorizar amostras pequenas.
 const ratio=(got,xg)=>finite(got)&&finite(xg)&&xg>.15?clamp(got/xg,.75,1.25):1;
 const homeShotQuality=clamp(1+.06*((ratio(h.xgotFor,h.xgFor)-1)+(ratio(a.xgotAgainst,a.xgAgainst)-1))/2,.96,1.04);
 const awayShotQuality=clamp(1+.06*((ratio(a.xgotFor,a.xgFor)-1)+(ratio(h.xgotAgainst,h.xgAgainst)-1))/2,.96,1.04);
 let rawH=clamp((hAttack+aDef)/2*homeShotQuality,.15,4.2);
 let rawA=clamp((aAttack+hDef)/2*awayShotQuality,.15,4.2);
 // Forma de golos recentes complementa xG, mas só com pelo menos cinco jogos e peso baixo.
 if((h.matches||0)>=5&&(a.matches||0)>=5&&finite(h.goalsForRecent)&&finite(a.goalsAgainstRecent)&&finite(a.goalsForRecent)&&finite(h.goalsAgainstRecent)){
  const goalHome=(h.goalsForRecent+a.goalsAgainstRecent)/2;
  const goalAway=(a.goalsForRecent+h.goalsAgainstRecent)/2;
  rawH=clamp(rawH*.92+goalHome*.08,.15,4.2);
  rawA=clamp(rawA*.92+goalAway*.08,.15,4.2);
 }
 // Bolas paradas: combina produção própria com xG concedido pelo adversário.
 if(finite(h.xgSetPlay)&&finite(a.xgAgainstSetPlay)&&finite(a.xgSetPlay)&&finite(h.xgAgainstSetPlay)){
  const setHome=(h.xgSetPlay+a.xgAgainstSetPlay)/2;
  const setAway=(a.xgSetPlay+h.xgAgainstSetPlay)/2;
  rawH=clamp(rawH*.92+setHome*.08,.15,4.2);
  rawA=clamp(rawA*.92+setAway*.08,.15,4.2);
 }
 // xT e xAG medem progressão e criação de oportunidades; correção pequena e limitada.
 const threat=t=>finite(t.xtTotal)&&finite(t.xag)?(.6*t.xtTotal+.4*t.xag):finite(t.xtTotal)?t.xtTotal:finite(t.xag)?t.xag:null;
 const ht=threat(h),at=threat(a);
 if(finite(ht)&&finite(at)){
  const threatShift=clamp((ht-at)*.012,-.02,.02);
  rawH=clamp(rawH*(1+threatShift),.15,4.2);
  rawA=clamp(rawA*(1-threatShift),.15,4.2);
 }
 // Elo calculado dentro da mesma competição: pequena correção por força dos adversários.
 const eloDiff=finite(h.elo)&&finite(a.elo)?h.elo-a.elo:0;
 const eloShift=clamp(eloDiff/400*.08,-.08,.08);
 rawH=clamp(rawH*(1+eloShift),.15,4.2);
 rawA=clamp(rawA*(1-eloShift),.15,4.2);
 // A qualidade do guarda-redes adversário ajusta pouco a expectativa de golos.
 // A conversão observada é volátil; por isso não é usada isoladamente como força ofensiva.
 const keeperFactor=savePct=>finite(savePct)?clamp(1+((70-savePct)/100)*.10,.96,1.04):1;
 rawH=clamp(rawH*keeperFactor(a.savePct),.15,4.2);
 rawA=clamp(rawA*keeperFactor(h.savePct),.15,4.2);
 // Controlo territorial e progressão para zonas perigosas: correção limitada a ±1,5%.
 const pressure=t=>finite(t.possession)&&finite(t.fieldTilt)
   ?(.4*t.possession+.6*t.fieldTilt)
   :finite(t.fieldTilt)?t.fieldTilt:finite(t.possession)?t.possession:null;
 const hp=pressure(h),ap=pressure(a);
 if(finite(hp)&&finite(ap)){
  const territoryShift=clamp((hp-ap)/100*.03,-.015,.015);
  rawH=clamp(rawH*(1+territoryShift),.15,4.2);
  rawA=clamp(rawA*(1-territoryShift),.15,4.2);
 }
 // Fadiga calculada com os jogos oficiais concluídos do data.json; fallback para lastPlayed PitchAPI se o calendário não tiver amostra.
 const calendarRestHome=restDaysFromCalendar(match,match.home);
 const calendarRestAway=restDaysFromCalendar(match,match.away);
 const restHome=calendarRestHome,restAway=calendarRestAway;
 const homeFatigue=fatigueFactor(restHome),awayFatigue=fatigueFactor(restAway);
 if(homeFatigue>0)rawH=clamp(rawH*(1-homeFatigue),.15,4.2);
 if(awayFatigue>0)rawA=clamp(rawA*(1-awayFatigue),.15,4.2);
 if(finite(h.formPointsWeighted)&&finite(a.formPointsWeighted)){
  const formShift=clamp((h.formPointsWeighted-a.formPointsWeighted)*.006,-.018,.018);
  rawH=clamp(rawH*(1+formShift),.15,4.2);
  rawA=clamp(rawA*(1-formShift),.15,4.2);
 }
 const sample=Math.min(h.xgMatches||0,a.xgMatches||0);
 const venueFactor=(hVenue&&aVenue)?1:.78;
 const weight=clamp(.28*Math.min(sample/8,1)*venueFactor,.08,.28);
 let lh=clamp(Number(p.lh||rawH)*(1-weight)+rawH*weight,.15,4.2);
 let la=clamp(Number(p.la||rawA)*(1-weight)+rawA*weight,.15,4.2);
 const contextAdjustment=applyModelContext(match,lh,la);
 lh=contextAdjustment.lh;la=contextAdjustment.la;
 const ph=poisson(lh),pa=poisson(la);
 let outcomes=[0,0,0],over=0,btts=0;
 for(let i=0;i<ph.length;i++)for(let j=0;j<pa.length;j++){
  const q=ph[i]*pa[j]; outcomes[i>j?0:i===j?1:2]+=q;
  if(i+j>2)over+=q;if(i>0&&j>0)btts+=q;
 }
 const base=p.probs.map(Number),sum=base.reduce((x,y)=>x+y,0)||100;
 const probs=base.map((v,i)=>clamp((v/sum*100)*(1-weight)+outcomes[i]*100*weight,0,100));
 const total=probs.reduce((x,y)=>x+y,0)||100;
 const hFirst=hVenue&&hVenue.firstHalfMatches>=2&&finite(hVenue.xgFirstHalfFor)?hVenue.xgFirstHalfFor:h.xgFirstHalfFor;
 const aFirst=aVenue&&aVenue.firstHalfMatches>=2&&finite(aVenue.xgFirstHalfFor)?aVenue.xgFirstHalfFor:a.xgFirstHalfFor;
 const hFirstAgainst=hVenue&&hVenue.firstHalfMatches>=2&&finite(hVenue.xgFirstHalfAgainst)?hVenue.xgFirstHalfAgainst:h.xgFirstHalfAgainst;
 const aFirstAgainst=aVenue&&aVenue.firstHalfMatches>=2&&finite(aVenue.xgFirstHalfAgainst)?aVenue.xgFirstHalfAgainst:a.xgFirstHalfAgainst;
 const firstHalfReady=(h.firstHalfMatches>=3&&a.firstHalfMatches>=3&&finite(hFirst)&&finite(aFirst)&&finite(hFirstAgainst)&&finite(aFirstAgainst));
 const firstHalfLH=firstHalfReady?clamp((hFirst+aFirstAgainst)/2,.05,2.5):lh*.44;
 const firstHalfLA=firstHalfReady?clamp((aFirst+hFirstAgainst)/2,.05,2.5):la*.44;
 return {h,a,lh,la,weight,probs:probs.map(v=>v/total*100),
  over:Number.isFinite(Number(p.over25))?((1-weight)*Number(p.over25)+weight*over):over,
  btts:Number.isFinite(Number(p.btts))?((1-weight)*Number(p.btts)+weight*btts):btts,
  firstHalfLH,firstHalfLA,firstHalfSource:firstHalfReady?"xG específico da 1.ª parte":"aproximação de 44% dos golos esperados",
  eloDiff,restHome,restAway,contextNotes:contextAdjustment.notes};
}
function evidence(t){
 if(!t)return "sem amostra avançada";
 const f=(t.form||"").split("").join("·")||"forma indisponível";
 const bits=[f,(t.matches||0)+" jogos"];
 if(finite(t.xgFor)&&finite(t.xgAgainst))bits.push("xG "+t.xgFor.toFixed(2)+" / xGA "+t.xgAgainst.toFixed(2));
 if(finite(t.goalsFor)&&finite(t.goalsAgainst))bits.push(t.goalsFor.toFixed(1)+" golos marcados e "+t.goalsAgainst.toFixed(1)+" sofridos/jogo");
 return bits.join(", ");
}
function liveTop2(match){
 const live=match&&match.live, minute=Number(live?.elapsed), status=String(live?.status||"").toUpperCase();
 if(!live||!Number.isFinite(minute)||minute<1||minute>120||!["1H","HT","2H","ET","BT","LIVE","P","SUSP","INT"].includes(status))return null;
 const statsAt=Date.parse(live.statsUpdatedAt||"");
 if(!Number.isFinite(statsAt)||Date.now()-statsAt>45*60*1000)return [];
 const stats=Array.isArray(live.stats)?live.stats:[], find=team=>stats.find(x=>norm(x.team)===norm(team))||{};
 const h=find(match.home),a=find(match.away),hc=finite(h.corners)?h.corners:null,ac=finite(a.corners)?a.corners:null,hs=finite(h.shotsTotal)?h.shotsTotal:null,as=finite(a.shotsTotal)?a.shotsTotal:null;
 const totalCorners=hc!==null&&ac!==null?hc+ac:null,totalShots=hs!==null&&as!==null?hs+as:null,candidates=[];
 const cdf=(lambda,k)=>{if(k<0)return 0;let term=Math.exp(-lambda),sum=term;for(let i=1;i<=k;i++){term*=lambda/i;sum+=term;}return sum;};
 if(totalCorners!==null&&minute>0){
  const pace=totalCorners/minute*90,projected=clamp(pace*.35+9.5*.65,2,22),mean=totalCorners+projected*Math.max(0,90-minute)/90;
  for(const line of [4.5,5.5,6.5,7.5,8.5,9.5]){
   const k=Math.floor(line),over=clamp(1-cdf(Math.max(0,mean-totalCorners),k-totalCorners),0,1)*100;
   candidates.push({market:"Cantos live O"+line,label:"Mais de "+line+" cantos",prob:over,reason:"LIVE aos "+minute+"′: "+totalCorners+" cantos atuais. Projeção prudente ~"+mean.toFixed(1)+" cantos finais; probabilidade aproximada, não garantia."});
   candidates.push({market:"Cantos live U"+line,label:"Menos de "+line+" cantos",prob:100-over,reason:"LIVE aos "+minute+"′: "+totalCorners+" cantos atuais. Projeção prudente ~"+mean.toFixed(1)+" cantos finais; probabilidade aproximada, não garantia."});
  }
 }
 if(totalShots!==null&&minute>0){
  const pace=totalShots/minute*90,projected=clamp(pace*.35+24*.65,2,45),mean=totalShots+projected*Math.max(0,90-minute)/90;
  for(const line of [17.5,19.5,21.5,23.5,25.5]){
   const k=Math.floor(line),over=clamp(1-cdf(Math.max(0,mean-totalShots),k-totalShots),0,1)*100;
   candidates.push({market:"Remates live O"+line,label:"Mais de "+line+" remates",prob:over,reason:"LIVE aos "+minute+"′: "+totalShots+" remates atuais. Projeção total regularizada por média de referência; não é certeza."});
   candidates.push({market:"Remates live U"+line,label:"Menos de "+line+" remates",prob:100-over,reason:"LIVE aos "+minute+"′: "+totalShots+" remates atuais. Projeção total regularizada por média de referência; não é certeza."});
  }
 }
 const picks=candidates.filter(x=>x.prob>=50).sort((x,y)=>y.prob-x.prob),out=[];
 for(const x of picks){if(out.some(y=>y.market.startsWith(x.market.split(" ")[0])&&Math.abs(y.prob-x.prob)<4))continue;out.push(x);if(out.length===2)break;}
 return out.map((x,i)=>({...x,rank:i+1,prob:Math.round(x.prob*10)/10,reason:"LIVE · "+x.reason}));
}

function average(values){const v=values.filter(finite);return v.length?v.reduce((a,b)=>a+b,0)/v.length:null;}
function betclicBookPriority(book){
 const key=String(book?.key||"").trim().toLowerCase(),title=String(book?.title||"").trim().toLowerCase();
 if(key==="betclic_pt")return 0;
 if(key==="betclic")return 1;
 if(key==="betclic_fr")return 2;
 return key.includes("betclic")||title.includes("betclic")?3:Infinity;
}
function h2hMarket(book,match){
 const market=book.markets&&book.markets.h2h;if(!market)return null;
 const raw={};
 for(const outcome of market.outcomes||[]){
  const price=Number(outcome.price);if(!Number.isFinite(price)||price<=1)continue;
  if(norm(outcome.name)===norm(match.home))raw.home=price;
  else if(norm(outcome.name)===norm(match.away))raw.away=price;
  else if(String(outcome.name||"").toLowerCase()==="draw")raw.draw=price;
 }
 const keys=["home","draw","away"];
 if(!keys.every(k=>raw[k]>1))return null;
 const inv=keys.reduce((sum,k)=>sum+1/raw[k],0),fair={};
 keys.forEach(k=>fair[k]=(1/raw[k])/inv*100);
 return {raw,fair};
}
function totalsMarket(book){
 const market=book.markets&&book.markets.totals;if(!market)return null;
 const raw={};
 for(const outcome of market.outcomes||[]){
  const price=Number(outcome.price);
  if(!Number.isFinite(price)||price<=1||Math.abs(Number(outcome.point)-2.5)>.001)continue;
  const key=String(outcome.name||"").toLowerCase();
  if(key==="over")raw.over=price;if(key==="under")raw.under=price;
 }
 if(!(raw.over>1&&raw.under>1))return null;
 const inv=1/raw.over+1/raw.under;
 return {raw,fair:{over:(1/raw.over)/inv*100,under:(1/raw.under)/inv*100}};
}
function oddsSummary(match){
 const books=match&&match.odds&&Array.isArray(match.odds.bookmakers)?match.odds.bookmakers:[];
 if(!books.length)return null;
 const hKeys=["home","draw","away"],tKeys=["over","under"];
 const betclicBooks=books.map((book,index)=>({book,index,priority:betclicBookPriority(book),updated:Date.parse(book.lastUpdate||"")||0}))
  .filter(x=>Number.isFinite(x.priority))
  .sort((a,b)=>a.priority-b.priority||b.updated-a.updated||a.index-b.index);
 let betclicH2H=null,betclicTotals=null;
 for(const entry of betclicBooks){
  if(!betclicH2H){
   const market=h2hMarket(entry.book,match);
   if(market)betclicH2H={...market,bookmaker:entry.book.title||entry.book.key||"Betclic"};
  }
  if(!betclicTotals){
   const market=totalsMarket(entry.book);
   if(market)betclicTotals={...market,bookmaker:entry.book.title||entry.book.key||"Betclic"};
  }
  if(betclicH2H&&betclicTotals)break;
 }
 const marketH=Object.fromEntries(hKeys.map(k=>[k,[]])),marketT=Object.fromEntries(tKeys.map(k=>[k,[]]));
 const marketHfair=Object.fromEntries(hKeys.map(k=>[k,[]])),marketTfair=Object.fromEntries(tKeys.map(k=>[k,[]]));
 for(const book of books){
  if(Number.isFinite(betclicBookPriority(book)))continue;
  const hMarket=book.markets&&book.markets.h2h;
  if(hMarket){
   const raw={};
   for(const outcome of hMarket.outcomes||[]){
    const price=Number(outcome.price);if(!Number.isFinite(price)||price<=1)continue;
    if(norm(outcome.name)===norm(match.home))raw.home=price;
    else if(norm(outcome.name)===norm(match.away))raw.away=price;
    else if(String(outcome.name||"").toLowerCase()==="draw")raw.draw=price;
   }
   for(const key of hKeys)if(raw[key]>1)marketH[key].push(raw[key]);
   if(hKeys.every(k=>raw[k]>1)){
    const inv=hKeys.reduce((sum,k)=>sum+1/raw[k],0);
    hKeys.forEach(k=>marketHfair[k].push((1/raw[k])/inv*100));
   }
  }
  const tMarket=book.markets&&book.markets.totals;
  if(tMarket){
   const raw={};
   for(const outcome of tMarket.outcomes||[]){
    const price=Number(outcome.price);
    if(!Number.isFinite(price)||price<=1||Math.abs(Number(outcome.point)-2.5)>.001)continue;
    const key=String(outcome.name||"").toLowerCase();
    if(key==="over")raw.over=price;if(key==="under")raw.under=price;
   }
   for(const key of tKeys)if(raw[key]>1)marketT[key].push(raw[key]);
   if(tKeys.every(k=>raw[k]>1)){
    const inv=tKeys.reduce((sum,k)=>sum+1/raw[k],0);
    tKeys.forEach(k=>marketTfair[k].push((1/raw[k])/inv*100));
   }
  }
 }
 const h2h=hKeys.map((key,i)=>{
  const primary=betclicH2H&&betclicH2H.raw[key]>1;
  const price=primary?betclicH2H.raw[key]:average(marketH[key]);
  return {
   key,label:i===0?match.home:i===1?"Empate":match.away,
   price:price>1?price:0,
   bookmaker:primary?betclicH2H.bookmaker:(price>1?"Média do mercado":""),
   priceSource:primary?"Betclic":(price>1?"market-average":null),
   fair:betclicH2H?betclicH2H.fair[key]:average(marketHfair[key])
  };
 });
 const totals=tKeys.map((key,i)=>{
  const primary=betclicTotals&&betclicTotals.raw[key]>1;
  const price=primary?betclicTotals.raw[key]:average(marketT[key]);
  return {
   key,label:i===0?"Mais de 2,5":"Menos de 2,5",
   price:price>1?price:0,
   bookmaker:primary?betclicTotals.bookmaker:(price>1?"Média do mercado":""),
   priceSource:primary?"Betclic":(price>1?"market-average":null),
   fair:betclicTotals?betclicTotals.fair[key]:average(marketTfair[key])
  };
 }).filter(x=>x.price>1);
 return {source:match.odds.source||"The Odds API",updatedAt:match.odds.updatedAt,bookmakers:books.length,
  h2h:h2h.some(x=>x.price>1)?h2h:[],totals};
}
function quoteForPick(match,pick){
 const summary=oddsSummary(match);if(!summary)return null;
 let quote=null;
 if(pick.market==="Resultado"){
  if(pick.label==="Empate")quote=summary.h2h.find(x=>x.key==="draw");
  else if(pick.label==="Vitória de "+match.home)quote=summary.h2h.find(x=>x.key==="home");
  else if(pick.label==="Vitória de "+match.away)quote=summary.h2h.find(x=>x.key==="away");
 }else if(pick.market==="Golos"){
  quote=summary.totals.find(x=>x.key===(pick.label.startsWith("Mais")?"over":"under"));
 }
 if(!quote||!(quote.price>1))return null;
 const ev=(Number(pick.prob)/100*quote.price-1)*100;
 return {...quote,ev};
}
function historicalFrequency(match,pick){
 const home=historyVenue(match,match.home,"home"),away=historyVenue(match,match.away,"away");
 const make=(successes,total,description)=>{
  if(!finite(successes)||!finite(total)||total<HISTORY_MIN_MATCHES||successes<0||successes>total)return null;
  const pct=successes/total*100;
  return {successes,total,percentage:pct,text:description+": "+successes+"/"+total+" jogos ("+pct.toFixed(1)+"%)."};
 };
 if(pick.market==="Golos casa · 1+"&&home)
  return make(home.scoredAtLeastOneMatches,home.matches,"Histórico casa · marcou +0.5 golos");
 if(pick.market==="Golos fora · 1+"&&away)
  return make(away.scoredAtLeastOneMatches,away.matches,"Histórico fora · marcou +0.5 golos");
 if(pick.market==="Dupla hipótese"){
  if(pick.label===match.home+" ou empate"&&home)
   return make(home.wonOrDrewMatches,home.matches,"Histórico 1X da equipa da casa");
  if(pick.label==="Empate ou "+match.away&&away)
   return make(away.wonOrDrewMatches,away.matches,"Histórico X2 da equipa visitante");
 }
 if(pick.market==="Golos totais · O1.5"&&home&&away){
  const homeN=home.matches,awayN=away.matches;
  if(finite(homeN)&&finite(awayN)&&homeN>=HISTORY_MIN_MATCHES&&awayN>=HISTORY_MIN_MATCHES){
   const total=homeN+awayN;
   if(finite(home.over15Matches)&&finite(away.over15Matches)){
    const successes=home.over15Matches+away.over15Matches;
    return make(successes,total,"Histórico Mais de 1,5 · amostra combinada casa/fora");
   }
  }
 }
 return null;
}
function top3(match,p,remember=true){
 if(!match)return [];
 if(match.live)return liveTop2(match)||[];
 if(!p||!Array.isArray(p.probs)||p.probs.length!==3)return [];
 const raw=p.probs.map(Number);if(raw.some(v=>!Number.isFinite(v)||v<0))return [];const baseSum=raw.reduce((x,y)=>x+y,0);if(!(baseSum>0))return [];const base=raw.map(v=>v/baseSum*100);
 if(remember){g.__FutLabTop3Records=g.__FutLabTop3Records||{};g.__FutLabTop3Records[norm(match.home)+"|"+norm(match.away)]={match,p};}
 const model=statsModel(match,p),probs=model?model.probs:base;
 let lh=model?model.lh:Number(p.lh||0),la=model?model.la:Number(p.la||0);
 let contextNotes=model?model.contextNotes:[];
 if(!model){
  const adjusted=applyModelContext(match,lh,la);lh=adjusted.lh;la=adjusted.la;contextNotes=adjusted.notes;
  // Fallback: mantém as probabilidades 1X2 base, mas ajusta as lambdas de golos pelo descanso real.
  const fallbackHome=getTeam(match.home),fallbackAway=getTeam(match.away);
  const calendarHome=restDaysFromCalendar(match,match.home),calendarAway=restDaysFromCalendar(match,match.away);
  const restHome=calendarHome!==null?calendarHome:daysBetween(match.date,fallbackHome&&fallbackHome.lastPlayed);
  const restAway=calendarAway!==null?calendarAway:daysBetween(match.date,fallbackAway&&fallbackAway.lastPlayed);
  const fatigueHome=fatigueFactor(restHome),fatigueAway=fatigueFactor(restAway);
  if(finite(lh)&&lh>0&&fatigueHome>0)lh=clamp(lh*(1-fatigueHome),.15,4.2);
  if(finite(la)&&la>0&&fatigueAway>0)la=clamp(la*(1-fatigueAway),.15,4.2);
  if(fatigueHome>0||fatigueAway>0)contextNotes.push("Fadiga: ajuste limitado de "+(fatigueHome*100).toFixed(1)+"% casa e "+(fatigueAway*100).toFixed(1)+"% fora.");
 }
 const home=match.home,away=match.away,h=model?.h||getTeam(home),a=model?.a||getTeam(away);
 const context=model?"PitchAPI foi incorporada com ponderação limitada ("+Math.round(model.weight*100)+"%); ":"";
 const restText=(label,value)=>finite(value)?label+" descanso observado: "+value.toFixed(1)+" dias":"descanso indisponível";
 const strengthText=model?" Elo (força relativa na liga): "+model.eloDiff.toFixed(0)+" pontos. "+restText(home,model.restHome)+"; "+restText(away,model.restAway)+".":"";
 const formContext="Forma recente — "+home+": "+evidence(h)+"; "+away+": "+evidence(a)+"."+strengthText;
 const candidates=[],add=(market,label,prob,reason)=>{if(Number.isFinite(prob))candidates.push({market,label,prob:clamp(prob,0,100),reason});};
 const pick=probs.indexOf(Math.max(...probs));
 add("Resultado",pick===0?"Vitória de "+home:pick===2?"Vitória de "+away:"Empate",probs[pick],
  "Resultado com maior probabilidade segundo o modelo.");
 const doubles=[
  {label:home+" ou empate",prob:probs[0]+probs[1],reason:"Cobre a vitória de "+home+" ou o empate."},
  {label:"Empate ou "+away,prob:probs[1]+probs[2],reason:"Cobre o empate ou a vitória de "+away+"."},
  {label:home+" ou "+away,prob:probs[0]+probs[2],reason:"Cobre qualquer vencedor; exclui apenas o empate."}
 ].sort((x,y)=>y.prob-x.prob);
 add("Dupla hipótese",doubles[0].label,doubles[0].prob,doubles[0].reason);
 if(Number.isFinite(lh)&&Number.isFinite(la)&&lh>=0&&la>=0){
  const totalLambda=lh+la;
  const over15=(1-Math.exp(-totalLambda)*(1+totalLambda))*100;
  add("Golos totais · O1.5","Mais de 1,5 golos",over15,
   "Probabilidade Poisson de pelo menos dois golos no jogo.");
 }
 const over=model?model.over:(Number(p.over25)||0),yes=model?model.btts:(Number(p.btts)||0);
 if(Number.isFinite(over)){
  const pct=over*100,total=lh+la;
  add("Golos",pct>=50?"Mais de 2,5 golos":"Menos de 2,5 golos",Math.max(pct,100-pct),
   "Estimativa do total de golos do jogo.");
 }
 if(Number.isFinite(yes)){
  const pct=yes*100;
  add("Ambas marcam",pct>=50?"Ambas marcam":"Não marcam ambas",Math.max(pct,100-pct),
   "Probabilidade estimada de ambas as equipas marcarem.");
 }
 // Mercados de golos por equipa: 1+ golo no jogo, 2+ golos e golo na 1.ª parte.
 // A estimativa da 1.ª parte usa uma repartição temporal média (44% dos golos esperados);
 // quando houver métricas específicas por período, estas devem substituir esta aproximação.
 if(Number.isFinite(lh)&&lh>0){
  const homeOne=(1-Math.exp(-lh))*100;
  const homeTwo=(1-Math.exp(-lh)*(1+lh))*100;
  const firstLambda=model?model.firstHalfLH:lh*.44;
  const homeFirst=(1-Math.exp(-firstLambda))*100;
  add("Golos casa · 1+",home+" marca pelo menos 1 golo",homeOne,
   "Probabilidade estimada de "+home+" marcar pelo menos um golo.");
  add("Golos casa · 2+",home+" marca 2 ou mais golos",homeTwo,
   "Probabilidade estimada de "+home+" marcar dois ou mais golos.");
  add("Golo casa 1.ª parte",home+" marca na 1.ª parte",homeFirst,
   "Probabilidade estimada de "+home+" marcar antes do intervalo.");
 }
 if(Number.isFinite(la)&&la>0){
  const awayOne=(1-Math.exp(-la))*100;
  const awayTwo=(1-Math.exp(-la)*(1+la))*100;
  const firstLambda=model?model.firstHalfLA:la*.44;
  const awayFirst=(1-Math.exp(-firstLambda))*100;
  add("Golos fora · 1+",away+" marca pelo menos 1 golo",awayOne,
   "Probabilidade estimada de "+away+" marcar pelo menos um golo.");
  add("Golos fora · 2+",away+" marca 2 ou mais golos",awayTwo,
   "Probabilidade estimada de "+away+" marcar dois ou mais golos.");
  add("Golo fora 1.ª parte",away+" marca na 1.ª parte",awayFirst,
   "Probabilidade estimada de "+away+" marcar antes do intervalo.");
 }
 const seen=new Set();
 return candidates.sort((x,y)=>y.prob-x.prob).filter(x=>{if(seen.has(x.market))return false;seen.add(x.market);return true;})
  .slice(0,3).map((x,i)=>{
   const item={...x,rank:i+1,prob:Math.round(x.prob*10)/10};
   const historical=historicalFrequency(match,item);
   if(historical){item.historical=historical;item.reason+=" Histórico observado: "+historical.text;}
   if(contextNotes.length)item.reason+=" "+contextNotes.join(" ");
   item.quote=quoteForPick(match,item);return item;
  });
}
g.FutLabTop3=top3;
g.FutLabOddsForMatch=oddsSummary;
g.FutLabOddsForPick=quoteForPick;
g.FutLabRefreshTop3=function(){
 const records=g.__FutLabTop3Records||{};
 document.querySelectorAll(".card.match").forEach(card=>{
  const names=[...card.querySelectorAll(".team-line")].map(el=>{const spans=[...el.querySelectorAll("span")];const name=spans.find(s=>!s.classList.contains("badge"))||spans[spans.length-1];return name?.textContent?.trim()||"";});
  if(names.length<2)return;
  const rec=records[norm(names[0])+"|"+norm(names[1])];
  const list=card.querySelector(".top3-list");
  if(!rec||!list)return;
  const picks=top3(rec.match,rec.p,false);
  list.replaceChildren(...picks.map(item=>{
   const li=document.createElement("li"),row=document.createElement("div"),rank=document.createElement("span"),label=document.createElement("strong"),prob=document.createElement("b"),reason=document.createElement("p");
   row.className="top3-pick";rank.className="top3-rank";rank.textContent=String(item.rank);
   label.textContent=item.label;prob.textContent=item.prob.toFixed(1)+"%";row.append(rank,label,prob);
   reason.textContent=item.reason;li.append(row,reason);if(item.quote){const quote=document.createElement("p");quote.className="top3-quote";quote.textContent="Odd "+item.quote.price.toFixed(2)+" · EV "+(item.quote.ev>=0?"+":"")+item.quote.ev.toFixed(1)+"% · "+item.quote.bookmaker;li.append(quote)}return li;
  }));
 });
};
})(window);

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
 window.FutLabPitchDataPromise=fetch("pitchapi-app.json",{cache:"no-store"})
  .then(r=>r.ok?r.json():null).then(data=>{
   if(!data||!data.teams)return null;
   const byName={};
   Object.values(data.teams).forEach(t=>{if(t.name)byName[norm(t.name)]=t;});
   window.FutLabTeamStats=byName;
   if(window.FutLabRefreshTop3)window.FutLabRefreshTop3();
   return data;
  }).catch(()=>null);
})();
(function(){
 window.FutLabModelContextPromise=fetch("model-context.json",{cache:"no-store"})
  .then(r=>r.ok?r.json():null).then(context=>{
   if(!context||!context.teams||!context.weather)return null;
   window.FutLabModelContext=context;
   if(window.FutLabRefreshTop3)window.FutLabRefreshTop3();
   return context;
  }).catch(()=>null);
})();
(function(){
 window.FutLabCalendarDataPromise=fetch("data.json",{cache:"no-store"})
  .then(r=>r.ok?r.json():null).then(data=>{
   if(!data||!Array.isArray(data.matches))return null;
   const apiHistory=Array.isArray(data.apiFootballRecentFixtures)?data.apiFootballRecentFixtures:[];
   window.FutLabCalendarMatches=[...data.matches,...apiHistory];
   if(window.FutLabRefreshTop3)window.FutLabRefreshTop3();
   return window.FutLabCalendarMatches;
  }).catch(()=>null);
})();

(function(){
 if(typeof document==="undefined")return;
 const style=document.createElement("style");style.id="futlab-odds-ui-style";style.textContent=".match-odds{margin-top:8px;padding:9px 10px;border:1px solid #dce3ee;border-radius:10px;background:#f7f9fc}.match-odds-title{font-size:.76rem;font-weight:800;margin:0 0 6px;color:#294c7b}.match-odds-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}.match-odds-item{min-width:0;padding:6px 5px;background:#eaf0f8;border-radius:8px;text-align:center}.match-odds-item span{display:block;font-size:.68rem;color:#64748b;overflow-wrap:anywhere}.match-odds-item b{display:block;font-size:.88rem;color:#2457a6}.match-odds-item small{display:block;font-size:.62rem;color:#64748b}.top3-quote{font-size:.7rem!important;color:#285d42!important;margin:5px 0 0!important}.match-odds-note{font-size:.66rem;color:#66758b;margin:7px 0 0}@media(prefers-color-scheme:dark){.match-odds{background:#1b2635;border-color:#34445a}.match-odds-title{color:#b7d3ff}.match-odds-item{background:#243247}.match-odds-item b{color:#b7d3ff}.match-odds-item span,.match-odds-item small,.match-odds-note{color:#a6b5c8}}";document.head.append(style);
})();
