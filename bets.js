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
 for(let i=1;i<=9;i++)out[i]=out[i-1]*lambda/i;
 const sum=out.reduce((a,b)=>a+b,0);
 return out.map(v=>v/sum);
}
function getTeam(name){
 const all=g.FutLabTeamStats||{};
 return all[norm(name)]||Object.values(all).find(t=>norm(t.name)===norm(name))||null;
}
function daysBetween(dateA,dateB){
 const a=Date.parse(dateA),b=Date.parse(dateB);
 return Number.isFinite(a)&&Number.isFinite(b)?Math.max(0,(a-b)/86400000):null;
}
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
 // Descanso muito desigual tem impacto pequeno e limitado; não substitui informação de minutos.
 const restHome=daysBetween(match.date,h.lastPlayed),restAway=daysBetween(match.date,a.lastPlayed);
 if(finite(restHome)&&finite(restAway)){
  const restShift=clamp((restHome-restAway)*.006,-.018,.018);
  rawH=clamp(rawH*(1+restShift),.15,4.2);
  rawA=clamp(rawA*(1-restShift),.15,4.2);
 }
 if(finite(h.formPointsWeighted)&&finite(a.formPointsWeighted)){
  const formShift=clamp((h.formPointsWeighted-a.formPointsWeighted)*.006,-.018,.018);
  rawH=clamp(rawH*(1+formShift),.15,4.2);
  rawA=clamp(rawA*(1-formShift),.15,4.2);
 }
 const sample=Math.min(h.xgMatches||0,a.xgMatches||0);
 const venueFactor=(hVenue&&aVenue)?1:.78;
 const weight=clamp(.28*Math.min(sample/8,1)*venueFactor,.08,.28);
 const lh=clamp(Number(p.lh||rawH)*(1-weight)+rawH*weight,.15,4.2);
 const la=clamp(Number(p.la||rawA)*(1-weight)+rawA*weight,.15,4.2);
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
  eloDiff,restHome,restAway};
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
function top3(match,p,remember=true){
 if(!match)return [];
 if(match.live)return liveTop2(match)||[];
 if(!p||!Array.isArray(p.probs)||p.probs.length!==3)return [];
 const raw=p.probs.map(Number);if(raw.some(v=>!Number.isFinite(v)||v<0))return [];const baseSum=raw.reduce((x,y)=>x+y,0);if(!(baseSum>0))return [];const base=raw.map(v=>v/baseSum*100);
 if(remember){g.__FutLabTop3Records=g.__FutLabTop3Records||{};g.__FutLabTop3Records[norm(match.home)+"|"+norm(match.away)]={match,p};}
 const model=statsModel(match,p),probs=model?model.probs:base;
 const lh=model?model.lh:Number(p.lh||0),la=model?model.la:Number(p.la||0);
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
  .slice(0,3).map((x,i)=>({...x,rank:i+1,prob:Math.round(x.prob*10)/10}));
}
g.FutLabTop3=top3;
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
   reason.textContent=item.reason;li.append(row,reason);return li;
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
