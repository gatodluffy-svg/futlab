(() => {
"use strict";
const ID="futlab-match-center", ACTIVE=["1H","2H","ET","LIVE","P"], FINISHED=["FT","AET","PEN"];
let match=null,lastFetch=0,loading=false;
const pad=n=>String(n).padStart(2,"0");
const el=(tag,cls,txt)=>{const x=document.createElement(tag);if(cls)x.className=cls;if(txt!=null)x.textContent=String(txt);return x;};
function routeId(){const h=decodeURIComponent((location.hash||"").replace(/^#/,""));const m=h.match(/^\/jogo\/([^/?#]+)/);return m?m[1]:null;}
function styles(){if(document.getElementById(ID+"-css"))return;const s=el("style");s.id=ID+"-css";s.textContent=".mc-wrap{display:grid;gap:12px;margin:14px 0 22px}.mc-card{background:var(--card,#fff);border:1px solid var(--line,#dce3ef);border-radius:18px;padding:14px;min-width:0}.mc-score{display:flex;align-items:center;justify-content:center;gap:12px;flex-wrap:wrap}.mc-live{font-size:.76rem;font-weight:800;letter-spacing:.04em;color:#c83c48;background:#c83c4812;border-radius:20px;padding:5px 10px}.mc-break{color:#a46b13;background:#f2a43a18}.mc-final{color:var(--muted);background:var(--card2)}.mc-clock{font-size:1.55rem;font-weight:850;font-variant-numeric:tabular-nums}.mc-scoreline{font-size:1.75rem;font-weight:850}.mc-teams{display:grid;grid-template-columns:1fr auto 1fr;gap:8px;align-items:center;margin-top:8px}.mc-team{text-align:center;font-weight:700;overflow-wrap:anywhere}.mc-meta,.mc-note{font-size:.72rem;color:var(--muted);text-align:center;margin:8px 0 0}.mc-events{display:grid;gap:6px}.mc-event{display:grid;grid-template-columns:48px 24px minmax(0,1fr);gap:8px;align-items:start;padding:7px 8px;border-bottom:1px solid var(--line);border-left:3px solid var(--mc-team-color,var(--line));border-radius:5px}.mc-event.away{border-left:0;border-right:3px solid var(--mc-team-color,var(--line));text-align:right}.mc-event-team-tag{display:inline-flex;align-items:center;gap:5px;width:max-content;max-width:100%;margin-top:4px;padding:2px 7px;border-radius:20px;background:var(--mc-team-color,#64748b);color:var(--mc-team-ink,#fff);font-size:.66rem;font-weight:800;line-height:1.35}.mc-event.away .mc-event-team-tag{margin-left:auto}.mc-event-time{font-size:.82rem;font-weight:750}.mc-event-icon{text-align:center}.mc-event-title{font-size:.88rem;font-weight:650}.mc-event-sub,.mc-muted{font-size:.76rem;color:var(--muted);margin-top:2px}.mc-pitch-scroll{overflow-x:auto;padding-bottom:5px}.mc-pitch{position:relative;min-width:690px;height:420px;overflow:hidden;border-radius:13px;border:2px solid #d5e5d7;background:repeating-linear-gradient(90deg,#17653c 0,#17653c 12.5%,#1b7043 12.5%,#1b7043 25%)}.mc-pitch:before{content:'';position:absolute;left:50%;top:0;bottom:0;border-left:1px solid #ffffff80}.mc-pitch:after{content:'';position:absolute;width:118px;height:118px;border:1px solid #ffffff80;border-radius:50%;left:calc(50% - 59px);top:calc(50% - 59px)}.mc-box{position:absolute;top:24%;height:52%;width:11%;border:1px solid #ffffff80}.mc-box.home{left:0;border-left:0}.mc-box.away{right:0;border-right:0}.mc-player{position:absolute;transform:translate(-50%,-50%);width:74px;text-align:center;z-index:2;display:flex;flex-direction:column;align-items:center;gap:2px}.mc-shirt{width:29px;height:31px;position:relative}.mc-shirt svg{width:100%;height:100%}.mc-number{position:absolute;top:9px;left:0;right:0;text-align:center;font-size:10px;font-weight:850;color:white;text-shadow:0 1px 2px #000}.mc-player-name{font-size:10px;line-height:1.12;font-weight:650;max-width:74px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;color:white;background:#001b10b5;border-radius:4px;padding:2px 3px}.mc-rating{font-size:10px;font-weight:850;border-radius:5px;padding:3px 4px;color:#162118;background:#a6e2a2}.mc-rating.mid{background:#ffcf61}.mc-rating.low{background:#e66c5f;color:white}.mc-formations,.mc-bench{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:10px}.mc-formation{text-align:center;font-size:.82rem;font-weight:750}.mc-bench{margin:10px 0 0}.mc-bench h4{font-size:.78rem;margin:0 0 5px}.mc-bench p{font-size:.76rem;color:var(--muted);margin:3px 0}.mc-stats{display:grid;grid-template-columns:1fr 1fr;gap:7px}.mc-stat{background:var(--card2);border-radius:10px;padding:9px}.mc-stat b{display:block;font-size:1rem}.mc-stat span{font-size:.72rem;color:var(--muted)}.mc-value-grid{display:grid;gap:8px}.mc-value-row{display:grid;grid-template-columns:minmax(0,1.35fr) repeat(4,minmax(54px,.7fr));gap:7px;align-items:center;padding:8px 0;border-bottom:1px solid var(--line);font-size:.77rem}.mc-value-row:last-child{border-bottom:0}.mc-value-row strong{font-size:.78rem}.mc-value-head{font-size:.68rem;color:var(--muted);font-weight:700}.mc-value-positive{color:#16834f;font-weight:800}.mc-value-neutral{color:var(--muted);font-weight:700}.mc-absence-list{display:grid;gap:7px}.mc-absence-item{padding:9px 10px;border:1px solid var(--line);border-radius:10px;background:var(--card2)}.mc-absence-item strong{display:block;font-size:.86rem}.mc-absence-meta{font-size:.72rem;color:var(--muted);margin-top:3px}.mc-value-note{font-size:.75rem;color:var(--muted);line-height:1.45;margin:8px 0 0}.mc-value-form{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:10px 0}.mc-value-form .mc-stat{font-size:.78rem}.mc-value-status{font-size:.76rem;padding:8px 10px;background:var(--card2);border-radius:10px;margin:9px 0}@media(max-width:520px){.mc-card{padding:12px}.mc-bench{grid-template-columns:1fr}.mc-scoreline{font-size:1.5rem}.mc-value-grid{overflow-x:auto;max-width:100%;-webkit-overflow-scrolling:touch}.mc-value-row{min-width:490px}.mc-value-row span:last-child{white-space:nowrap}}";document.head.append(s);}
function state(live,now,matchStatus,kickoff){const calendarStatus=String(matchStatus||"").toUpperCase(),st=String(live?.status||"").toUpperCase(),u=Date.parse(live?.updatedAt||""),age=Number.isFinite(u)?now-u:Infinity,kickoffAt=Date.parse(kickoff||""),oldKickoff=Number.isFinite(kickoffAt)&&now-kickoffAt>=150*60*1000,feedStale=!live||!Number.isFinite(u)||age>45*60*1000,protectedStatus=["SUSP","INT","PST","CANC","ABD"].includes(st)||["SUSPENDED","CANCELLED","CANCELED","POSTPONED","ABANDONED"].includes(calendarStatus);if(["FINISHED","AWARDED"].includes(calendarStatus)||["FT","AET","PEN"].includes(st))return{label:"Final",mode:"final",clock:"Final",autoFinal:false};if(oldKickoff&&feedStale&&!protectedStatus)return{label:"Final",mode:"final",clock:"Final",autoFinal:true};if(["TIMED","SCHEDULED","NS","NOT_STARTED"].includes(calendarStatus))return{label:"Pré-jogo",mode:"final",clock:"À espera do início"};if(!live)return{label:"Sem dados em direto",mode:"final",clock:"—"};const m=Number(live.elapsed),x=live.extra==null?null:Number(live.extra);if(st==="HT")return{label:"Intervalo",mode:"break",clock:"Intervalo"};if(st==="BT")return{label:"Intervalo · prolongamento",mode:"break",clock:"Intervalo"};if(FINISHED.includes(st))return{label:"Final",mode:"final",clock:"Final"};if(st==="P")return{label:"Penáltis",mode:"live",clock:"Penáltis"};if(["SUSP","INT"].includes(st))return{label:st==="SUSP"?"Suspenso":"Interrompido",mode:"break",clock:st==="SUSP"?"Suspenso":"Interrompido"};if(!ACTIVE.includes(st)||!Number.isFinite(m))return{label:"Estado por confirmar",mode:"final",clock:"Sem relógio confirmado"};if(age< -60000||age>25*60*1000)return{label:"Último registo · feed atrasado",mode:"break",clock:m+"′ · sem atualização recente"};if(x!==null&&x>0)return{label:"EM DIRETO",mode:"live",clock:m+"+"+x};let seconds=Math.max(0,Math.floor((now-u)/1000)),total=m*60+seconds,limit=st==="1H"?45*60:st==="2H"?90*60:st==="ET"?120*60:Infinity,waiting=total>=limit;if(Number.isFinite(limit))total=Math.min(total,limit);return{label:waiting?"EM DIRETO · a aguardar estado":"EM DIRETO",mode:"live",clock:Math.floor(total/60)+":"+pad(total%60)};}
function eventMinute(e){return e.minute==null?"—":String(e.minute)+(e.extra>0?"+"+e.extra:"")+"′";}
function eventTeamSide(match,name){if(!match||!name)return null;if(teamIs(name,match.home))return "home";if(teamIs(name,match.away))return "away";return null;}
function eventTeamColor(match,name,side){
 const lineups=match?(match.lineups||((match.live||{}).lineups)||[]):[];
 const lineup=lineups.find(x=>x.side===side),colors=lineup&&lineup.colors||{},player=colors.player||{};
 let raw=player.primary||colors.primary||"";
 raw=String(raw).replace(/^#/,"");
 if(/^[0-9a-f]{6}$/i.test(raw))return raw;
 const fallback=[
  ["CS Maritimo","006B3F"],["Sporting Clube de Braga","E30613"],["Sporting de Braga","E30613"],
  ["Gil Vicente","D71920"],["Arouca","F5C400"],["FC Porto","0050A4"],
  ["CD Nacional","171717"],["Sporting Clube de Portugal","00843D"],
  ["Sport Lisboa e Benfica","D71920"],["Estrela da Amadora","203C82"],
  ["Vitoria SC","111827"],["Santa Clara","D71920"],
 ];
 const found=fallback.find(([team])=>teamIs(name,team));
 return found?found[1]:"64748B";
}
function events(parent,items,match){if(!items||!items.length){parent.append(el("p","mc-muted","Ainda não há eventos registados pela fonte."));return;}[...items].sort((a,b)=>(a.minute||0)-(b.minute||0)||(a.extra||0)-(b.extra||0)).forEach(e=>{
 let type=String(e.type||"").toLowerCase(),detail=String(e.detail||""),detailLower=detail.toLowerCase(),icon="•",title=detail||e.type||"Evento",sub="";
 if(type==="goal"){icon="⚽";title="Golo de "+(e.player||"jogador não identificado");if(e.assist)sub="Assistência: "+e.assist;if(detailLower.includes("own"))sub="Autogolo"+(sub?" · "+sub:"");if(detailLower.includes("penalty"))sub="Grande penalidade"+(sub?" · "+sub:"");}
 else if(type==="card"){const red=detailLower.includes("red");icon=red?"🟥":"🟨";const translated=detailLower.includes("second yellow")?"Segundo Cartão Amarelo":red?"Cartão Vermelho":"Cartão Amarelo";title=translated+(e.player?" · "+e.player:"");}
 else if(type==="subst"||type.includes("sub")){icon="🔁";title="Entra "+(e.player||"jogador");if(e.assist)sub="Sai "+e.assist;}
 else{title=(detail||e.type||"Evento")+(e.player?" · "+e.player:"");sub=e.assist||"";}
 const side=eventTeamSide(match,e.team),color=eventTeamColor(match,e.team,side),row=el("div","mc-event"+(side==="away"?" away":""));row.style.setProperty("--mc-team-color","#"+color);row.style.setProperty("--mc-team-ink",["F5C400","FFCC00","FACC15"].includes(color.toUpperCase())?"#172033":"#FFFFFF");
 row.append(el("span","mc-event-time",eventMinute(e)),el("span","mc-event-icon",icon));
 const body=el("div");body.append(el("div","mc-event-title",title));if(sub)body.append(el("div","mc-event-sub",sub));
 if(e.team){const tag=el("span","mc-event-team-tag",e.team);body.append(tag);}
 row.append(body);parent.append(row);
 });}
function shirt(color,numberColor,number){const w=el("span","mc-shirt"),svg=document.createElementNS("http://www.w3.org/2000/svg","svg"),p=document.createElementNS("http://www.w3.org/2000/svg","path");svg.setAttribute("viewBox","0 0 40 42");p.setAttribute("d","M11 4 L16 1 Q20 6 24 1 L29 4 L39 11 L34 19 L29 16 L29 40 L11 40 L11 16 L6 19 L1 11 Z");p.setAttribute("fill",/^[0-9a-f]{6}$/i.test(color||"")?"#"+color:"#d52d39");p.setAttribute("stroke","#ffffffaa");p.setAttribute("stroke-width","1.2");svg.append(p);w.append(svg);const n=el("span","mc-number",number==null?"":number);if(/^[0-9a-f]{6}$/i.test(numberColor||""))n.style.color="#"+numberColor;w.append(n);return w;}
function pitch(parent,rows){if(!rows||!rows.length){parent.append(el("p","mc-muted","A fonte ainda não disponibilizou os onzes para este jogo ou competição."));return;}const home=rows.find(x=>x.side==="home"),away=rows.find(x=>x.side==="away"),heads=el("div","mc-formations");heads.append(el("div","mc-formation",home?home.team+" · "+(home.formation||"formação indisponível"):"Equipa da casa"),el("div","mc-formation",away?away.team+" · "+(away.formation||"formação indisponível"):"Equipa visitante"));parent.append(heads);const sc=el("div","mc-pitch-scroll"),field=el("div","mc-pitch");[["home",home],["away",away]].forEach(([side,team])=>{if(!team)return;const box=el("div","mc-box "+side);field.append(box);const players=team.startXI||[],rs=players.map(p=>Number(String(p.grid||"").split(":")[0])).filter(Number.isFinite),cs=players.map(p=>Number(String(p.grid||"").split(":")[1])).filter(Number.isFinite),maxR=Math.max(2,...rs),maxC=Math.max(2,...cs);players.forEach((p,i)=>{const g=String(p.grid||"").split(":").map(Number),r=Number.isFinite(g[0])&&g[0]>0?g[0]:(p.position==="G"?1:2+Math.floor(i/4)),c=Number.isFinite(g[1])&&g[1]>0?g[1]:i%4+1,x=side==="home"?5+(r-1)/Math.max(1,maxR-1)*40:95-(r-1)/Math.max(1,maxR-1)*40,y=5+(c-1)/Math.max(1,maxC-1)*90,item=el("div","mc-player");item.style.left=x+"%";item.style.top=y+"%";const colors=team.colors||{},sc=p.position==="G"?(colors.goalkeeper||{}):(colors.player||{});item.append(shirt(sc.primary||(side==="home"?"c92d3b":"2864c8"),sc.number,p.number),el("span","mc-player-name",p.name||"Jogador"));if(p.rating!=null&&Number.isFinite(Number(p.rating))){const grade=Number(p.rating);item.append(el("span","mc-rating "+(grade<6?"low":grade<7?"mid":""),grade.toFixed(1)));}field.append(item);});});sc.append(field);parent.append(sc);const bench=el("div","mc-bench");[home,away].filter(Boolean).forEach(team=>{const col=el("div");col.append(el("h4","", "Suplentes · "+team.team));const subs=team.substitutes||[];if(!subs.length)col.append(el("p","","Sem dados de suplentes."));else subs.forEach(p=>col.append(el("p","",(p.number==null?"":p.number+" · ")+p.name+(p.rating==null?"":" · "+Number(p.rating).toFixed(1)))));if(team.coach)col.append(el("p","","Treinador: "+team.coach));bench.append(col);});parent.append(bench);parent.append(el("p","mc-note","As notas só aparecem quando a API recebe dados individuais. As formações dependem da cobertura da competição."));}

function teamKey(value){let key=String(value||"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").toLowerCase().replace(/\b(?:football club|soccer club|fc|afc|cf|sc|ac|cd|cs|cp|club|clube|de|da|do|the)\b/g," ").replace(/[^a-z0-9]+/g," ").trim().replace(/\s+/g," ");const aliases={"sporting portugal":"sporting","sporting":"sporting","sporting braga":"braga","santa clara":"santa clara","estrela amadora":"estrela amadora","manchester united":"manchester united","atletico madrid":"atletico madrid","inter milan":"inter"};return aliases[key]||key;}
function teamIs(a,b){const x=teamKey(a),y=teamKey(b);return !!x&&!!y&&(x===y||(x.length>4&&y.length>4&&(x.includes(y)||y.includes(x))));}
function finishedMatch(row){return ["FINISHED","AWARDED"].includes(String(row.status||"").toUpperCase())||["FT","AET","PEN"].includes(String((row.live||{}).status||"").toUpperCase());}
function teamForm(data,match,name,venue){
 const cutoff=Date.parse(match.date),all=(data.matches||[]).filter(row=>{
  if(String(row.id)===String(match.id)||row.league!==match.league||!finishedMatch(row))return false;
  const stamp=Date.parse(row.date);if(!Number.isFinite(stamp)||stamp>=cutoff)return false;
  return teamIs(row.home,name)||teamIs(row.away,name);
 }).sort((a,b)=>Date.parse(b.date)-Date.parse(a.date));
 const venueRows=all.filter(row=>venue==="home"?teamIs(row.home,name):teamIs(row.away,name));
 const source=venueRows.length>=3?venueRows:all;
 const history=source.slice(0,10);
 let gf=0,ga=0,sot=0,sotN=0;
 for(const row of history){
  const home=teamIs(row.home,name),forGoals=home?row.hg:row.ag,against=home?row.ag:row.hg;
  if(Number.isFinite(Number(forGoals)))gf+=Number(forGoals);
  if(Number.isFinite(Number(against)))ga+=Number(against);
  const stats=(row.live||{}).stats||[];
  const stat=stats.find(item=>teamIs(item.team,name));
  if(stat&&stat.shotsOnTarget!=null&&Number.isFinite(Number(stat.shotsOnTarget))){sot+=Number(stat.shotsOnTarget);sotN++;}
 }
 const n=history.length;
 return {n,gf:n?gf/n:null,ga:n?ga/n:null,sot:sotN?sot/sotN:null,sotN,venueMatches:venueRows.length,usingVenue:venueRows.length>=3};
}
function leagueGoalBaseline(data,match){
 const rows=(data.matches||[]).filter(row=>row.league===match.league&&finishedMatch(row)&&Date.parse(row.date)<Date.parse(match.date)&&Number.isFinite(Number(row.hg))&&Number.isFinite(Number(row.ag))).sort((a,b)=>Date.parse(b.date)-Date.parse(a.date)).slice(0,60);
 if(!rows.length)return {home:1.4,away:1.2};
 return {home:rows.reduce((s,x)=>s+Number(x.hg),0)/rows.length,away:rows.reduce((s,x)=>s+Number(x.ag),0)/rows.length};
}
function pois(lambda,max=10){const p=[Math.exp(-lambda)];for(let i=1;i<=max;i++)p[i]=p[i-1]*lambda/i;const sum=p.reduce((a,b)=>a+b,0);return p.map(x=>x/sum);}
function formModel(data,match){
 const h=teamForm(data,match,match.home,"home"),a=teamForm(data,match,match.away,"away"),base=leagueGoalBaseline(data,match);
 if(h.n<3||a.n<3||h.gf==null||a.gf==null)return {ready:false,h,a};
 let lh=.55*((h.gf+(a.ga??base.home))/2)+.45*base.home;
 let la=.55*((a.gf+(h.ga??base.away))/2)+.45*base.away;
 lh=Math.max(.15,Math.min(4.2,lh));la=Math.max(.15,Math.min(4.2,la));
 const context=data.modelContext||{},historyHome=context.teams&&context.teams[match.league+"|"+match.home]&&context.teams[match.league+"|"+match.home].home,historyAway=context.teams&&context.teams[match.league+"|"+match.away]&&context.teams[match.league+"|"+match.away].away,leagueContext=context.leagueAverages&&context.leagueAverages[match.league];
 if(historyHome&&historyAway&&leagueContext&&historyHome.shotsOnTargetForSamples>=3&&historyAway.shotsOnTargetForSamples>=3){
  const lhStats=leagueContext.home||{},laStats=leagueContext.away||{},hFor=historyHome.avgShotsOnTargetFor,aAgainst=historyAway.avgShotsOnTargetAgainst,aFor=historyAway.avgShotsOnTargetFor,hAgainst=historyHome.avgShotsOnTargetAgainst;
  if([hFor,aAgainst,aFor,hAgainst,lhStats.avgSotFor,lhStats.avgSotAgainst,laStats.avgSotFor,laStats.avgSotAgainst].every(v=>Number.isFinite(Number(v))&&Number(v)>0)){
   const weight=Math.min(historyHome.shotsOnTargetForSamples/5,historyAway.shotsOnTargetForSamples/5,1);
   const homeAdj=Math.max(-.02,Math.min(.02,((hFor/lhStats.avgSotFor+aAgainst/laStats.avgSotAgainst)/2-1)*.012*weight));
   const awayAdj=Math.max(-.02,Math.min(.02,((aFor/laStats.avgSotFor+hAgainst/lhStats.avgSotAgainst)/2-1)*.012*weight));
   lh=Math.max(.15,Math.min(4.2,lh*(1+homeAdj)));
   la=Math.max(.15,Math.min(4.2,la*(1+awayAdj)));
  }
 }
 const weather=context.weather&&context.weather[String(match.id)];
 if(weather&&weather.updatedAt&&Date.now()-Date.parse(weather.updatedAt)<48*36e5){
  const rain=Number(weather.precipitationMm)||0,rainChance=Number(weather.precipitationProbability)||0,wind=Number(weather.windSpeedKmh)||0;
  let penalty=0;if(rainChance>=70&&rain>=1.5)penalty+=.01;if(wind>=45)penalty+=.01;if([65,75,82,86,95,96,99].includes(Number(weather.weatherCode)))penalty+=.01;
  if(penalty){const factor=1-Math.min(penalty,.03);lh=Math.max(.15,lh*factor);la=Math.max(.15,la*factor);}
 }
 const ph=pois(lh),pa=pois(la);let home=0,draw=0,away=0,over=0;
 for(let i=0;i<ph.length;i++)for(let j=0;j<pa.length;j++){const v=ph[i]*pa[j];if(i>j)home+=v;else if(i===j)draw+=v;else away+=v;if(i+j>2)over+=v;}
 return {ready:true,h,a,lh,la,probs:{home,draw,away,over,under:1-over}};
}
function medianValue(values){const v=values.filter(Number.isFinite).sort((a,b)=>a-b);if(!v.length)return null;const m=Math.floor(v.length/2);return v.length%2?v[m]:(v[m-1]+v[m])/2;}
function bookmakerPriority(book){
 const key=String(book&&book.key||"").trim().toLowerCase(),title=String(book&&book.title||"").trim().toLowerCase();
 if(key==="betclic_pt")return 0;
 if(key==="betclic")return 1;
 if(key==="betclic_fr")return 2;
 return key.includes("betclic")||title.includes("betclic")?3:Infinity;
}
function averageOdds(values){const v=values.filter(Number.isFinite);return v.length?v.reduce((sum,value)=>sum+value,0)/v.length:null;}
function completeMarket(book,key,match){
 const market=book.markets&&book.markets[key];if(!market)return null;
 const raw={};
 for(const item of market.outcomes||[]){
  const price=Number(item.price);if(!Number.isFinite(price)||price<=1)continue;
  if(key==="h2h"){
   if(teamIs(item.name,match.home))raw.home=price;
   else if(teamIs(item.name,match.away))raw.away=price;
   else if(String(item.name||"").toLowerCase()==="draw")raw.draw=price;
  }else if(key==="totals"&&Math.abs(Number(item.point)-2.5)<.001){
   if(String(item.name||"").toLowerCase()==="over")raw.over=price;
   if(String(item.name||"").toLowerCase()==="under")raw.under=price;
  }
 }
 const keys=key==="h2h"?["home","draw","away"]:["over","under"];
 if(!keys.every(item=>raw[item]>1))return null;
 const sum=keys.reduce((total,item)=>total+1/raw[item],0),fair={};
 keys.forEach(item=>fair[item]=(1/raw[item])/sum);
 return {raw,fair,bookmaker:book.title||book.key||"Casa"};
}
function marketOdds(odds,key,match){
 const books=odds&&Array.isArray(odds.bookmakers)?odds.bookmakers:[];
 const keys=key==="h2h"?["home","draw","away"]:["over","under"];
 const betclic=books.map((book,index)=>({book,index,priority:bookmakerPriority(book),updated:Date.parse(book.lastUpdate||"")||0}))
  .filter(item=>Number.isFinite(item.priority))
  .sort((a,b)=>a.priority-b.priority||b.updated-a.updated||a.index-b.index);
 for(const entry of betclic){
  const selected=completeMarket(entry.book,key,match);
  if(selected)return {prob:selected.fair,best:selected.raw,source:"Betclic",bookmaker:selected.bookmaker,books:books.length};
 }
 const prices=Object.fromEntries(keys.map(item=>[item,[]]));
 const probabilities=Object.fromEntries(keys.map(item=>[item,[]]));
 for(const book of books){
  if(Number.isFinite(bookmakerPriority(book)))continue;
  const selected=completeMarket(book,key,match);
  if(!selected)continue;
  keys.forEach(item=>{
   prices[item].push(selected.raw[item]);
   probabilities[item].push(selected.fair[item]);
  });
 }
 const best={},prob={};
 keys.forEach(item=>{
  best[item]=averageOdds(prices[item]);
  prob[item]=averageOdds(probabilities[item]);
 });
 return {prob,best,source:"Média do mercado",bookmaker:"Média do mercado",books:books.length};
}
function lineupImpact(data,match){
 const lines=match.lineups||((match.live||{}).lineups)||[];
 const home=lines.find(x=>x.side==="home"),away=lines.find(x=>x.side==="away");
 const hx=(home&&home.startXI)||[],ax=(away&&away.startXI)||[];
 const history={};
 for(const row of data.matches||[]){
  if(Date.parse(row.date)>=Date.parse(match.date))continue;
  const players=(row.live&&row.live.playerRatings)||row.playerRatings||[];
  for(const player of players){const id=String(player.id||"");const rating=Number(player.rating);if(!id||!Number.isFinite(rating))continue;(history[id]||(history[id]=[])).push(rating);}
 }
 function avg(players){const values=players.map(p=>(history[String(p.id||"")]||[]).filter(x=>Number.isFinite(x)&&x>=0&&x<=10));const qualified=values.filter(x=>x.length>=2).map(x=>x.reduce((s,v)=>s+v,0)/x.length);return {count:players.length,qualified:qualified.length,mean:qualified.length?qualified.reduce((s,v)=>s+v,0)/qualified.length:null};}
 const h=avg(hx),a=avg(ax),usable=h.qualified>=7&&a.qualified>=7;
 let modifier=0;if(usable)modifier=Math.max(-.03,Math.min(.03,(h.mean-a.mean)*.015));
 return {homeCount:hx.length,awayCount:ax.length,home:h,away:a,usable,modifier};
}
function valueCard(wrap,match,data){
 const odds=match.odds;
 const hasQuotes=!!odds&&Array.isArray(odds.bookmakers)&&odds.bookmakers.some(book=>book&&book.markets&&Object.values(book.markets).some(market=>market&&Array.isArray(market.outcomes)&&market.outcomes.some(outcome=>Number.isFinite(Number(outcome.price))&&Number(outcome.price)>1)));
 if(!hasQuotes)return;
 const card=el("section","mc-card");card.append(el("h2","","Odds e análise de valor"));
 const status=String(match.status||"").toUpperCase(),liveStatus=String((match.live||{}).status||"").toUpperCase();
 const kickoff=Date.parse(match.date),started=Number.isFinite(kickoff)&&kickoff<=Date.now()||ACTIVE.includes(liveStatus)||["HT","BT"].includes(liveStatus);
 const model=formModel(data,match),lineup=lineupImpact(data,match),main=window.__FLpred?window.__FLpred(match):null;
 if(started||["FINISHED","AWARDED"].includes(status)){
  card.append(el("p","mc-muted","Análise de valor pré-jogo indisponível: a partida já começou ou terminou."));
  wrap.append(card);return;
 }
 if(!odds){
  card.append(el("p","mc-muted","Ainda não há cotações guardadas para este jogo. A recolha roda por ligas, com um máximo de três chamadas por dia."));
  if(!model.ready)card.append(el("p","mc-value-note","Amostra de forma insuficiente: são necessários pelo menos três jogos anteriores por equipa."));
  wrap.append(card);return;
 }
 card.append(el("p","mc-muted","Fonte: The Odds API · "+(odds.updatedAt?new Date(odds.updatedAt).toLocaleString("pt-PT"):"hora indisponível")+" · Betclic prioritária; média do mercado apenas quando o mercado ainda não está disponível na Betclic."));
 if(!main){
  card.append(el("p","mc-value-status","Sem amostra suficiente para estimar probabilidades próprias. As odds são apresentadas, mas não é atribuído valor."));
  wrap.append(card);return;
 }
 const impact=lineup.homeCount===11&&lineup.awayCount===11?"Onzes disponíveis: 11/11 em cada equipa; não alteram estas probabilidades.":"Onzes ainda incompletos/indisponíveis.";
 const context=data.modelContext||{},historyHome=context.teams&&context.teams[match.league+"|"+match.home]&&context.teams[match.league+"|"+match.home].home,historyAway=context.teams&&context.teams[match.league+"|"+match.away]&&context.teams[match.league+"|"+match.away].away,weather=context.weather&&context.weather[String(match.id)];
 if(historyHome&&historyAway)card.append(el("p","mc-value-note","Histórico Supabase: "+match.home+" em casa ("+historyHome.matches+" jogos; "+(historyHome.shotsOnTargetForSamples||0)+" com remates à baliza) · "+match.away+" fora ("+historyAway.matches+" jogos; "+(historyAway.shotsOnTargetForSamples||0)+" com remates à baliza)."));
 if(weather)card.append(el("p","mc-value-note","Meteorologia prevista em "+weather.city+": "+(weather.temperatureC==null?"—":weather.temperatureC.toFixed(1)+" °C")+" · chuva "+(weather.precipitationProbability==null?"—":weather.precipitationProbability+"%")+" · vento "+(weather.windSpeedKmh==null?"—":weather.windSpeedKmh.toFixed(0)+" km/h")+" · "+(weather.description||"Open-Meteo")+"."));
 const probs={home:main.probs[0]/100,draw:main.probs[1]/100,away:main.probs[2]/100,over:main.over25,under:1-main.over25};
 const market1=marketOdds(odds,"h2h",match),market25=marketOdds(odds,"totals",match);
 const rows=[
  ["Vitória casa",probs.home,market1.prob.home,market1.best.home],
  ["Empate",probs.draw,market1.prob.draw,market1.best.draw],
  ["Vitória fora",probs.away,market1.prob.away,market1.best.away],
  ["Mais de 2,5 golos",probs.over,market25.prob.over,market25.best.over],
  ["Menos de 2,5 golos",probs.under,market25.prob.under,market25.best.under]
 ];
 const grid=el("div","mc-value-grid");
 const header=el("div","mc-value-row mc-value-head");["Mercado","Modelo","Prob. mercado","Odd utilizada","Valor"].forEach(x=>header.append(el("span","",x)));grid.append(header);
 let any=false;
 for(const [label,p,market,best] of rows){
  const row=el("div","mc-value-row");row.append(el("strong","",label));
  row.append(el("span","",Number.isFinite(p)?(p*100).toFixed(1)+"%":"—"));
  row.append(el("span","",Number.isFinite(market)?(market*100).toFixed(1)+"%":"—"));
  row.append(el("span","",best>1?best.toFixed(2):"—"));
  const edge=Number.isFinite(p)&&Number.isFinite(market)?(p-market)*100:null,ev=Number.isFinite(p)&&best>1?(p*best-1)*100:null;
  const positive=edge!==null&&edge>=4&&ev!==null&&ev>=2;
  if(positive)any=true;
  row.append(el("span",positive?"mc-value-positive":"mc-value-neutral",positive?"Potencial · +"+edge.toFixed(1)+" pp":edge===null?"Sem dados":(edge>=0?"+":"")+edge.toFixed(1)+" pp"));
  grid.append(row);
 }
 card.append(grid);
 card.append(el("p","mc-value-note","A odd utilizada é da Betclic quando o mercado está completo; nos restantes casos é usada a média das casas disponíveis."));
 const form=el("div","mc-value-form");
 const homeStat=el("div","mc-stat"),awayStat=el("div","mc-stat");
 if(model.ready){
 homeStat.append(el("b","",match.home),el("span","",model.h.n+" jogos · "+model.h.gf.toFixed(2)+" marcados / "+(model.h.ga==null?"—":model.h.ga.toFixed(2))+" sofridos por jogo"+(model.h.sotN>=2?" · "+model.h.sot.toFixed(1)+" remates à baliza":"")));
 awayStat.append(el("b","",match.away),el("span","",model.a.n+" jogos · "+model.a.gf.toFixed(2)+" marcados / "+(model.a.ga==null?"—":model.a.ga.toFixed(2))+" sofridos por jogo"+(model.a.sotN>=2?" · "+model.a.sot.toFixed(1)+" remates à baliza":"")));
 form.append(homeStat,awayStat);card.append(form);
 }
 card.append(el("p","mc-value-note",impact));
 card.append(el("p","mc-value-note",any?"Há pelo menos uma diferença que cumpre os critérios internos (vantagem ≥4 pontos percentuais e EV estimado ≥2%). Isto não garante rentabilidade.":"Nenhum mercado cumpre os critérios internos de valor neste momento."));
 card.append(el("p","mc-value-note","A coluna Modelo usa as mesmas probabilidades do topo da página. As médias por equipa são apenas contexto. Odds e modelo podem falhar. Não constitui aconselhamento financeiro nem garantia de aposta."));
 wrap.append(card);
}

function render(m,data){
 styles();const hero=document.querySelector(".hero");if(!hero)return;document.getElementById(ID)?.remove();
 const wrap=el("div","mc-wrap");wrap.id=ID;const live=m.live||{},liveStatus=String(live.status||"").toUpperCase(),matchStatus=String(m.status||"").toUpperCase(),info=state(live,Date.now(),m.status,m.date);
 const started=ACTIVE.includes(liveStatus)||FINISHED.includes(liveStatus)||["HT","BT","SUSP","INT"].includes(liveStatus)||["IN_PLAY","PAUSED","FINISHED","AWARDED"].includes(matchStatus);
 const showScore=ACTIVE.includes(liveStatus)||["HT","BT"].includes(liveStatus)||FINISHED.includes(liveStatus)||["FINISHED","AWARDED"].includes(matchStatus)||info.autoFinal;
 if(showScore){
 const score=el("section","mc-card"),top=el("div","mc-score");
 top.append(el("span","mc-live "+(info.mode==="break"?"mc-break":info.mode==="final"?"mc-final":""),info.label),el("span","mc-clock",info.clock));score.append(top);
 const teams=el("div","mc-teams"),finished=["FINISHED","AWARDED"].includes(matchStatus)||FINISHED.includes(liveStatus);
 const hs=info.autoFinal?null:finished?(m.hg??live.homeScore):(live.homeScore??m.hg),as=info.autoFinal?null:finished?(m.ag??live.awayScore):(live.awayScore??m.ag);
 teams.append(el("div","mc-team",m.home),el("div","mc-scoreline",hs!=null&&as!=null?hs+" – "+as:"vs"),el("div","mc-team",m.away));
 score.append(teams,el("p","mc-meta",info.autoFinal?"Final automático após 2h30 sem feed atualizado · resultado ainda não confirmado pela fonte.":"Feed "+(live.updatedAt?new Date(live.updatedAt).toLocaleTimeString("pt-PT",{hour:"2-digit",minute:"2-digit"}):"sem hora confirmada")+" · relógio indicativo entre sincronizações."));
 wrap.append(score);
 }

 const eventRows=Array.isArray(live.events)?live.events:[];
 if(started&&eventRows.length){const ev=el("section","mc-card");ev.append(el("h2","","Eventos do jogo"));const list=el("div","mc-events");events(list,eventRows,m);ev.append(list);wrap.append(ev);}

 const lineups=Array.isArray(m.lineups)&&m.lineups.length?m.lineups:(Array.isArray(live.lineups)?live.lineups:[]);
 const hasBothLineups=["home","away"].every(side=>lineups.some(row=>row&&row.side===side&&Array.isArray(row.startXI)&&row.startXI.length>0));
 if(hasBothLineups){const formation=el("section","mc-card");formation.append(el("h2","","Formações e avaliações"));pitch(formation,lineups);wrap.append(formation);}

 const stats=Array.isArray(live.stats)?live.stats:[];
 if(started&&stats.length){
  const card=el("section","mc-card");card.append(el("h2","","Estatísticas"));const grid=el("div","mc-stats");
  const names={possession:"Posse de bola",shotsTotal:"Remates",shotsOnTarget:"Remates à baliza",corners:"Cantos",yellowCards:"Amarelos",redCards:"Vermelhos"};
  Object.keys(names).forEach(key=>{const home=stats.find(row=>row.team===m.home),away=stats.find(row=>row.team===m.away);if(!home||!away||(home[key]==null&&away[key]==null))return;const cell=el("div","mc-stat");cell.append(el("b","",(home[key]==null?"—":home[key])+" – "+(away[key]==null?"—":away[key])),el("span","",names[key]));grid.append(cell);});
   if(grid.childElementCount){card.append(grid);wrap.append(card);}
 }

 const absences=(Array.isArray(m.absences)?m.absences:[]).filter(item=>item&&item.player&&(item.reason||item.type));
 if(absences.length){
  const card=el("section","mc-card");card.append(el("h2","","Lesões, suspensões e dúvidas"));card.append(el("p","mc-meta","API-Football · atualizado "+new Date(m.absencesUpdatedAt||Date.now()).toLocaleString("pt-PT")));
  const category=item=>{const kind=String(item.type||"").normalize("NFD").replace(/[\\u0300-\\u036f]/g,"").toLowerCase();if(/doubt|question|uncertain|fitness test|late check/.test(kind))return "doubt";if(/missing fixture|suspend|injur|out|unavailable|not available/.test(kind))return "out";return "unknown";};
  const teams=[{name:m.home,items:absences.filter(item=>teamIs(item.team,m.home))},{name:m.away,items:absences.filter(item=>teamIs(item.team,m.away))}];
  const known=teams.flatMap(group=>group.items);
  const unmatched=absences.filter(item=>!known.includes(item));
  if(unmatched.length)teams.push({name:"Equipa não identificada",items:unmatched});
  teams.forEach(group=>{
   if(!group.items.length)return;
   const section=el("div","mc-absence-team");section.append(el("h3","",group.name));
   [["out","Não vai jogar"],["doubt","Em dúvida"],["unknown","Estado não especificado"]].forEach(([kind,label])=>{
    const selected=group.items.filter(item=>category(item)===kind);if(!selected.length)return;
    section.append(el("h4","",label));
    const list=el("div","mc-absence-list");
    selected.forEach(item=>{const row=el("div","mc-absence-item");row.append(el("strong","",item.player));if(item.type)row.append(el("div","mc-absence-meta",item.type));if(item.reason)row.append(el("p","mc-value-note",item.reason));list.append(row);});
    section.append(list);
   });
   card.append(section);
  });
  card.append(el("p","mc-note","A classificação segue o estado devolvido pela API-Football. Lesões e dúvidas podem ser atualizadas antes do início do jogo."));
  wrap.append(card);
 }
 const odds=hero.querySelector(".match-odds");if(odds)wrap.append(odds);
 valueCard(wrap,m,data||{matches:[]});
 hero.insertAdjacentElement("afterend",wrap);match=m;clock();
}
function clock(){const c=document.querySelector("#"+ID+" .mc-clock"),b=document.querySelector("#"+ID+" .mc-live");if(!c||!b||!match)return;const x=state(match.live||{},Date.now(),match.status,match.date);c.textContent=x.clock;b.textContent=x.label;b.className="mc-live "+(x.mode==="break"?"mc-break":x.mode==="final"?"mc-final":"");}
async function refresh(force){const id=routeId();if(!id){document.getElementById(ID)?.remove();match=null;return;}if(!document.querySelector(".hero"))return;const existing=document.getElementById(ID);if(!force&&existing&&existing.dataset.matchId===id&&Date.now()-lastFetch<60000){clock();return;}if(loading)return;loading=true;try{const r=await fetch("data.json",{cache:"no-store"});if(!r.ok)throw Error("data.json indisponível");const d=await r.json();try{const contextResponse=await fetch("model-context.json",{cache:"no-store"});if(contextResponse.ok)d.modelContext=await contextResponse.json()}catch{}const m=(d.matches||[]).find(x=>String(x.id)===String(id));if(m){render(m,d);document.getElementById(ID).dataset.matchId=id;lastFetch=Date.now();}}catch(e){clock();}finally{loading=false;}}
function start(){refresh(true);window.addEventListener("hashchange",()=>refresh(true));setInterval(()=>refresh(false),60000);setInterval(clock,1000);const mo=new MutationObserver(()=>{if(routeId()&&document.querySelector(".hero")&&!document.getElementById(ID))refresh(true);else if(!routeId())document.getElementById(ID)?.remove();});mo.observe(document.body,{childList:true,subtree:true});}
if(document.readyState==="loading")document.addEventListener("DOMContentLoaded",start);else start();
})();