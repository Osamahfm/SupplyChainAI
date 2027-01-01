"use strict";
const {test}=require("node:test");
const assert=require("node:assert/strict");
const vm=require("node:vm"),fs=require("node:fs");
const html=fs.readFileSync("web/index.html","utf8");
const moduleSource=html.match(/<script id="workspace-tabs-module">([\s\S]*?)<\/script>/)[1];
const sandbox={module:{exports:{}},URL,URLSearchParams};vm.runInNewContext(moduleSource,sandbox);const tabs=sandbox.module.exports;
const base="http://127.0.0.1:8768/index.html#coordinator";
test("evaluation and planning use dashboard routes while retaining role parameters",()=>{
  assert.equal(tabs.source("#evaluation"),"Evaluation.html");
  assert.equal(tabs.source("#withdrawal"),"WithdrawalBenchmark.html");
  assert.equal(tabs.source("#forecast?role=supplier"),"Forecast.html?role=supplier");
  assert.equal(tabs.source("#planning?role=factory"),"Planning.html?role=factory");
  assert.deepEqual(JSON.parse(JSON.stringify(tabs.parse("#orders/SC-123"))),{key:"orders",id:"SC-123",query:""});
  assert.equal(tabs.source("#trace/SC-123"),null);
});
test("embedded navigation returns to dashboard and preserves planned order parameters",()=>{
  const child="http://127.0.0.1:8768/Forecast.html";
  const route=tabs.destination("RecoveryLab.html?quantity=14&due=87#planned-order",child,base);
  assert.equal(tabs.source(route),"RecoveryLab.html?quantity=14&due=87#planned-order");
  assert.equal(tabs.destination("index.html#orders/SC-123",child,base),"#orders/SC-123");
  assert.equal(tabs.destination("reports/withdrawal-baseline-2027-01-01.html",child,base),"#baseline");
  assert.equal(tabs.destination("https://example.com/",child,base),null);
  assert.equal(tabs.destination("#chart",child,base),null);
});
test("active workspace stays mounted during polling and across sidebar navigation",()=>{
  const host={hidden:true,children:[],ownerDocument:{createElement:()=>({hidden:false,addEventListener(){}})},append(f){this.children.push(f)}};
  const controller=tabs.create(host,base,()=>{});
  controller.show("#forecast","Forecast");
  const frame=host.children[0];frame.exampleInput="saved user state";
  controller.show("#forecast","Forecast");assert.equal(host.children.length,1);
  controller.show("#evaluation","Evaluation");assert.equal(frame.hidden,true);
  controller.hide();assert.equal(host.hidden,true);
  controller.show("#forecast","Forecast");
  assert.equal(host.children.length,2);assert.equal(frame.hidden,false);assert.equal(frame.exampleInput,"saved user state");
});
