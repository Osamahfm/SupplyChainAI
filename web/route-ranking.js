"use strict";

const RouteRanking = (() => {
  const defaults = {
    Factory: [
      {name: "Factory A", rate: 160, days: 3, batch: 80, reliability: 95},
      {name: "Factory B", rate: 315, days: 1, batch: 120, reliability: 99},
    ],
    Warehouse: [
      {name: "Warehouse A", rate: 35, days: 2, batch: 150, reliability: 96.5},
      {name: "Warehouse B", rate: 85, days: 1, batch: 250, reliability: 99.5},
    ],
    Carrier: [
      {name: "Carrier A", rate: 65, days: 4, batch: 200, reliability: 94},
      {name: "Carrier B", rate: 220, days: 1, batch: 150, reliability: 97},
      {name: "Carrier C", rate: 175, days: 2, batch: 200, reliability: 99.8},
    ],
  };
  const sum = (items, value) => items.reduce((total, item) => total + value(item), 0);

  function service(role, option, qty) {
    if (!qty) return {role, name: "From stock", qty, price: 0, cost: 0, profit: 0, days: 0, accepted: true, reliability: 100};
    const {name, rate, batch, reliability} = option;
    const unit = Math.floor(rate * {Factory: 65, Warehouse: 55, Carrier: 70}[role] / 100);
    const warehouse = role === "Warehouse";
    let best = {role, name, qty, accepted: false};
    let maximum = -Infinity;
    for (const [markup, probability] of [[0, .95], [10, .8], [25, .45]]) {
      const price = qty * Math.floor(rate * (100 + markup) / 100);
      const days = Math.max(1, Math.ceil(qty / batch) * option.days - (warehouse && markup ? 1 : 0));
      const cost = qty * unit + (warehouse ? 2 * qty * days : 0);
      const profit = price - cost;
      const value = warehouse ? -cost : profit * probability;
      if (profit >= 0 && value > maximum) {
        maximum = value;
        best = {role, name, price, cost, profit, days, qty, reliability, accepted: true};
      }
    }
    return best;
  }

  function mix(bids, need) {
    if (!need) return [[]];
    const offers = [...bids].sort((a, b) => a.unit - b.unit || a.days - b.days ||
      b.reliability - a.reliability || a.offer_id - b.offer_id);
    const mixes = new Map();
    const add = parts => mixes.set(parts.map(part => part.id + "x" + part.qty).join(","), parts);
    const part = (bid, qty) => ({id: bid.offer_id, supplier: bid.name, qty, cents: bid.unit,
      days: bid.days, reliability: bid.reliability});
    for (const lead of new Set(offers.map(bid => bid.days))) {
      for (const reliability of new Set(offers.map(bid => bid.reliability))) {
        let left = need;
        const parts = [];
        for (const bid of offers) {
          if (bid.days > lead || bid.reliability < reliability) continue;
          const qty = Math.min(left, bid.qty);
          parts.push(part(bid, qty));
          left -= qty;
          if (!left) break;
        }
        if (!left) add(parts);
      }
    }
    for (const bid of offers) {
      if (bid.qty >= need) add([part(bid, need)]);
    }
    return [...mixes.values()];
  }

  function score(plans, weights) {
    for (const plan of plans) plan.score = 0;
    for (const [metric, weight] of Object.entries(weights)) {
      let low = Infinity, high = -Infinity;
      for (const plan of plans) {
        low = Math.min(low, plan[metric]);
        high = Math.max(high, plan[metric]);
      }
      for (const plan of plans) {
        const benefit = metric === "reliability" ? plan[metric] - low : high - plan[metric];
        plan.score += weight * (high === low ? 1 : benefit / (high - low));
      }
    }
    for (const plan of plans) plan.score = +plan.score.toFixed(8);
    return plans.sort((a, b) => b.score - a.score || a.cost - b.cost || a.speed - b.speed ||
      b.reliability - a.reliability || a.factory.localeCompare(b.factory) ||
      a.warehouse.localeCompare(b.warehouse) || a.carrier.localeCompare(b.carrier));
  }

  function rank(bids, need, weights) {
    const byRole = role => bids.filter(bid => bid.role === role && bid.accepted);
    const factories = need ? byRole("Factory") : [service("Factory", {}, 0)];
    const warehouses = byRole("Warehouse"), carriers = byRole("Carrier");
    const plans = [];
    for (const parts of mix(byRole("Supplier"), need)) {
      const material = sum(parts, part => part.cents * part.qty);
      const materialDays = Math.max(0, ...parts.map(part => part.days));
      const materialReliability = Math.min(100, ...parts.map(part => part.reliability));
      for (const f of factories) for (const w of warehouses) for (const c of carriers) {
        const fees = [material, f.price, w.price, c.price];
        const reliability = materialReliability * f.reliability * w.reliability * c.reliability / 1e6;
        plans.push({parts, plan_number: plans.length + 1, factory: f.name, warehouse: w.name, carrier: c.name,
          bids: [f, w, c], fees, cost: sum(fees, fee => fee), speed: materialDays + f.days + w.days + c.days,
          reliability: +reliability.toFixed(5)});
      }
    }
    return score(plans, weights);
  }
  function supplierQuote(offer, need) {
    const unit = [[0, .95], [10, .90], [25, .60]].map(([markup, probability]) => {
      const price = Math.floor(offer.cents * (100 + markup) / 100);
      return [price, price * probability];
    }).sort((a, b) => b[1] - a[1])[0][0];
    return {role: "Supplier", name: offer.supplier, offer_id: offer.id,
      qty: Math.min(need, offer.available), days: offer.days, unit, accepted: true, reliability: offer.reliability};
  }

  return {defaults, service, score, rank, supplierQuote};
})();

if (typeof module !== "undefined") module.exports = RouteRanking;
