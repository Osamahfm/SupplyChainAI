"use strict";
const {test}=require("node:test"),assert=require("node:assert/strict"),fs=require("node:fs"),vm=require("node:vm");
const forecast=require("./web/forecasting"),insights=require("./web/insights");
test("forecast benchmark renders three views, selected day, and all five perspectives",()=>{
 const page=fs.readFileSync("web/Forecast.html","utf8"),source=page.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
 const canvasContext=new Proxy({}, {get:(obj,k)=>k in obj?obj[k]:()=>{},set:(obj,k,v)=>{obj[k]=v;return true}});
 class Node{
  constructor(){this.clientWidth=980;this.clientHeight=290;this.value="";this.style={setProperty(){}};this.listeners={};this.options=[];this.dataset={};this.attrs={};}
  getContext(){return canvasContext;} addEventListener(k,fn){this.listeners[k]=fn;} setAttribute(k,v){this.attrs[k]=v;} replaceChildren(...children){this.children=children;} querySelectorAll(){return [];} insertAdjacentHTML(where,html){this.innerHTML=html;} getBoundingClientRect(){return {left:0};} click(){this.clicked=true;}
 }
 const nodes=new Map(),el=id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id)};
 el("perspective").options=Object.keys(insights.roles).map(value=>({value}));el("perspective").value="overview";
 const modes=["flow","gap","stock"].map(mode=>{const b=new Node();b.dataset.mode=mode;return b;});
 const document={getElementById:el,querySelectorAll:()=>modes,createElement:()=>new Node()};
 const ctx=vm.createContext({document,window:{devicePixelRatio:1},location:{search:""},URLSearchParams,URL,Blob,setTimeout,ResizeObserver:class{observe(){}},SupplyForecast:forecast,SupplyInsights:{...insights,draw(){}}});
 vm.runInContext(source,ctx);
 assert.match(el("forecast-notice").textContent,/day 90/i);
 assert.match(el("forecast-summary").innerHTML,/Ending stock balance/);
 assert.match(el("day-details").innerHTML,/Shortage/);
 for(const m of modes){m.listeners.click();assert.equal(m.attrs["aria-pressed"],"true");assert.ok(el("chart-explanation").textContent.includes("Backtest MAE"));}
 el("forecast-day").listeners.change({target:{value:"85"}});assert.match(el("day-details").innerHTML,/Stock grows/);
 el("forecast-day").listeners.change({target:{value:"90"}});assert.match(el("day-details").innerHTML,/Shortage/);
 for(const key of Object.keys(insights.roles)){el("perspective").value=key;el("perspective").listeners.change();assert.equal(el("role-formula").textContent,insights.roles[key].formula);}
 assert.ok(!page.includes("RecoveryLab.html"));
});
