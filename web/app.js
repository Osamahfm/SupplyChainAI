"use strict";
const $ = selector => document.querySelector(selector);
const view = $("#view"), modal = $("#modal"), form = $("#entry");
let db, resizeMap, editing, retryRequest, search="", filter="", busy=false;
const money = cents => new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(cents/100);
const num = value => Number(value).toLocaleString();
const esc = value => String(value ?? "").replace(/[&<>"']/g, c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const time = value => new Date(value).toLocaleString([], {month:"short",day:"numeric",hour:"2-digit",minute:"2-digit"});
let storeName=localStorage.getItem("supplychain-retailer") || "Freshway Market";
const sameStore=name=>name.trim().toLowerCase()===storeName.trim().toLowerCase();
const myOrders=()=>db.orders.filter(o=>sameStore(o.customer));
const routes={overview:"Overview",orders:"My orders",inventory:"Inventory",suppliers:"Suppliers"};
const stages=["Awaiting stock","Awaiting materials","In production","Awaiting warehouse receipt","Ready to dispatch","In transit","Delivered"];
const steps=["Retry planning","Confirm materials received","Confirm production complete","Confirm warehouse receipt","Record dispatch","Confirm retailer delivery"];
const stateTag=o=>'<span class="tag '+(o.hold||o.stage===stages[0]?'warn':o.stage==="In transit"?'blue':'')+'">'+esc(o.hold?"On hold":o.stage)+'</span>';
function button(label,action,style="primary",extra=""){return '<button class="'+style+'" data-do="'+action+'" '+extra+'>'+esc(label)+'</button>';}
function heading(section,title,subtitle,action=""){return '<div class="title-row"><div><div class="micro">'+section+'</div><h1>'+esc(title)+'</h1><p>'+esc(subtitle)+'</p></div>'+action+'</div>';}
function panel(title,body,right=""){return '<section class="panel"><div class="panel-head"><h2>'+esc(title)+'</h2>'+right+'</div>'+body+'</section>';}
function empty(title,text){return '<p class="empty"><strong>'+esc(title)+'</strong>'+esc(text)+'</p>';}
function table(headers,rows){return '<div class="table-wrap"><table class="table"><thead><tr>'+headers.map(h=>'<th scope="col">'+esc(h)+'</th>').join("")+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(cell=>'<td>'+cell+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';}
function stats(items){return '<div class="stats">'+items.map(([label,n])=>'<div class="stat"><small>'+label+'</small><strong>'+num(n)+'</strong></div>').join("")+'</div>';}
function orderTable(orders){
  if(!orders.length)return empty("No orders here",myOrders().length?"Try another search or status.":"Select Order products manually to start your first order.");
  return table(["Order","Retailer","SKU","Units","Status","Created"],orders.map(o=>['<a class="link mono" href="#orders/'+o.id+'">'+o.id+'</a>',esc(o.customer),esc(o.sku),num(o.qty),stateTag(o),esc(time(o.created))]));
}
function events(items){return items.length?items.map(e=>'<div class="event"><small>'+esc(time(e.at))+' · '+esc(e.order_id||"Workspace")+'</small><b>'+esc(e.sender)+' → '+esc(e.recipient)+'</b><p>'+esc(e.message)+'</p></div>').join(""):empty("No activity yet","Stock receipts, agent decisions and fulfillment confirmations appear here.");}
function selectMarket(){
  if(!sameStore("Freshway Market")){
    storeName="Freshway Market";
    localStorage.setItem("supplychain-retailer",storeName);
    flight=null;flightQueue=[];latestMessage=null;
  }
}
function market(){
  const sim=db.market;
  return panel("Freshway Market shelves",sim.shelves.length?table(["Product","Aisle","On shelf","On order","Reorder at","Target","Sold"],sim.shelves.map(p=>[esc(p.name),esc(p.aisle),p.shelf,p.pending,p.reorder_at,p.target,p.sold])):empty("Ready to open","Start the simulation to stock the shelves and welcome the first shopper."))
    +panel("Store activity",events(sim.activity))
    +panel("Replenishment orders",'<div data-market-orders>'+orderTable(db.orders.filter(o=>o.customer==="Freshway Market"))+'</div>' );
}
function overview(){
  const mine=myOrders();
  const active=mine.filter(o=>o.stage!=="Delivered");
  const queue=[["Awaiting stock",active.filter(o=>!o.hold&&o.stage===stages[0]).length],["Ready to dispatch",active.filter(o=>!o.hold&&o.stage===stages[4]).length],["In transit",active.filter(o=>!o.hold&&o.stage===stages[5]).length],["On hold",active.filter(o=>o.hold).length]];
  const storeOptions=[...new Set([storeName,"Freshway Market",...db.orders.map(o=>o.customer),...Object.keys(db.profiles||{})])];
  const runButtons='<div class="row-actions"><label class="priority-select">Store<select id="store-switch">'+storeOptions.map(n=>'<option '+(n===storeName?'selected':'')+'>'+esc(n)+'</option>').join("")+'</select></label>'+button(db.market.running?"Pause simulation":"Start simulation",db.market.running?"market_stop":"market_start")+button("Order products manually","order","secondary")+'</div>';
  return heading("Retailer workspace",storeName,"Set your purchasing priorities, compare fulfillment plans and track your orders.",runButtons)+
    '<div class="hero-grid"><section class="panel topology"><div class="panel-head"><h2>Supply network</h2><span class="micro" id="feed-status">Connecting</span></div><div class="map-wrap"><canvas id="network" role="img" aria-label="Live agent communications on the supply network"></canvas></div><div class="map-caption" id="feed-caption" aria-live="polite"></div></section><section class="panel attention"><div class="panel-head"><h2>My fulfillment queue</h2></div><div class="load">'+queue.map(([label,n])=>'<a class="queue-line" href="#orders" data-filter="'+esc(label)+'"><span><i></i>'+label+'</span><b>'+num(n)+'</b></a>').join("")+'</div></section></div>'+
    market()+
    stats([["Open orders",active.length],["Units ordered",mine.reduce((s,o)=>s+o.qty,0)],["Allocated finished units",active.reduce((s,o)=>s+o.reserved,0)],["Delivered orders",mine.length-active.length]])+
    panel("Agent activity",events(db.events.filter(e=>mine.some(o=>o.id===e.order_id)).slice(0,5)));
}
function filteredOrders(){
  const q=search.toLowerCase().trim();
  return myOrders().filter(o=>(!filter||(filter==="On hold"?o.hold:!o.hold&&o.stage===filter))&&[o.id,o.customer,o.sku].some(v=>v.toLowerCase().includes(q)));
}
function orderDesk(){
  const options=["","On hold",...stages].map(s=>'<option '+(s===filter?"selected":"")+' value="'+s+'">'+(s||"All statuses")+'</option>').join("");
  return heading("Fulfillment","My orders","Track agent decisions, allocations and deliveries.",button("＋  New order","order"))+
    panel("Orders",'<div class="tabbar"><input aria-label="Search orders" id="search" placeholder="Search order, retailer or SKU" value="'+esc(search)+'"><select aria-label="Filter by status" id="filter">'+options+'</select></div><div id="order-results">'+orderTable(filteredOrders())+'</div>');
}
function orderDetail(id){
  const o=myOrders().find(x=>x.id===id);
  if(!o)return empty("Order unavailable","Open the My orders to select an existing order.");
  const allocations=db.purchases.filter(p=>p.order_id===id);
  const cost=allocations.reduce((s,p)=>s+p.qty*p.cents,0);
  let actions="";
  if(o.hold)actions=button("Resolve hold","release");
  else if(o.agent_phase && o.stage!=="Delivered")actions=button("Pause order","hold","secondary");
  else if(o.stage!=="Delivered")actions=button("Delegate to agents","delegate")+button(steps[stages.indexOf(o.stage)],"advance")+button("Place on hold","hold","secondary");
  const metric=(label,value)=>'<div><small>'+label+'</small><b>'+esc(value)+'</b></div>';
  return '<a class="crumb-back" href="#orders">← My orders</a>'+heading("Retailer order",o.customer,o.id+" · "+time(o.created),stateTag(o))+
    decisionPanel(o)+evidencePanel(o)+'<div class="detail-grid stack">'+panel("Fulfillment",'<div class="pad">'+(o.hold?'<p class="notice">On hold · '+esc(o.hold)+'</p>':'')+'<div class="metrics">'+metric("Control",o.agent_phase?"Agent · virtual":"Operator")+metric("SKU",o.sku)+metric("Ordered",o.qty)+metric("Reserved",o.reserved)+metric("Build quantity",o.build)+'</div><p>Current stage · <b>'+esc(o.stage)+'</b></p>'+(o.tracking?'<p>Dispatch reference · '+esc(o.tracking)+'</p>':'')+'<div class="row-actions">'+actions+'</div></div>')+
    panel("Material allocations",allocations.length?table(["Supplier","Units","Cost"],allocations.map(p=>[esc(p.supplier),num(p.qty),money(p.qty*p.cents)]))+'<div class="pad">Procurement total · <b>'+money(cost)+'</b></div>':empty("No purchased material","Allocations appear when the factory sources a shortfall."))+'</div><div class="stack">'+panel("Order history",events(db.events.filter(e=>e.order_id===id)))+'</div>';
}
function inventory(){
  return heading("Warehouse","Inventory","Manage finished stock available for allocation.",button("＋  Add product","product"))+panel("Product balances",db.products.length?table(["SKU","Product","Available","Reserved",""],db.products.map(p=>['<span class="mono">'+esc(p.sku)+'</span>',esc(p.name),num(p.stock),num(db.orders.filter(o=>o.sku===p.sku).reduce((s,o)=>s+o.reserved,0)),button("Receive stock","receive","secondary",'data-sku="'+esc(p.sku)+'"')])):empty("Register your first product","Enter a SKU, product name and the finished units on hand."))+
    panel("Inventory activity",events(db.events.filter(e=>!e.order_id&&e.recipient==="Warehouse").slice(0,20)));
}
function suppliers(){
  return heading("Procurement","Supplier offers","Maintain the material quantities and terms available to the factory.",button("＋  Add offer","offer"))+
    panel("Sourcing offers",db.offers.length?table(["Supplier","SKU","Free material","Unit price","Lead time","Reliability",""],db.offers.map(o=>[esc(o.supplier),esc(o.sku),num(o.available),money(o.cents),o.days+" days",o.reliability+"%",button("Edit","offer","secondary",'data-offer="'+o.id+'"')])):empty("No sourcing offers","Add an offer for a registered SKU. The factory compares price, lead time and reliability when stock is short."));
}
function route(){const [key,id]=location.hash.slice(1).split("/");return [Object.hasOwn(routes,key)?key:"overview",id];}
function render(){
  if(!db)return;
  const [key,id]=route();
  $("#crumb").textContent=routes[key];
  document.querySelectorAll("nav a").forEach(a=>{const active=a.hash==="#"+key;a.classList.toggle("active",active);if(active)a.setAttribute("aria-current","page");else a.removeAttribute("aria-current");});
  resizeMap?.disconnect();
  const pages={overview,orders:id?()=>orderDetail(id):orderDesk,inventory,suppliers};
  const expanded=view.dataset.orderId===id && view.querySelector(".rankings")?.open;
  const sameOrder = Boolean(id && view.dataset.orderId === id);
  const openPlans=sameOrder ? [...view.querySelectorAll(".plan-toggle[aria-expanded=true]")].map(b=>b.dataset.rank) : [];
  const openEvidence = sameOrder ? [...view.querySelectorAll(".evidence[open]")].map(el=>el.dataset.details) : [];
  const input = document.activeElement;
  const selection = sameOrder && input?.id === "route-question" ? [input.selectionStart,input.selectionEnd] : null;
  view.innerHTML=pages[key]();
  for (const section of view.querySelectorAll(".evidence")) section.open=openEvidence.includes(section.dataset.details);
  if (selection && $("#route-question")) {
    $("#route-question").focus({preventScroll:true});
    $("#route-question").setSelectionRange(...selection);
  }
  view.dataset.orderId=id || "";
  for(const rank of openPlans){
    const button=view.querySelector('.plan-toggle[data-rank="'+rank+'"]');
    if(button)togglePlanDetails(button,true);
  }
  if(expanded && view.querySelector(".rankings"))view.querySelector(".rankings").open=true;
  const canvas=$("#network");
  if(canvas){attachNetwork(canvas);}
}
function signal(online){$("#connection").textContent=online?"Workspace online":"Disconnected";$("#connection").classList.toggle("off",!online);}
async function request(url,data){
  const options=data?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)}:{};
  const response=await fetch(url,{...options,cache:"no-store"});
  const result=await response.json();
  if(!response.ok)throw new Error(result.error||"Request failed.");
  return result;
}
async function refresh(){
  const version=++refreshVersion;
  try{const next=await request("/api/state");if(version!==refreshVersion)return;db=next;signal(true);
    if(feedCursor===null)feedCursor=db.events[0]?.seq||0;
    if(!modal.open && !["search","filter"].includes(document.activeElement?.id))render();
    else if(!view.querySelector("form,section"))render();
  }
  catch(e){signal(false);if(!db)view.innerHTML=panel("Workspace unavailable",'<div class="pad">Start the workspace using Launch.cmd, then '+button("Retry","refresh","secondary")+'</div>');else notify("Connection lost. Refresh to reconnect.");}
}
function notify(text){const toast=$("#toast");toast.textContent=text;toast.hidden=false;clearTimeout(notify.timer);notify.timer=setTimeout(()=>toast.hidden=true,4500);}
const field=(key,label,type="text",value="",attrs="")=>'<div class="field"><label for="f-'+key+'">'+label+'</label><input id="f-'+key+'" name="'+key+'" type="'+type+'" value="'+esc(value)+'" required '+attrs+'></div>';
const whole=(key,label,value=0,min=0,max=1000000)=>field(key,label,"number",value,'step="1" min="'+min+'" max="'+max+'"');
const skuSelect=(selected="",locked=false)=>'<div class="field"><label for="f-sku">Product</label><select id="f-sku" name="sku" required>'+db.products.filter(p=>!locked||p.sku===selected).map(p=>'<option value="'+esc(p.sku)+'" '+(p.sku===selected?"selected":"")+'>'+esc(p.name)+' · '+esc(p.sku)+'</option>').join("")+'</select></div>';
function openForm(action,target){
  if(action==="offer"&&!db.products.length){location.hash="inventory";notify("Register a product first.");action="product";}
  editing={action};retryRequest=null;
  let title,html,save;
  if(action==="delegate"){const o=db.orders.find(o=>o.id===route()[1]);editing.order=o.id;editing.expected=o.stage;title="Delegate this order";save="Start agents";html="<p>Agents will use this order’s allocated stock and record the remaining handoffs as virtual fulfillment.</p>";}
  if(action==="product"){title="Register product";save="Add product";html=field("sku","SKU","text","","maxlength=40")+field("name","Product name","text","","maxlength=100")+whole("quantity","Opening finished stock");}
  if(action==="receive"){title="Receive finished stock";save="Post receipt";html=skuSelect(target.dataset.sku,true)+whole("quantity","Units received",1,1);}
  if(action==="order"){
    title="Place a retailer order";save="Find best route";editing.autonomous=true;
    const catalog='<div class="field"><label for="f-product">Product</label><select name="product_choice" id="f-product"><option value="managed">Desk lamp · agent-managed supply</option>'+db.products.map(p=>'<option value="sku:'+esc(p.sku)+'">'+esc(p.name)+' · '+esc(p.sku)+'</option>').join("")+'</select></div>';
    html=field("customer","Retailer / store","text",storeName,"maxlength=100")+catalog+whole("quantity","Units ordered",12,1)+preferenceFields();
  }
  if(action==="offer"){
    const o=db.offers.find(x=>x.id===Number(target.dataset.offer));
    title=o?"Edit supplier terms":"Add supplier offer";save="Save offer";
    html=field("supplier","Supplier name","text",o?.supplier||"",o?"readonly":"maxlength=100")+skuSelect(o?.sku,!!o)+whole("available","Free material units (excludes allocations)",o?.available??0)+field("price","Price per material unit (USD)","number",o?(o.cents/100).toFixed(2):"","min=.01 max=1000000 step=.01")+whole("days","Lead time in days",o?.days??1,1,1000)+whole("reliability","Reliability (%)",o?.reliability??100,0,100);
  }
  if(["advance","hold","release"].includes(action)){
    const order=db.orders.find(o=>o.id===route()[1]);if(!order)return;
    editing.order=order.id;editing.expected=order.stage;
    title=action==="hold"?"Place order on hold":action==="release"?"Resolve order hold":steps[stages.indexOf(order.stage)];
    save=action==="advance"&&order.stage===stages[0]?"Retry planning":"Confirm";
    html='<p class="muted">'+esc(order.id)+' · '+esc(order.customer)+' · '+num(order.qty)+' units</p>';
    if(action==="hold"||action==="release")html+=field("note",action==="hold"?"Issue or reason":"Resolution","text","","maxlength=300");
    else if(order.stage===stages[4])html+=field("tracking","Dispatch reference","text","","maxlength=100");
    else html+='<p>'+esc(({"Awaiting stock":"Recheck finished stock and supplier availability.","Awaiting materials":"Confirm that all allocated materials have physically reached the factory.","In production":"Confirm the factory has completed the required units.","Awaiting warehouse receipt":"Confirm the finished units have arrived at the warehouse.","In transit":"Confirm the retailer has received the full order."})[order.stage])+'</p>';
  }
  $("#modal-title").textContent=title;$("#fields").innerHTML=html;$("#save").textContent=save;$("#form-error").textContent="";if(action==="order"){
    const key=Object.keys(db.profiles||{}).find(sameStore);
    if(key)populateWeights(db.profiles[key]);
  }
  modal.showModal();
}
document.addEventListener("click",async e=>{
  const f=e.target.closest("[data-filter]");if(f){filter=f.dataset.filter;search="";}
  const target=e.target.closest("[data-do]");
  if(e.target.closest('[data-market-orders] a[href^="#orders/"]')){
    selectMarket();
  }
  if(target && ["market_start","market_stop"].includes(target.dataset.do)){
    target.disabled=true;
    try{
      await request("/api/commands",{action:target.dataset.do,request_id:crypto.randomUUID()});
      if(target.dataset.do==="market_start")selectMarket();
      await refresh();
    }catch(error){notify(error.message);target.disabled=false;}
    return;
  }
  if(target){if(target.dataset.do==="refresh")refresh();else openForm(target.dataset.do,target);}
  if(e.target.closest(".close")&&!busy)modal.close();
});
view.addEventListener("change",e=>{if(e.target.id==="store-switch"){storeName=e.target.value;localStorage.setItem("supplychain-retailer",storeName);flight=null;flightQueue=[];latestMessage=null;render();}});
form.addEventListener("input",e=>{if(["cost","speed","reliability"].includes(e.target.name))weightSummary();});
form.addEventListener("change",e=>{
  if(e.target.id==="priority-preset" && priorityPresets[e.target.value])populateWeights(priorityPresets[e.target.value]);
  if(e.target.name==="customer" && $("#priority-preset")){
    const key=Object.keys(db.profiles||{}).find(k=>k.toLowerCase()===e.target.value.trim().toLowerCase());
    if(key)populateWeights(db.profiles[key]);
  }
});
modal.addEventListener("cancel",e=>{if(busy)e.preventDefault();});
form.addEventListener("submit",async e=>{
  e.preventDefault();if(busy)return;
  const data={...editing,...Object.fromEntries(new FormData(form))};
  ["quantity","available","days","reliability"].forEach(k=>{if(k in data)data[k]=Number(data[k]);});
  if("price" in data){data.cents=Math.round(Number(data.price)*100);delete data.price;}
  if(data.action==="order"){
    if(data.product_choice==="managed"){data.action="agent_run";delete data.autonomous;}
    else data.sku=data.product_choice.slice(4);
    delete data.product_choice;
    data.preferences=weightSummary();
    if(Object.values(data.preferences).reduce((sum,n)=>sum+n,0)!==100){$("#form-error").textContent="The three weights must total 100%.";return;}
    for(const k of Object.keys(data.preferences))delete data[k];
  }
  const fingerprint=JSON.stringify(data);
  if(retryRequest?.fingerprint!==fingerprint)retryRequest={fingerprint,id:crypto.randomUUID()};
  data.request_id=retryRequest.id;
  busy=true;$("#save").disabled=true;$("#form-error").textContent="";
  try{
    const result=await request("/api/commands",data);modal.close();
    if(data.customer){storeName=data.customer.trim();localStorage.setItem("supplychain-retailer",storeName);}
    await refresh();
    if(result.order)location.hash="orders/"+result.order;
    notify("Saved to workspace.");
  }catch(err){$("#form-error").textContent=err.message;await refresh();}
  finally{busy=false;$("#save").disabled=false;}
});
view.addEventListener("click", e=>{
  const button=e.target.closest(".plan-row")?.querySelector(".plan-toggle");
  if(button && (e.target.closest("button") || !window.getSelection()?.toString())){
    togglePlanDetails(button,button.getAttribute("aria-expanded")!=="true");
  }
});
view.addEventListener("input",e=>{
  if(e.target.id==="route-question"){
    const id=e.target.form.dataset.order;
    const state=routeQuestions.get(id)||{};
    state.draft=e.target.value;
    routeQuestions.set(id,state);
  }
  if(e.target.id==="search"){search=e.target.value;$("#order-results").innerHTML=orderTable(filteredOrders());}});
view.addEventListener("change",e=>{if(e.target.id==="filter"){filter=e.target.value;$("#order-results").innerHTML=orderTable(filteredOrders());}});
view.addEventListener("submit",async e=>{
  if(e.target.id==="route-ask"){e.preventDefault();await askRoute(e.target);return;}

});
window.addEventListener("hashchange",()=>{render();window.scrollTo(0,0);});
window.addEventListener("focus",()=>{if(!modal.open&&!["INPUT","TEXTAREA","SELECT"].includes(document.activeElement?.tagName))refresh();});
let refreshVersion=0, feedCursor=null;
view.innerHTML='<p class="loading">Connecting to workspace…</p>';refresh();
