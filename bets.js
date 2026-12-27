(function(g){function top3(match,p){
if(!match||!p||!Array.isArray(p.probs)||p.probs.length!==3)return [];
const probs=p.probs.map(Number);if(probs.some(v=>!Number.isFinite(v)))return [];
const candidates=[],add=(market,label,prob,reason)=>{if(Number.isFinite(prob))candidates.push({market,label,prob:Math.max(0,Math.min(100,prob)),reason});};
const home=match.home,away=match.away,pick=probs.indexOf(Math.max(...probs));
add("Resultado",pick===0?"Vitória de "+home:pick===2?"Vitória de "+away:"Empate",probs[pick],"O modelo atribui "+probs[pick].toFixed(1)+"% a este resultado. Golos esperados: "+Number(p.lh||0).toFixed(2)+" para "+home+" e "+Number(p.la||0).toFixed(2)+" para "+away+".");
const doubles=[{label:home+" ou empate",prob:probs[0]+probs[1],reason:"Abrange a vitória de "+home+" ou o empate; soma as duas probabilidades estimadas."},{label:"Empate ou "+away,prob:probs[1]+probs[2],reason:"Abrange o empate ou a vitória de "+away+"; soma as duas probabilidades estimadas."},{label:home+" ou "+away,prob:probs[0]+probs[2],reason:"Abrange qualquer vencedor e exclui apenas o empate."}].sort((a,b)=>b.prob-a.prob);
add("Dupla hipótese",doubles[0].label,doubles[0].prob,doubles[0].reason);
if(Number.isFinite(Number(p.over25))){const over=Number(p.over25)*100,total=Number(p.lh||0)+Number(p.la||0);add("Golos",over>=50?"Mais de 2,5 golos":"Menos de 2,5 golos",Math.max(over,100-over),"O modelo projeta "+total.toFixed(2)+" golos no total; esta linha recebe a maior probabilidade estimada.");}
if(Number.isFinite(Number(p.btts))){const yes=Number(p.btts)*100;add("Ambas marcam",yes>=50?"Ambas marcam":"Não marcam ambas",Math.max(yes,100-yes),"Golos esperados: "+Number(p.lh||0).toFixed(2)+" para "+home+" e "+Number(p.la||0).toFixed(2)+" para "+away+"; a probabilidade vem do modelo.");}
const seen=new Set();return candidates.sort((a,b)=>b.prob-a.prob).filter(x=>{if(seen.has(x.market))return false;seen.add(x.market);return true;}).slice(0,3).map((x,i)=>({...x,rank:i+1,prob:Math.round(x.prob*10)/10}));
}g.FutLabTop3=top3;})(window);