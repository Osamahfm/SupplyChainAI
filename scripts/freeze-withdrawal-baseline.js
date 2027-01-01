"use strict";

const fs = require("node:fs");
const path = require("node:path");
const benchmark = require("../web/withdrawal-benchmark.js");

const number = new Intl.NumberFormat("en-US", {maximumFractionDigits:2});
const dollars = new Intl.NumberFormat("en-US", {style:"currency",currency:"USD"});
const format = value => value == null ? "—" : number.format(value);
const money = value => value == null ? "—" : dollars.format(value/100);
const esc = value => String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const series = [
  {id:"fixed",name:"Fixed sourcing",color:"#366dd2"},
  {id:"negotiation",name:"Negotiation baseline",color:"#167860"},
  {id:"tuned",name:"Tuned negotiation",color:"#a75d16"},
];

function table(headers,rows) {
  return '<div class="scroll"><table><thead><tr>'+
    headers.map(value=>'<th scope="col">'+esc(value)+'</th>').join("")+
    '</tr></thead><tbody>'+rows.map(([label,...values])=>'<tr><th scope="row">'+esc(label)+'</th>'+
      values.map(value=>'<td>'+esc(value)+'</td>').join("")+'</tr>').join("")+'</tbody></table></div>';
}

function barChart(title,unit,values,formatValue=format,maximum=Math.max(...values.map(value=>value??0))) {
  return '<figure><figcaption>'+esc(title)+'</figcaption><p>'+esc(unit)+'</p>'+
    series.map((entry,i)=>{
      const value=values[i], width=maximum?100*(value??0)/maximum:0;
      return '<div class="label"><span>'+entry.name+'</span><strong>'+esc(formatValue(value))+'</strong></div>'+
        '<div class="track" aria-hidden="true"><div style="width:'+width.toFixed(3)+'%;background:'+entry.color+'"></div></div>';
    }).join("")+'</figure>';
}

function render(captured, run) {
  const date=captured.slice(0,10);
  const results=series.map(entry=>benchmark.summarize(run.rows.filter(row=>row.series===entry.id)));
  const values = field => results.map(result=>result[field]);
  const formatted = (field,formatter=format) => values(field).map(formatter);
  const weights = setting => ["cost","speed","reliability"].map(key=>setting.weights[key]+"%").join(" / ");
  const csv = Buffer.from(benchmark.csv(run)).toString("base64");
  const metricTable=table(["Matched holdout KPI",...series.map(entry=>entry.name)],[
    ["Cases",...formatted("count")],
    ["Units received / requested",...results.map(x=>x.received+" / "+x.requested)],
    ["Full on-time orders / orders due",...results.map(x=>x.fullOnTime+" / "+x.count)],
    ["Late orders",...formatted("lateOrders")],
    ["Unfilled units / orders",...results.map(x=>x.unfilled+" / "+x.unfilledOrders)],
    ["Recovered orders / timeouts",...results.map(x=>x.recovered+" / "+x.timedOut)],
    ["Median recovery (min; recovered cases)",...results.map(x=>format(x.recoveryMedian)+"; n="+x.recovered)],
    ["Median lead (hours; fulfilled orders)",...results.map(x=>format(x.leadMedian)+"; n="+x.filled)],
    ["Procurement cost per received unit",...formatted("costPerUnit",money)],
    ["Total route spend per fulfilled order",...formatted("spendPerFilled",money)],
    ["Mean stockout hours per case",...formatted("stockout")],
    ["Mean shelf inventory (units)",...formatted("averageInventory")],
  ]);
  const settingTable=table(["Development setting","Window (min)","Cost / time / reliability","Delivered","On time","Stockout hours / case","Total route spend"],
    run.tuned.map(({setting,summary:s})=>[setting.name+(setting===run.winner?" · selected":""),setting.window,weights(setting),
      s.filled,s.fullOnTime,format(s.stockout),money(s.totalCost)]));
  const scenarioTable=table(["Scenario","Fixed recovered / total","Negotiation recovered / total","Tuned recovered / total"],
    benchmark.scenarios.map(scenario=>[scenario.name,...series.map(entry=>{
      const rows=run.rows.filter(row=>row.scenario===scenario.id&&row.series===entry.id);
      return rows.filter(row=>row.recovery!=null).length+" / "+rows.length;
    })]));
  const charts=[
    barChart("Units received","Units with matched demand of "+results[0].requested+" per policy",values("received"),format,results[0].requested),
    barChart("Full on-time orders","Orders delivered by the original modeled deadline",values("fullOnTime"),format,results[0].count),
    barChart("Recovery time","Median modeled minutes among successful replacements",values("recoveryMedian"),format,benchmark.cutoff),
    barChart("Stockout exposure","Mean shelf stockout hours per case",values("stockout"),format,benchmark.horizon),
    barChart("Average inventory","Mean shelf units per case",values("averageInventory")),
    barChart("Cost per fulfilled order","Procurement, production and handling, USD",values("spendPerFilled"),money),
  ].join("");
  return `<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>SupplyChainAI · Withdrawal baseline ${date}</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f5f4;color:#142b2a;font:15px/1.55 "Segoe UI",sans-serif}
main{max-width:1150px;margin:auto;padding:22px clamp(14px,4vw,42px)}h1{font-size:clamp(28px,5vw,47px);line-height:1.12;margin:4px 0 12px}
h2{font-size:21px;margin:0 0 10px}p{margin:8px 0 12px}a{color:#16644f}.muted{color:#415a58}
section{background:white;border:1px solid #cfdbd8;border-radius:10px;padding:16px;margin:16px 0}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:12px}
figure{margin:0;border:1px solid #d6e1de;border-radius:8px;padding:13px;background:#fafcfb}
figcaption{font-weight:700}.label{display:flex;justify-content:space-between;gap:8px;font-size:13px;margin:6px 0 3px}
.track{background:#e5eeeb;border-radius:5px;height:8px;overflow:hidden}.track div{height:100%}
.scroll{overflow-x:auto}table{width:100%;text-align:left;border-collapse:collapse;font-variant-numeric:tabular-nums}
th,td{padding:7px 10px;border-bottom:1px solid #d8e2df}thead th{font-size:13px}tbody th{font-weight:550}
@media print{body{background:#fff}main{padding:0}section,figure{break-inside:avoid}.track{print-color-adjust:exact}}
</style></head><body><main>
<h1>Supplier withdrawal baseline</h1>
<p class="muted">SupplyChainAI · Captured ${esc(captured)} · 60 matched holdout orders per policy</p>
<p><a download="withdrawal-baseline-${date}.csv" href="data:text/csv;charset=utf-8;base64,${csv}">Download frozen trial CSV</a></p>
<section><h2>Settings and selection</h2>
<p>Development seed ${benchmark.development.seed}, ${benchmark.development.perScenario} cases per scenario. Holdout seed ${benchmark.validation.seed}, ${benchmark.validation.perScenario} cases per scenario. The six scenarios produce 36 development and 60 holdout cases.</p>
<p>The incumbent withdraws ${benchmark.withdrawalMinute} modeled minutes after acceptance. The timeout is ${benchmark.cutoff} minutes and the shelf horizon is ${benchmark.horizon} hours. Both policies use the same demand, inventory and initial commitment. Fixed sourcing waits for the incumbent. Negotiation can use any eligible supplier.</p>
<p>Baseline weights are ${weights(benchmark.baseline)} for cost, time and reliability. The baseline bid window is ${benchmark.baseline.window} minutes. The selected setting is ${run.winner.name}, with ${weights(run.winner)} weights and a ${run.winner.window}-minute window. Selection compares completed orders, on-time orders, stockout hours and route cost on development cases.</p>
${settingTable}</section>
<section><h2>Holdout KPI graphs</h2><div class="charts">${charts}</div></section>
<section><h2>Matched results</h2><p>Recovery and lead medians exclude cases without a successful replacement or delivery, respectively. Times and charges are modeled.</p>${metricTable}</section>
<section><h2>Recovery by scenario</h2>${scenarioTable}</section>
</main></body></html>`;
}

if (require.main===module) {
  const directory=process.argv[2] || path.join(__dirname,"..","web","reports");
  const captured=new Date().toISOString();
  const report=path.join(directory,"withdrawal-baseline-"+captured.slice(0,10)+".html");
  fs.mkdirSync(directory,{recursive:true});
  fs.writeFileSync(report,render(captured,benchmark.evaluate()),{flag:"wx"});
  console.log(report);
}

module.exports = {render};
