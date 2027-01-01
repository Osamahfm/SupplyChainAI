"use strict";
const priorityPresets = {
  Balanced:{cost:40,speed:35,reliability:25},
  "Lowest cost":{cost:100,speed:0,reliability:0},
  "Fastest delivery":{cost:0,speed:100,reliability:0},
  "Highest reliability":{cost:0,speed:0,reliability:100}
};
function preferenceFields(){
  return '<fieldset class="preferences"><legend>Retailer preferences</legend><label>Priority preset<select id="priority-preset">'+
    [...Object.keys(priorityPresets),"Custom"].map(p=>'<option>'+p+'</option>').join("")+'</select></label><div class="weight-fields">'+
    Object.entries(priorityPresets.Balanced).map(([k,v])=>whole(k,({cost:"Cost %",speed:"Speed %",reliability:"Reliability %"})[k],v,0,100)).join("")+
    '</div><small id="weight-total">Total 100% · saved for this retailer</small></fieldset>';
}
function populateWeights(weights){
  for(const [key,v] of Object.entries(weights))form.elements[key].value=v;
  weightSummary();
}
function weightSummary(){
  const weights=Object.fromEntries(Object.keys(priorityPresets.Balanced).map(k=>[k,Number(form.elements[k].value)]));
  const total=Object.values(weights).reduce((a,b)=>a+b,0);
  $("#weight-total").textContent="Total "+total+"% · "+(total===100?"saved for this retailer":"adjust to 100%");
  $("#priority-preset").value=Object.keys(priorityPresets).find(p=>Object.keys(weights).every(k=>priorityPresets[p][k]===weights[k]))||"Custom";
  return weights;
}
function decisionPanel(order){
  const decision=db.decisions?.[order.id];
  if(!decision)return "";
  const {weights,ranked}=decision;
  const weightText="Cost "+weights.cost+"% · Speed "+weights.speed+"% · Reliability "+weights.reliability+"%";
  if(decision.historical_configuration)return panel("Route comparison",'<p class="pad muted">Historical order recorded under a previous configuration.</p>');
  if(!ranked.length)return panel("Route comparison",'<div class="pad">'+weightText+'<p class="muted">Waiting for feasible bids to cover the order.</p></div>');
  const winner=ranked[0];
  const supply=p=>p.parts.length?p.parts.map(s=>s.supplier+" × "+num(s.qty)).join(", "):"Warehouse stock";
  const pct=n=>n.toFixed(2)+"%";
  const description=p=>[supply(p),p.factory,p.warehouse].map(esc).join(" → ");
  const columns=["Plan","Supplier allocation","Factory","Warehouse","Total cost","ETA","Reliability","Score"];
  const rows=[...ranked].sort((a,b)=>(a.plan_number??0)-(b.plan_number??0)).map((p,i)=>{
    const rank=p.plan_number??(i+1);
    const toggle='<button type="button" class="plan-toggle" data-rank="'+rank+'" aria-expanded="false" aria-controls="plan-detail-'+rank+'">Plan '+rank+'</button>';
    const cells=[toggle+(p===winner?' <span class="tag">Selected</span>':''),esc(supply(p)),esc(p.factory),esc(p.warehouse),money(p.cost),p.speed+" d",pct(p.reliability),p.score.toFixed(2)];
    return '<tr class="plan-row">'+cells.map(cell=>'<td>'+cell+'</td>').join("")+'</tr><tr id="plan-detail-'+rank+'" hidden><td colspan="'+columns.length+'"></td></tr>';
  }).join("");
  const plansTable='<div class="table-wrap"><table class="table"><thead><tr>'+columns.map(name=>'<th scope="col">'+name+'</th>').join("")+'</tr></thead><tbody>'+rows+'</tbody></table></div>';
  const bestOnly=(key,dir)=>ranked.reduce((best,p)=>dir*(p[key]-best[key])<0?p:best,winner);
  const cheap=bestOnly("cost",1),fast=bestOnly("speed",1),safe=bestOnly("reliability",-1);
  const gapCost=winner.cost-cheap.cost,gapDays=winner.speed-fast.speed,gapReliability=safe.reliability-winner.reliability;
  const tradeoff=[gapCost?money(gapCost)+" above the cheapest":"lowest cost",gapDays?gapDays+" days slower than the fastest":"fastest delivery",
    gapReliability>0.00001?gapReliability.toFixed(2)+" percentage points below the most reliable":"highest reliability"].join(" · ");
  const economics=winner.bids?panel("Participant economics · selected contract",table(["Participant","Revenue / fee","Local cost","Profit"],[["Suppliers",money(winner.fees[0]),"Not modeled","Not modeled"],...winner.bids.filter(b=>b.name!=="From stock").map(b=>[esc(b.name),money(b.price),money(b.cost),money(b.profit)])])):"";
  return economics+panel("Route comparison",'<div class="pad"><div class="micro">'+weightText+'</div><h3>'+description(winner)+'</h3>'+
    '<p>Plan '+(winner.plan_number??1)+' selected from '+ranked.length+' feasible plans with a weighted score of <b>'+winner.score.toFixed(2)+'/100</b>.</p>'+
    '<p>'+esc(tradeoff)+'</p><p class="muted">Estimated cost · Materials '+money(winner.fees[0])+' + production '+money(winner.fees[1])+' + handling '+money(winner.fees[2])+' = '+money(winner.cost)+'</p></div>'+
    '<details class="rankings"><summary>Compare all '+ranked.length+' plans</summary><p class="pad muted">'+(winner.plan_number?'Plans are listed in evaluation order.':'This older order recorded score rank only.')+'</p>'+
    plansTable+
    '<p class="pad muted">Scores scale cost, delivery time and modeled reliability from worst to best across these plans, then apply the retailer’s weights. Ties favor lower cost, faster delivery, then higher reliability. ETA and reliability use virtual service estimates.</p></details>');
}


function togglePlanDetails(button, open) {
  const section=document.getElementById(button.getAttribute("aria-controls"));
  const {weights,ranked}=db.decisions[view.dataset.orderId];
  const number=Number(button.dataset.rank);
  const plan=ranked.find(p=>p.plan_number===number)??ranked[number-1];
  button.setAttribute("aria-expanded",String(open));
  section.hidden=!open;
  if(!open || section.cells[0].hasChildNodes())return;

  const fees=["Materials","Production","Warehouse handling"];
  const costs=fees.map((label,i)=>'<dt>'+label+'</dt><dd>'+money(plan.fees[i])+'</dd>').join("");
  const lots=plan.parts.map(part=>'<li><b>'+esc(part.supplier)+'</b> · '+num(part.qty)+' units × '+money(part.cents)+' = '+money(part.qty*part.cents)+' · '+num(part.days)+' d lead time</li>').join("");
  const contributions=Object.entries(weights).map(([key,weight])=>{
    const values=ranked.map(route=>route[key]);
    const low=Math.min(...values),high=Math.max(...values);
    const benefit=key==="reliability"?plan[key]-low:high-plan[key];
    const points=weight*(high===low?1:benefit/(high-low));
    return '<dt>'+esc(key)+'</dt><dd>'+points.toFixed(2)+' / '+num(weight)+'</dd>';
  }).join("");
  const winner=ranked[0];
  const margin=winner.score-plan.score;
  const outcome=plan===winner?"Selected route":margin===0?"Same weighted score as the winner. The ranking tie-break determined the order.":margin.toFixed(2)+" score points behind the selected route";
  const route=[plan.factory,plan.warehouse].map(esc).join(" → ");
  const overview='<section><h3>Plan '+num(button.dataset.rank)+'</h3><p>'+route+'</p><dl><dt>Estimated delivery</dt><dd>'+num(plan.speed)+' days</dd><dt>Modeled reliability</dt><dd>'+plan.reliability.toFixed(2)+'%</dd></dl><p>'+outcome+'</p></section>';
  section.cells[0].innerHTML='<div class="plan-facts">'+overview+'<section><h3>Supplier bids</h3>'+
    (lots?'<ul>'+lots+'</ul>':'<p>Fulfilled from warehouse stock.</p>')+'</section>'+
    '<section><h3>Estimated cost</h3><dl>'+costs+'<dt>Total</dt><dd>'+money(plan.cost)+'</dd></dl></section>'+
    '<section><h3>Weighted score</h3><dl>'+contributions+'<dt>Total</dt><dd>'+plan.score.toFixed(2)+' / 100</dd></dl></section></div>';
}

const routeQuestions = new Map();

function evidenceDetails(result, kind) {
  if (!result?.citations.length) return "";
  const entries = result.citations.map(source =>
    '<li><strong>'+esc(source.id)+' · '+esc(source.title)+'</strong><p>'+esc(source.text)+'</p></li>'
  ).join("");
  return '<details class="evidence" data-details="'+kind+'"><summary>View sources ('+result.citations.length+')</summary><ul>'+entries+'</ul></details>';
}

function evidencePanel(order) {
  const decision = db.decisions?.[order.id];
  if (!decision) return "";
  if (!db.reviews) return panel("Order explanation",'<p class="pad">Restart the running SupplyChainAI server using Launch.cmd to load the new route comparison feature.</p>');
  const review = db.reviews[order.id];
  const state = routeQuestions.get(order.id) || {};
  const automatic = review
    ? '<strong>'+esc(review.label)+'</strong><p>'+esc(review.answer)+'</p>'+evidenceDetails(review,"review")
    : '<p class="muted">'+(decision.ranked.length ? 'Ask a question to review the evidence for this saved decision.' : 'Waiting for feasible bids. The Coordinator will review the routes before the coordinator awards the order.')+'</p>';
  const response = state.result ? '<div class="route-response"><strong>'+esc(state.asked)+'</strong><p class="answer">'+esc(state.result.answer)+'</p>'+evidenceDetails(state.result,"reply")+'</div>' : '';
  return panel("Order explanation",'<div class="pad evidence-body">'+automatic+
    '<form id="route-ask" data-order="'+esc(order.id)+'"><label for="route-question">Ask about this order</label>'+
    '<input id="route-question" name="question" required minlength="3" maxlength="1000" value="'+esc(state.draft || "")+'" placeholder="Would a higher speed priority change the winner?">'+
    '<button class="secondary" '+(state.pending?'disabled':'')+'>'+(state.pending?'Retrieving evidence…':'Ask about order')+'</button></form>'+
    '<div aria-live="polite">'+(state.error?'<p class="error">'+esc(state.error)+'</p>':'')+response+'</div></div>');
}

async function askRoute(form) {
  const id = form.dataset.order;
  const question = form.elements.question.value.trim();
  const state = routeQuestions.get(id) || {};
  if (state.pending || question.length < 3) return;
  Object.assign(state, {draft:question, pending:true, error:""});
  routeQuestions.set(id,state);
  render();
  try {
    state.result = await request("/api/knowledge",{order:id,question});
    state.asked = question;
  } catch(error) {
    state.error = error.message;
  } finally {
    state.pending = false;
    if (view.dataset.orderId===id) render();
  }
}
