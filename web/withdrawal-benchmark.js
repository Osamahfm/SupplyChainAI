"use strict";

const WithdrawalBenchmark = ((routing) => {
  const cutoff = 720;
  const withdrawalMinute = 60;
  const horizon = 240;
  const development = {split:"train",perScenario:6,seed:211};
  const validation = {split:"holdout",perScenario:10,seed:487};
  const baseline = {name: "Baseline", window: 120, weights: {cost: 40, speed: 35, reliability: 25}};
  const speeds = {cost: 20, speed: 60, reliability: 20};
  const variants = [baseline, {...baseline, name: "Longer bid window", window: 240},
    {...baseline, name: "Speed priority", weights: speeds}, {name: "Longer window + speed", window: 240, weights: speeds}];
  const scenarios = [
    {id: "permanent", name: "Permanent withdrawal", backup: [1, 3], response: [35, 80]},
    {id: "temporary", name: "Incumbent reinstated", ready: 230, backup: [1, 2], response: [65, 85]},
    {id: "surge", name: "Withdrawal + demand surge", backup: [2, 3], response: [55, 100]},
    {id: "slow", name: "Slow backup quote", backup: [1, 4], response: [180, 65]},
    {id: "empty", name: "All bids withheld", backup: [1, 2], response: [0, 0]},
    {id: "duplicate", name: "Delayed duplicate bid", backup: [1, 3], response: [45, 80]},
  ];
  const total = (items, field) => items.reduce((sum, item) => sum + item[field], 0);
  function median(numbers) {
    if (!numbers.length) return null;
    const sorted = [...numbers].sort((a, b) => a - b), mid = Math.floor(sorted.length / 2);
    return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  function makeCases(split, perScenario, seed) {
    function next(max) {
      seed = seed * 16807 % 2147483647;
      return Math.floor(seed / 2147483647 * max);
    }
    return scenarios.flatMap(config => Array.from({length: perScenario}, (_, index) => {
      const surge = config.id === "surge", empty = config.id === "empty", slow = config.id === "slow";
      const beforeSurge = 12 + next(7);
      const requested = surge ? Math.ceil(1.6 * beforeSurge) : beforeSurge;
      const warehouse = 3 + next(4);
      const need = requested - warehouse;
      const stock = 8 + next(13);
      const suppliers = [
        {id: 1, supplier: "Supplier A", available: need + 3, cents: 800, days: 3, reliability: 98,
          ready: config.ready == null ? null : config.ready + next(77), response: 24 + next(16)},
        {id: 2, supplier: "Supplier B", available: empty ? 0 : surge ? Math.ceil(need * .55) : need + 2,
          cents: 1100, days: config.backup[0], reliability: 95, ready: 0, response: config.response[0] + next(17)},
        {id: 3, supplier: "Supplier C", available: empty || slow ? 0 : surge ? Math.ceil(need * .47) - next(4) : need + 3,
          cents: 870, days: config.backup[1], reliability: 97, ready: 0, response: config.response[1] + next(17)},
      ];
      const demand = Array.from({length: horizon}, (_, hour) => {
        const open = hour % 24 >= 8 && hour % 24 < 21;
        return open ? next(surge && hour >= 48 && hour < 96 ? 4 : 3) : 0;
      });
      return {id: split + "-" + config.id + "-" + String(index + 1).padStart(2, "0"), config,
        sku: index % 2 ? "PASTA-500G" : "RICE-1KG", requested, warehouse, stock, suppliers, demand};
    }));
  }

  function serviceQuotes(services, need, quantity) {
    return Object.entries(services).flatMap(([role, options]) =>
      options.map(option => routing.service(role, option, role === "Factory" ? need : quantity)));
  }

  function quoteBatch(fixture, suppliers, round, start, end, need) {
    const messages = suppliers.flatMap(offer => {
      if (offer.available === 0 || offer.ready == null) return [];
      const at = Math.max(start, offer.ready) + offer.response;
      const quote = routing.supplierQuote(offer, need);
      const current = {orderId: fixture.id, round, at, quote};
      return fixture.config.id === "duplicate" && offer.id === 2
        ? [current, {...current, at: at + 10}, {...current, round: round - 1, at: start + 5}]
        : [current];
    }).sort((a, b) => a.at - b.at);
    const bids = new Map(), rejected = {late: 0, duplicate: 0, stale: 0, invalid: 0};
    for (const {orderId, round: messageRound, at, quote} of messages) {
      if (orderId !== fixture.id || messageRound !== round) rejected.stale++;
      else if (at > end) rejected.late++;
      else if (!Number.isInteger(quote.qty) || quote.qty <= 0 || quote.qty > need) rejected.invalid++;
      else if (bids.has(quote.offer_id)) rejected.duplicate++;
      else bids.set(quote.offer_id, quote);
    }
    return {bids: [...bids.values()], rejected};
  }

  function inventory(demand, startingStock, received, arrival) {
    let stock = startingStock, stockout = 0, stockHours = 0, lost = 0;
    const arrivalHour = arrival == null ? -1 : Math.ceil(arrival / 60);
    for (const [hour, units] of demand.entries()) {
      if (hour === arrivalHour) stock += received;
      lost += Math.max(0, units - stock);
      stock = Math.max(0, stock - units);
      if (stock === 0) stockout++;
      stockHours += stock;
    }
    return {stockout, averageInventory: stockHours / demand.length, lost};
  }

  function runCase(fixture, policy, settings = baseline, services = routing.defaults, recordRound) {
    if (![fixture.requested, fixture.warehouse, fixture.stock, ...fixture.suppliers.map(p => p.available)]
      .every(value => Number.isInteger(value) && value >= 0) || fixture.requested <= fixture.warehouse) {
      throw new RangeError("A withdrawal trial requires positive material demand and nonnegative whole-unit balances.");
    }
    const {requested, warehouse, stock, config} = fixture;
    const need = requested - warehouse;
    const suppliers = fixture.suppliers.map(offer => ({...offer}));
    const incumbent = suppliers[0];
    const service = serviceQuotes(services, need, requested);
    const original = routing.rank([routing.supplierQuote(incumbent, need), ...service], need, baseline.weights)[0];
    if (!original) throw new Error("The incumbent must accept an initial award before withdrawal.");
    const due = original.speed * 1440;
    const initialCommitted = original.parts.reduce((sum, part) => sum + part.qty, 0);
    incumbent.available -= initialCommitted;
    const originalFree = incumbent.available;
    incumbent.available += initialCommitted;
    const releasedFree = incumbent.available;
    const eligible = policy === "Fixed sourcing" ? [incumbent] : suppliers;
    const rounds = [];
    let winner = null, recovery = null, awardCount = 0;
    for (let start = 0; start < cutoff; start += settings.window) {
      const startedAt = recordRound ? performance.now() : 0;
      const end = Math.min(start + settings.window, cutoff);
      const result = quoteBatch(fixture, eligible, rounds.length + 1, start, end, need);
      rounds.push({start, end, ...result});
      winner = routing.rank([...result.bids, ...service], need, settings.weights)[0] ?? null;
      if (recordRound) recordRound(performance.now() - startedAt);
      if (winner) {
        recovery = end;
        awardCount++;
        break;
      }
    }
    const committed = winner ? winner.parts.reduce((sum, part) => sum + part.qty, 0) : 0;
    for (const part of winner?.parts ?? []) suppliers.find(offer => offer.id === part.id).available -= part.qty;
    const arrival = winner ? withdrawalMinute + recovery + winner.speed * 1440 : null;
    const received = arrival !== null && arrival <= horizon * 60 ? requested : 0;
    const onTime = received && arrival <= due ? received : 0;
    const shelf = inventory(fixture.demand, stock, received, arrival);
    return {
      id: fixture.id, sku: fixture.sku, scenario: config.id, policy, setting: settings.name,
      bidWindow: settings.window, weights: Object.values(settings.weights).join("/"),
      supplierTerms: fixture.suppliers.map(offer => offer.supplier + " / " + offer.available + " units / $" +
        (offer.cents / 100).toFixed(2) + " base per unit / " + offer.days + " days / " + offer.reliability + "%").join(" | "),
      requested, openingShelf: stock, openingWarehouse: warehouse, due, received, onTime,
      late: received - onTime, unfilled: requested - received, arrival, recovery,
      status: winner ? received ? "Delivered" : "Committed" : "Timed out",
      procurement: winner?.fees[0] ?? 0, production: winner?.fees[1] ?? 0, handling: winner?.fees[2] ?? 0, cost: winner?.cost ?? 0,
      commitments: winner?.parts.map(part => part.supplier + " × " + part.qty).join(" + ") ?? "",
      route: winner ? [winner.factory, winner.warehouse].join(" → ") : "",
      dispatch: winner ? arrival : null,
      reliability: winner?.reliability ?? null,
      originalFree, releasedFree, released: initialCommitted, committed, releasedWarehouse: winner ? 0 : warehouse,
      duplicateCommitments: Math.max(0, awardCount - 1),
      negativeInventory: suppliers.some(offer => offer.available < 0),
      quotes: rounds.reduce((sum, round) => sum + round.bids.length, 0),
      rounds: rounds.length, lateQuotes: rounds.reduce((sum, round) => sum + round.rejected.late, 0),
      duplicateQuotes: rounds.reduce((sum, round) => sum + round.rejected.duplicate, 0),
      staleQuotes: rounds.reduce((sum, round) => sum + round.rejected.stale, 0),
      peakQuotedUnits: Math.max(...rounds.map(round => total(round.bids, "qty"))),
      ...shelf,
    };
  }

  function summarize(rows) {
    const count = rows.length, requested = total(rows, "requested"), filled = rows.filter(row => row.received === row.requested);
    const recoveries = rows.filter(row => row.recovery != null);
    const procurement = total(rows, "procurement"), production = total(rows, "production"), handling = total(rows, "handling");
    const received = total(rows, "received");
    return {
      count, requested, received, onTime: total(rows, "onTime"), late: total(rows, "late"), unfilled: total(rows, "unfilled"),
      filled: filled.length, fullOnTime: rows.filter(row => row.onTime === row.requested).length,
      lateOrders: rows.filter(row => row.late > 0).length, unfilledOrders: count - filled.length,
      recovered: recoveries.length, timedOut: rows.filter(row => row.status === "Timed out").length,
      recoveryMedian: median(recoveries.map(row => row.recovery)),
      leadMedian: median(filled.map(row => row.arrival / 60)),
      procurement, production, handling, totalCost: total(rows, "cost"), costPerUnit: received ? procurement / received : null,
      spendPerFilled: filled.length ? total(rows,"cost") / filled.length : null,
      stockout: total(rows, "stockout") / count, averageInventory: total(rows, "averageInventory") / count,
      lost: total(rows, "lost"), quotesPerOrder: total(rows, "quotes") / count,
      lateQuotes: total(rows, "lateQuotes"), duplicateQuotes: total(rows, "duplicateQuotes"), staleQuotes: total(rows, "staleQuotes"),
      duplicateCommitments: total(rows, "duplicateCommitments"),
    };
  }

  function evaluate() {
    const training = makeCases(development.split,development.perScenario,development.seed);
    const holdout = makeCases(validation.split,validation.perScenario,validation.seed);
    const tuned = variants.map(setting => {
      const rows = training.map(fixture => runCase(fixture, "Negotiation", setting));
      return {setting, summary: summarize(rows), rows};
    });
    const winner = [...tuned].sort((a, b) => b.summary.filled - a.summary.filled ||
      b.summary.fullOnTime - a.summary.fullOnTime || a.summary.stockout - b.summary.stockout ||
      a.summary.totalCost - b.summary.totalCost)[0].setting;
    const rows = holdout.flatMap(fixture => [
      {...runCase(fixture, "Fixed sourcing"), series: "fixed"},
      {...runCase(fixture, "Negotiation"), series: "negotiation"},
      {...runCase(fixture, "Negotiation", winner), series: "tuned"},
    ]);
    return {rows, tuned, winner};
  }

  function benchmark() {
    const original = makeCases("load", 1, 701)[0];
    const extra = {...original, sku: "BEANS-1KG", suppliers: [...original.suppliers,
      {id: 4, supplier: "Supplier D", available: original.requested, ready: 0, response: 45,
        cents: 1000, days: 1, reliability: 98}]};
    return [10, 250].flatMap(count => [original, extra].map(fixture => {
      runCase(fixture, "Negotiation");
      const times = [], roundTimes = [], rows = [];
      for (let i = 0; i < count; i++) {
        const start = performance.now();
        const row = runCase(fixture, "Negotiation", baseline, routing.defaults, value => roundTimes.push(value));
        const elapsed = performance.now() - start;
        rows.push(row);
        times.push(elapsed);
      }
      const elapsed = times.reduce((sum, value) => sum + value, 0);
      return {sku: fixture.sku, suppliers: fixture.suppliers.length, count, median: median(times),
        perRound: median(roundTimes), perSecond: count * 1000 / elapsed, bids: summarize(rows).quotesPerOrder};
    }));
  }

  function csv(experiment) {
    const rows = [...experiment.rows,...experiment.tuned.flatMap(trial=>trial.rows.map(row=>({...row,series:"development"})))];
    const keys = Object.keys(rows[0]), quote = value => '"'+String(value??"").replaceAll('"','""')+'"';
    return [keys.join(","),...rows.map(row=>keys.map(key=>quote(row[key])).join(","))].join("\r\n")+"\r\n";
  }

  return {scenarios, baseline, variants, horizon, cutoff, withdrawalMinute, development, validation,
    makeCases, runCase, summarize, evaluate, benchmark, csv};
})(typeof module === "undefined" ? RouteRanking : require("./route-ranking.js"));

if (typeof module !== "undefined") module.exports = WithdrawalBenchmark;
