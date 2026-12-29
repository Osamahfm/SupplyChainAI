"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const forecast = require("./web/forecasting.js");

const today = "2026-12-29";
const start = Date.parse(today+"T00:00:00Z");
const history = Array.from({length:21},(_,i)=>({
  day:new Date(start-(21-i)*86400000).toISOString().slice(0,10),quantity:20
}));

test("observed demand, receipts and a spike alter operational reorder timing", () => {
  const base = forecast.operations(history,[],today,110,3);
  const spike = forecast.operations(history,[],today,110,3,1.6);
  const covered = forecast.operations(history,[{day:"2026-12-30",quantity:200}],today,110,3);
  assert.equal(base.sample,21);
  assert.equal(base.release,"2026-12-31");
  assert.ok(spike.quantity>base.quantity);
  assert.ok(spike.release<base.release);
  assert.equal(covered.quantity,0);
  assert.equal(forecast.operations(history.slice(0,-1),[],today,110,3).days.length,0);
});
