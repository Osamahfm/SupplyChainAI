"use strict";

const assert = require("node:assert/strict");
const {test} = require("node:test");
const B = require("./web/withdrawal-benchmark.js");
const evaluation = B.evaluate();
const rows = (series, scenario) => evaluation.rows.filter(r => r.series === series && (!scenario || r.scenario === scenario));

test("fixed sourcing and negotiation use identical accepted orders, deadlines and inventory", () => {
  assert.equal(rows("fixed").length, 60);
  for (const fixed of rows("fixed")) {
    const negotiation = rows("negotiation").find(row => row.id === fixed.id);
    for (const key of ["sku", "scenario", "supplierTerms", "requested", "openingShelf", "openingWarehouse", "due", "released"]) {
      assert.equal(fixed[key], negotiation[key], key);
    }
    for (const order of [fixed, negotiation]) {
      assert.equal(order.onTime + order.late + order.unfilled, order.requested);
      assert.equal(order.releasedFree - order.originalFree, order.released);
      assert.equal(order.duplicateCommitments, 0);
      assert.equal(order.negativeInventory, false);
      assert.equal(order.cost,order.procurement+order.production+order.handling);
      assert.equal(order.dispatch,order.arrival);
      assert.equal('shipping' in order,false);
    }
  }
  const fixed = B.summarize(rows("fixed"));
  const negotiated = B.summarize(rows("negotiation"));
  assert.deepEqual([fixed.requested, fixed.received, negotiated.received], [973, 142, 618]);
  assert.deepEqual([fixed.recoveryMedian, negotiated.recoveryMedian], [360, 120]);
});

test("an empty bid window releases finished stock and produces an unfilled order", () => {
  for (const row of rows("negotiation", "empty")) {
    assert.equal(row.status, "Timed out");
    assert.equal(row.rounds * row.bidWindow, B.cutoff);
    assert.equal(row.releasedWarehouse, row.openingWarehouse);
    assert.equal(row.received, 0);
    assert.equal(row.unfilled, row.requested);
    assert.equal(row.recovery, null);
    assert.equal(row.arrival, null);
  }
});

test("duplicate and stale bids cannot generate duplicate commitments", () => {
  for (const row of rows("negotiation", "duplicate")) {
    assert.equal(row.duplicateQuotes, 1);
    assert.equal(row.staleQuotes, 1);
    assert.equal(row.duplicateCommitments, 0);
    assert.equal(row.committed, row.released);
  }
  const invalid = B.makeCases("invalid", 1, 701)[0];
  invalid.suppliers[1].available = -1;
  assert.throws(() => B.runCase(invalid, "Negotiation"), /nonnegative/);
});

test("windows and weights are selected on development cases and frozen for holdout", () => {
  assert.equal(evaluation.winner.name, "Longer bid window");
  assert.equal(evaluation.winner.window, 240);
  const trainingIds = new Set(evaluation.tuned.flatMap(entry => entry.rows.map(row => row.id)));
  assert.equal(trainingIds.size, 36);
  assert.ok(rows("tuned").every(row => !trainingIds.has(row.id) && row.setting === evaluation.winner.name));
  assert.equal(B.summarize(rows("tuned", "slow")).recovered, 10);
  assert.equal(B.summarize(rows("negotiation", "slow")).recovered, 0);
  assert.equal(B.csv(evaluation).trimEnd().split("\r\n").length, 325);
});
