"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const forecast=require("./web/forecasting");
const insights=require("./web/insights");
test("shared forecast feeds five agent views without double-counting free warehouse stock",()=>{
  const result=forecast.plan(30,3,true);
  assert.equal(result.quantity,138);
  for(const role of Object.keys(insights.roles)){
    const p=insights.roleProjection(result,role,30,25,100);
    assert.equal(p.quantity,138);assert.equal(p.production,113);assert.equal(p.release,85);assert.equal(p.shortage,88);
    assert.equal(p.points.at(-1).lot,138);assert.equal(p.points.at(-1).production,113);
  }
  assert.equal(insights.roleProjection(result,"factory",30,200,100).production,0);
});
test("forecast evaluation is chronological and supports shorter operational histories",()=>{
  assert.equal(forecast.evaluate(forecast.demand)[0].samples,28);
  assert.deepEqual(forecast.evaluate([1,2,3]),[]);
  const metrics=forecast.evaluate(Array.from({length:21},(_,i)=>30+i));
  assert.equal(metrics.length,4);assert.equal(metrics[0].samples,7);
  assert.ok(metrics.every(m=>Number.isFinite(m.mae)&&Number.isFinite(m.rmse)));
});
test("prediction scenario changes release and quantity without claiming a learned surge",()=>{
  const normal=forecast.plan(30,3,false),surge=forecast.plan(30,3,true);
  assert.equal(normal.quantity,14);assert.equal(normal.orderBy,87);
  assert.equal(surge.quantity,138);assert.equal(surge.orderBy,85);
});
test("each agent has a distinct objective explanation, constraints and KPIs",()=>{
  assert.deepEqual(Object.keys(insights.objectiveDesign),Object.keys(insights.roles));
  for(const design of Object.values(insights.objectiveDesign)){
    assert.ok(design.symbols.length>=3 && design.inputs.length>=3 && design.constraints.length>=3);
    assert.ok(design.metrics.length>=3 && design.example.calculation);
  }
});
test("coordinator score breakdown reproduces the routing normalization",()=>{
  const parts=insights.objectiveContributions({weights:{cost:40,speed:35,reliability:25},ranked:[
    {cost:120,speed:2,reliability:99},{cost:100,speed:2,reliability:95},{cost:200,speed:2,reliability:100}
  ]});
  assert.deepEqual(parts.map(p=>p.benefit),[.8,1,.8]);
  assert.equal(parts.reduce((s,p)=>s+p.contribution,0),87);
  assert.deepEqual(insights.objectiveContributions(null),[]);
});
test("offer evidence uses recorded objectives and does not invent older values",()=>{
  const bids=[{role:"Warehouse",name:"A",accepted:true,objective_value:-576},{role:"Warehouse",name:"B",accepted:true},{role:"Warehouse",name:"C",accepted:false,objective_value:-77},{role:"Factory",name:"F",accepted:true,objective_value:2880}];
  assert.deepEqual(insights.objectiveOffers(bids,"Warehouse").map(b=>b.displayObjective),[576,null]);
  assert.equal(insights.objectiveOffers(bids,"Factory","F")[0].displayObjective,2880);
  assert.deepEqual(insights.objectiveOffers(bids,"Factory","Other"),[]);
});
test("objective panels render ledger evidence for every agent and empty-state examples",()=>{
  const vm=require("node:vm"),fs=require("node:fs");
  const source=fs.readFileSync("web/index.html","utf8");
  const objective=source.slice(source.indexOf("const objectiveSelection="),source.indexOf("const selectedProvider={}"));
  const order={id:"O1",sku:"Test",qty:12,reserved:3,build:9,stage:"Awarded"};
  const decision={weights:{cost:40,speed:35,reliability:25},ranked:[{cost:1200,speed:2,reliability:99,score:100,factory:"F",warehouse:"W"}]};
  const bids=[{role:"Supplier",name:"S",unit:110,qty:9,award_probability:.9,objective_value:891,accepted:true,won:9},
    {role:"Factory",name:"F",qty:9,price:990,cost:585,award_probability:.8,objective_value:324,accepted:true,won:9},
    {role:"Warehouse",name:"W",qty:12,price:1020,cost:576,award_probability:.95,objective_value:-576,accepted:true,won:12}];
  const db={orders:[order],decisions:{O1:decision},bid_history:{O1:bids}};
  const ctx=vm.createContext({SupplyInsights:insights,db,myOrders:()=>db.orders,esc:x=>String(x??""),money:x=>"$"+(x/100).toFixed(2),num:String,table:()=>"<table></table>"});
  vm.runInContext(objective,ctx);
  for(const role of Object.keys(insights.roles)){
    const html=vm.runInContext("objectivePanel("+JSON.stringify(role)+")",ctx);
    assert.match(html,/Ledger/);assert.match(html,/Evaluation KPIs/);assert.match(html,/Inspect order/);
    assert.doesNotMatch(html,/undefined|NaN/);
  }
  db.orders=[];
  for(const role of Object.keys(insights.roles))assert.match(vm.runInContext("objectivePanel("+JSON.stringify(role)+")",ctx),/Illustrative worked example/);
});
test("what-if route priorities re-rank the same feasible plans without mutating recorded scores",()=>{
 const plans=[{plan_number:1,cost:100,speed:6,reliability:92,score:50},{plan_number:2,cost:200,speed:2,reliability:98,score:40}];
 const cheap=insights.previewRoutes(plans,{cost:100,speed:0,reliability:0});
 const fast=insights.previewRoutes(plans,{cost:0,speed:100,reliability:0});
 const weighted=insights.previewRoutes(plans,{cost:1,speed:1,reliability:1});
 assert.equal(cheap.ranked[0].plan_number,1);assert.equal(fast.ranked[0].plan_number,2);
 assert.equal(Object.values(weighted.weights).reduce((a,b)=>a+b),100);
 assert.equal(plans[0].score,50);assert.equal(insights.previewRoutes(plans,{cost:0,speed:0,reliability:0}),null);
});
test("local agent what-if previews apply the corresponding objective and constraints",()=>{
 const retail=insights.objectivePreview("overview",{stock:30,demand:8,receipt:10,lead:2});
 assert.deepEqual(retail.balances,[22,14,16,8,0,-8,-16]);assert.equal(retail.quantity,16);assert.equal(retail.first,6);assert.equal(retail.release,4);
 assert.equal(insights.objectivePreview("supplier",{price:11,qty:8,chance:90}).value,7920);
 assert.equal(insights.objectivePreview("factory",{quote:88,cost:52,chance:80}).value,2880);
 assert.equal(insights.objectivePreview("factory",{quote:10,cost:20,chance:80}).feasible,false);
 assert.equal(insights.objectivePreview("warehouse",{rate:.85,qty:12,days:1}).value,576);
});
test("balanced what-if matches the benchmark ranking and preserves non-retailer utilities",()=>{
 const R=require("./web/route-ranking");
 const f=R.defaults.Factory.map(o=>R.service("Factory",o,8));
 const w=R.defaults.Warehouse.map(o=>R.service("Warehouse",o,12));
 const s=[R.supplierQuote({id:1,supplier:"A",available:10,cents:100,days:2,reliability:98},8),R.supplierQuote({id:2,supplier:"B",available:10,cents:180,days:1,reliability:99},8)];
 const weights={cost:40,speed:35,reliability:25};
 const plans=R.rank([...s,...f,...w],8,weights);
 const preview=insights.previewRoutes(plans,weights);
 assert.deepEqual(preview.ranked.map(p=>p.plan_number),plans.map(p=>p.plan_number));
 for(const p of preview.ranked){
  const recorded=plans.find(o=>o.plan_number===p.plan_number);
  assert.ok(Math.abs(p.score-recorded.score)<1e-7);
  assert.equal(p.agent_utilities.supplier,recorded.agent_utilities.supplier);
  assert.equal(p.agent_utilities.factory,recorded.agent_utilities.factory);
  assert.equal(p.agent_utilities.warehouse,recorded.agent_utilities.warehouse);
 }
});
test("retired configuration orders are hidden without altering records or current pending orders",()=>{
 const old={historical_configuration:true,ranked:[]},pending={ranked:[]},awarded={ranked:[{cost:0,speed:0,score:100,factory:"From stock",warehouse:"Warehouse A"}]};
 const raw={decisions:{old,pending,awarded},orders:[{id:"old"},{id:"pending"},{id:"awarded"}],
  events:[{order_id:"old"},{order_id:"pending"},{order_id:null}],purchases:[{order_id:"old"},{order_id:"awarded"}],
  bid_history:{old:[],awarded:[]},reviews:{old:{},awarded:{}},market:{orders:["old","pending"],activity:[{order_id:"old"},{order_id:null}],shelves:[{shelf:3}]}};
 const current=insights.currentWorkspace(raw);
 assert.deepEqual(current.orders.map(o=>o.id),["pending","awarded"]);
 assert.deepEqual(current.events.map(e=>e.order_id),["pending",null]);assert.equal(current.purchases.length,1);
 assert.deepEqual(Object.keys(current.decisions),["pending","awarded"]);
 assert.equal(current.market.shelves,raw.market.shelves);assert.deepEqual(current.market.orders,["pending"]);
 assert.equal(raw.orders.length,3);assert.equal(raw.events.length,3);
 assert.equal(insights.hasRecordedContract(old),false);assert.equal(insights.hasRecordedContract(pending),false);
 assert.equal(insights.hasRecordedContract(awarded),true);assert.equal(insights.hasRecordedContract({ranked:[{cost:2}]}),false);
});
test("all provider dashboards render with stock and bid history after summary removal",()=>{
 const fs=require("node:fs"),vm=require("node:vm"),html=fs.readFileSync("web/index.html","utf8");
 const start=html.indexOf("function agentView("),end=html.indexOf("\nfunction ",start+15);
 const fixture={orders:[{id:"O1",sku:"KIT",reserved:2,stage:"Delivered"}],reservedBySku:{KIT:5},products:[{sku:"KIT",name:"Kit",stock:20}],offers:[{id:1,supplier:"S",sku:"KIT",available:8,cents:100,days:1,reliability:99}],decisions:{},bid_history:{O1:[{role:"Warehouse",name:"W",accepted:true,price:10,cost:6,profit:4,qty:2,won:2,days:1}]},services:{Factory:[{name:"F",rate:20,batch:80,days:1,reliability:99}],Warehouse:[{name:"W",rate:10,batch:80,days:1,reliability:99}]},market:{running:false}};
 const ctx=vm.createContext({db:fixture,routes:{supplier:"Supplier",factory:"Factory",warehouse:"Warehouse",coordinator:"Coordinator"},roleObjectives:{},selectedProvider:{},esc:String,money:String,button:String,choose:()=>"choose",heading:()=>"heading",objectivePanel:()=>"objective",panel:(title,body)=>title+" "+body,table:(headers,rows)=>JSON.stringify(rows),empty:()=>"",stateTag:()=>"Delivered",startHint:()=>"",supplyNetwork:()=>"",SupplyInsights:insights});
 vm.runInContext(html.slice(start,end),ctx);
 for(const key of ["supplier","factory","warehouse","coordinator"]){
  const result=vm.runInContext('agentView('+JSON.stringify(key)+')',ctx);assert.ok(result.includes("objective"));
  if(key==="warehouse"){assert.ok(result.includes("Bid history"));assert.ok(!result.includes("Shared warehouse inventory"));}
  assert.ok(!result.includes("Available materials"));assert.ok(!result.includes("Service terms"));
 }
 const state=insights.currentWorkspace({orders:[{id:"old",sku:"KIT",reserved:3},{id:"current",sku:"KIT",reserved:2}],decisions:{old:{historical_configuration:true}}});
 assert.equal(state.reservedBySku.KIT,5);
});
