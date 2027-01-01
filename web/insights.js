"use strict";
const SupplyInsights = (() => {
  const roles = {
    overview: {name:"Retailer",formula:"Q = ceil(max(0, −min Bₜ)); release = first shortage − lead time",description:"Plan replenishment to avoid projected shortages. Purchase cost and stockout risk are represented by the retailer's route preferences; no explicit monetary stockout penalty is modeled.",inputs:"Opening shelf stock, dated customer demand, scheduled receipts, buyer deadline, total lead time and cost/speed/reliability weights.",constraints:"Nonnegative lot size; no duplicate open replenishment for the same retailer and SKU; operator confirmation.",metric:"Projected stockout, order quantity, release date, delivery punctuality"},
    coordinator:{name:"Coordinator",formula:"max S = (100 - f) x mean(U) + f x min(U)",description:"Balance the active agents' normalized utilities equally. Reward both overall benefit and the least satisfied role. Retailer weights define its own utility, not the whole system. Ties favor lower cost, shorter time, higher reliability, then facility names.",inputs:"Retailer priorities, supplier contracted revenue, factory contracted profit, warehouse handling cost, capacity and modeled service estimates.",constraints:"Full feasible material allocation, cost-covering service bids and retailer weights totaling 100. Exclude inactive supplier and factory when using finished stock.",metric:"Balanced score, minimum stakeholder utility, ETA, fill rate, procurement cost, recovery time"},
    supplier:{name:"Supplier",formula:"max E[Revenue] = price × quoted quantity × P(award)",description:"Compare markups 0%, 10%, 25% with assumed award probabilities 95%, 90%, 60%. Supplier cost is not modeled.",inputs:"Base unit price, remaining material capacity, required quantity, lead time and reliability.",constraints:"Quoted quantity ≤ remaining capacity and production need; the award probability is assumed, not learned.",metric:"Expected bid revenue, committed quantity, available material, award rate"},
    factory:{name:"Factory",formula:"max E[Profit] = (quote − modeled cost) × P(award)",description:"Compare 0%, 10%, 25% markup using probabilities 95%, 80%, 45%; modeled operating cost is 65% of base fee.",inputs:"Production need, service rate, material receipts, days per batch, batch size and reliability.",constraints:"Production requires committed and received materials; quote must cover modeled cost; duration = ceil(quantity / batch size) × days per batch.",metric:"Expected bid profit, awarded production, modeled lead time"},
    warehouse:{name:"Warehouse",formula:"min Cost = floor(0.55 × rate) × quantity + 2¢ × quantity × days",description:"Choose the lowest holding and handling cost among cost-covering bids. Premium quotes can shorten handling by one day (minimum one day).",inputs:"Available finished stock, reserved units, handling rate, batch size, handling days and reliability.",constraints:"No stock below zero; quote covers modeled cost; warehouse receipt precedes dispatch.",metric:"Available/reserved stock, cost, dispatch and projected inventory"},
  };
  const objectiveDesign = {
    overview:{verb:"Plan replenishment",accent:"#9bbdff",symbols:[["Bₜ","Projected shelf balance on day t"],["Q","Required whole-unit replenishment"],["L","Total replenishment lead time"]],inputs:[["Demand","Dated sales and demand forecast"],["Inventory","Opening shelf stock and scheduled receipts"],["Timing","Lead time and buyer deadline"],["Priorities","Cost, speed and reliability weights"]],constraints:["Nonnegative whole-unit order size","No duplicate outstanding replenishment","Operator confirms the physical order"],metrics:["Projected shortage","Release date","Order quantity","Delivery punctuality"],example:{calculation:"Q = ceil(max(0, −(−9))) = 9 units",description:"Illustrative balances of 12, 5, −4 and −9 units. First shortage is day 3; with two days of lead time, release on day 1."}},
    coordinator:{verb:"Balance stakeholder objectives",accent:"#7af6bd",symbols:[["U_R","Retailer: weighted normalized cost, speed, reliability"],["U_S","Supplier: normalized aggregate contracted material revenue"],["U_F","Factory: normalized contracted production profit"],["U_W","Warehouse: normalized handling cost efficiency"],["mean(U)","Equal-role mean across active roles"],["min(U)","Lowest active-role utility"],["f","Coordinator fairness weight (default 30%)"]],inputs:[["Retailer","Cost, speed and reliability priorities"],["Supplier","Awarded material revenue (cost not modeled)"],["Factory","Awarded fee minus modeled production cost"],["Warehouse","Modeled holding and handling cost"]],constraints:["Retailer priorities total 100%","Allocate full material shortfall","Only feasible, cost-covering bids qualify","Inactive roles do not affect the score"],metrics:["Balanced score","Minimum utility","Fill rate","ETA","Procurement cost"],example:{calculation:"70 x 0.75 + 30 x 0.60 = 70.50 / 100",description:"Example role utilities: retailer 0.80, supplier 0.60, factory 0.70, warehouse 0.90. Mean is 0.75, minimum is 0.60. Higher is better; this is not a guaranteed profit or individual award."}},
    supplier:{verb:"Maximize expected revenue",accent:"#e2b5fa",symbols:[["price","Quoted price per material unit"],["quantity","Quote capped by need and free capacity"],["P(award)","Assumed probability of winning the quote"]],inputs:[["Base rate","Supplier unit price in cents"],["Capacity","Available materials and requested units"],["Bid terms","Markup, lead time and reliability"],["Award model","95%, 90%, 60% across 0%, 10%, 25% markups"]],constraints:["Quote cannot exceed need or free inventory","Award probabilities are modeled assumptions","Supplier cost is not modeled"],metrics:["Expected bid revenue","Awarded units","Free material","Award rate"],example:{calculation:"$11.00 × 8 × 0.90 = $79.20",description:"Illustrative base rate $10, eight units and a 10% markup. The three expected revenues are $76.00, $79.20 and $60.00; the middle option wins."}},
    factory:{verb:"Maximize expected profit",accent:"#f1c28c",symbols:[["quote","Total production fee"],["modeled cost","65% of base unit rate, rounded down in cents, × units"],["P(award)","Assumed award probability"]],inputs:[["Production need","Material-backed order shortfall"],["Service rate","Base unit fee and markup"],["Capacity model","Batch size and days per batch"],["Award model","95%, 80%, 45% across 0%, 10%, 25% markups"]],constraints:["Confirm materials before production","Quote must cover modeled cost","Duration = ceil(units ÷ batch size) × days per batch"],metrics:["Expected bid profit","Awarded production","Production lead time"],example:{calculation:"($88.00 − $52.00) × 0.80 = $28.80",description:"Illustrative base fee $10 per unit, eight units and a 10% markup. The modeled operating cost is $6.50 per unit."}},
    warehouse:{verb:"Minimize handling cost",accent:"#85e2e6",symbols:[["rate","Base handling rate in integer cents"],["quantity","Units handled"],["days","Modeled handling duration"]],inputs:[["Stock","Free finished units and committed reserves"],["Handling rate","Base fee and modeled cost ratio"],["Batch model","Batch size and handling duration"],["Reliability","Modeled service reliability"]],constraints:["Stock cannot become negative","Quote must cover handling cost","Receipt precedes direct dispatch to retailer"],metrics:["Handling cost","Free and reserved stock","Dispatch status","Projected inventory"],example:{calculation:"floor(0.55 × 85¢) × 12 + 2¢ × 12 × 1 = $5.76",description:"Illustrative Warehouse B rate of 85¢ per unit, twelve units and one day. The cost-covering quote is $10.20."}}
  };
  // Hide retired configurations in the UI without modifying operational history.
  function currentWorkspace(state){
    const historical=new Set(Object.entries(state.decisions||{}).filter(([,d])=>d.historical_configuration).map(([id])=>id));
    const keep=r=>!historical.has(r.order_id);
    const currentMap=map=>Object.fromEntries(Object.entries(map||{}).filter(([id])=>!historical.has(id)));
    const reservedBySku=Object.create(null);
    for(const order of state.orders||[])reservedBySku[order.sku]=(reservedBySku[order.sku]||0)+Number(order.reserved||0);
    return {...state,historicalOrderIds:[...historical],reservedBySku,
      orders:(state.orders||[]).filter(o=>!historical.has(o.id)),
      decisions:currentMap(state.decisions),bid_history:currentMap(state.bid_history),reviews:currentMap(state.reviews),
      purchases:(state.purchases||[]).filter(keep),events:(state.events||[]).filter(keep),
      ...(state.market?{market:{...state.market,orders:(state.market.orders||[]).filter(id=>!historical.has(id)),activity:(state.market.activity||[]).filter(keep)}}:{})
    };
  }
  function hasRecordedContract(decision){
    const plan=decision?.ranked?.[0];
    return !decision?.historical_configuration && !!plan && [plan.cost,plan.speed,plan.score].every(Number.isFinite) && !!plan.factory && !!plan.warehouse;
  }
  function objectiveContributions(decision){
    const plans=decision?.ranked||[],winner=plans[0];if(!winner)return [];
    return ['cost','speed','reliability'].map(key=>{
      const values=plans.map(p=>p[key]),low=Math.min(...values),high=Math.max(...values),value=winner[key];
      const benefit=high===low?1:(key==='reliability'?value-low:high-value)/(high-low),weight=decision.weights[key];
      return {key,value,low,high,benefit,weight,contribution:weight*benefit};
    });
  }
  function objectiveOffers(bids,role,participant=''){
    return (bids||[]).filter(b=>b.role===role&&b.accepted&&(!participant||b.name===participant)).map(b=>({...b,displayObjective:Number.isFinite(b.objective_value)?(role==='Warehouse'?-b.objective_value:b.objective_value):null}));
  }
  // Preview only: same normalization and deterministic tie breaks as routing.py.
  function previewRoutes(plans, priorities){
    const keys=['cost','speed','reliability'], raw=keys.map(k=>Math.max(0,Number(priorities[k])||0)), total=raw.reduce((a,b)=>a+b,0);
    if(!total||!plans.length)return null;
    const exact=raw.map(x=>100*x/total), rounded=exact.map(Math.floor);
    const order=keys.map((_,i)=>i).sort((a,b)=>(exact[b]-rounded[b])-(exact[a]-rounded[a])||a-b);
    let remaining=100-rounded.reduce((a,b)=>a+b,0);for(let i=0;i<remaining;i++)rounded[order[i]]++;
    const weights=Object.fromEntries(keys.map((k,i)=>[k,rounded[i]]));
    const ranges=Object.fromEntries(keys.map(k=>[k,[Math.min(...plans.map(p=>p[k])),Math.max(...plans.map(p=>p[k]))]]));
    const ranked=plans.map(p=>{
      const retailer=keys.reduce((sum,k)=>{const [lo,hi]=ranges[k];return sum+weights[k]*(hi===lo?1:(k==='reliability'?p[k]-lo:hi-p[k])/(hi-lo));},0)/100;
      const agent_utilities=p.score_policy==='balanced-v1'?{...p.agent_utilities,retailer}:null;
      const values=agent_utilities?Object.values(agent_utilities):[];
      const fairness=p.fairness_weight??30;const score=agent_utilities?(100-fairness)*values.reduce((a,b)=>a+b,0)/values.length+fairness*Math.min(...values):100*retailer;
      return {...p,...(agent_utilities?{agent_utilities}:{}),score:Math.round(score*1e8)/1e8};
    }).sort((a,b)=>b.score-a.score||a.cost-b.cost||a.speed-b.speed||b.reliability-a.reliability||(String(a.factory??'')<String(b.factory??'')?-1:String(a.factory??'')>String(b.factory??'')?1:0)||(String(a.warehouse??'')<String(b.warehouse??'')?-1:String(a.warehouse??'')>String(b.warehouse??'')?1:0));
    return {weights,ranked};
  }
  function objectivePreview(role,v){
    if(role==='overview'){
      const balances=Array.from({length:7},(_,i)=>v.stock-v.demand*(i+1)+(i>=2?v.receipt:0));
      const first=balances.findIndex(b=>b<0)+1,quantity=Math.ceil(Math.max(0,-Math.min(...balances)));
      return {quantity,first:first||null,release:first?first-v.lead:null,balances};
    }
    if(role==='supplier')return {value:Math.round(v.price*100)*v.qty*v.chance/100};
    if(role==='factory')return {value:(Math.round(v.quote*100)-Math.round(v.cost*100))*v.chance/100,feasible:v.quote>=v.cost};
    if(role==='warehouse'){
      const value=Math.floor(Math.round(v.rate*100)*55/100)*v.qty+2*v.qty*v.days;
      return {value,minimumQuote:value};
    }
    return null;
  }
  // Cumulative uncovered demand is a planning requirement, not a separately trained target.
  function roleProjection(result, role, opening=0, warehouseStock=0, materialCapacity=0) {
    const qty=result.quantity, finished=Math.min(qty, Math.max(0,warehouseStock)), need=Math.max(0,qty-finished);
    let deepest=0;
    const points=result.days.map(row=>{
      deepest=Math.max(deepest,Math.max(0,-row.balance));
      const lot=Math.min(qty,Math.ceil(deepest-1e-9));
      return {day:row.day, demand:row.demand??row.requested, supply:row.inbound, balance:row.balance,
        lot, production:Math.max(0,lot-finished), capacity:materialCapacity==null?null:Math.max(0,materialCapacity), zero:0};
    });
    const common={points,quantity:qty,finished,production:need,shortage:result.due??result.neededBy??null,release:result.release??result.orderBy??null};
    if(role==="supplier")return {...common,title:"Material requirement"+(materialCapacity==null?"":" vs. current offers"),series:[["production","Material requirement","#79efba"],...(materialCapacity==null?[]:[["capacity","Current free capacity","#82bdf2"]])],summary:`Plan ${need} material equivalents after allowing ${finished} free finished units. ${materialCapacity==null?"No additional supplier capacity is assumed in this forecast demonstration.":`Current free material offers total ${materialCapacity}; capacity is a current snapshot, not a forecast of future availability.`}`};
    if(role==="factory")return {...common,title:"Production requirement vs. replenishment lot",series:[["production","Required new production","#79efba"],["lot","Total replenishment need","#82bdf2"]],summary:`Up to ${need} new finished units are needed if ${finished} currently available warehouse units can be reserved. Production must wait for material receipt.`};
    if(role==="warehouse")return {...common,title:"Projected retailer stock and required lot",series:[["balance","Projected shelf balance","#79efba"],["lot","Cumulative replenishment need","#82bdf2"],["zero","Stockout threshold","#f9aa83"]],summary:`Projected closing shelf balance without new replenishment: ${points.at(-1)?.balance.toFixed(1)??"—"}. Warehouse free stock is a separate snapshot (${warehouseStock} units).`};
    if(role==="coordinator")return {...common,title:"Sourcing need and expected receipts",series:[["lot","Cumulative order requirement","#79efba"],["supply","Scheduled receipts/day","#82bdf2"]],summary:`Request bids for ${qty} units, with a material-backed shortfall of up to ${need}. Target release ${common.release??"—"}; need by ${common.shortage??"—"}. A route is not awarded until bids are compared.`};
    return {...common,title:"Demand versus supply and projected inventory",series:[["demand","Demand/day","#79efba"],["supply","Receipts/day","#82bdf2"],["balance","Projected shelf balance","#e9be83"],["zero","Stockout threshold","#f9aa83"]],summary:`Order ${qty} additional units; first shortage ${common.shortage??"none"}; recommended release ${common.release??"none"}. Opening shelf stock: ${opening}.`};
  }
  function draw(canvas, points, series, {boundary=null, markers=[]}={}) {
    if(!canvas||!points.length)return;
    const w=Math.max(280,canvas.clientWidth),h=canvas.clientHeight||260,dpr=window.devicePixelRatio||1;
    canvas.width=w*dpr;canvas.height=h*dpr;
    const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);
    const nums=points.flatMap(p=>series.map(([key])=>p[key])).filter(Number.isFinite);
    const min=Math.min(0,...nums),max=Math.max(1,...nums),span=max-min||1;
    const left=48,right=w-19,top=20,bottom=h-38;
    const x=i=>left+(right-left)*i/Math.max(1,points.length-1),y=v=>bottom-(v-min)*(bottom-top)/span;
    ctx.font="11px Segoe UI, sans-serif";
    if(boundary!==null&&boundary>0&&boundary<points.length){ctx.fillStyle="#173330";ctx.fillRect((x(boundary-1)+x(boundary))/2,top,right-(x(boundary-1)+x(boundary))/2,bottom-top);}
    for(let i=0;i<=4;i++){const v=min+span*i/4;ctx.strokeStyle="#2f4544";ctx.beginPath();ctx.moveTo(left,y(v));ctx.lineTo(right,y(v));ctx.stroke();ctx.fillStyle="#afc0bc";ctx.textAlign="right";ctx.fillText(v.toFixed(Math.abs(v)<10?1:0),left-5,y(v)+4);}
    const step=Math.max(1,Math.ceil(points.length/(w<500?4:7)));
    ctx.textAlign="center";ctx.fillStyle="#afc0bc";
    points.forEach((p,i)=>{if(i%step===0||i===points.length-1)ctx.fillText(String(p.day).slice(-5),x(i),h-13);});
    series.forEach(([key,label,color,dash=[]])=>{ctx.strokeStyle=color;ctx.lineWidth=2.4;ctx.setLineDash(dash);ctx.beginPath();let active=false;points.forEach((p,i)=>{if(!Number.isFinite(p[key])){active=false;return;}ctx[active?"lineTo":"moveTo"](x(i),y(p[key]));active=true;});ctx.stroke();});
    ctx.setLineDash([4,4]);markers.forEach(({day,label,color},i)=>{const j=points.findIndex(p=>p.day===day);if(j<0)return;ctx.strokeStyle=color;ctx.beginPath();ctx.moveTo(x(j),top);ctx.lineTo(x(j),bottom);ctx.stroke();ctx.fillStyle=color;ctx.textAlign=x(j)>w-100?"right":"left";ctx.fillText(label,x(j)+(x(j)>w-100?-4:4),top+12+i*14);});ctx.setLineDash([]);
  }
  return {roles,objectiveDesign,currentWorkspace,hasRecordedContract,objectiveContributions,objectiveOffers,previewRoutes,objectivePreview,roleProjection,draw};
})();
if(typeof module!=="undefined")module.exports=SupplyInsights;
