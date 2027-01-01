"use strict";

const SupplyForecast = (() => {
  const cutoff = 84;
  const horizon = 7;
  const alpha = 0.25;
  const weekday = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

  function series(seed, start, slope, offsets, noise) {
    return Array.from({length: cutoff}, (_, day) => {
      seed = seed * 16807 % 2147483647;
      return Math.round(start + slope * day + offsets[day % 7] + noise * (seed / 2147483647 - 0.5));
    });
  }

  const demand = series(28, 38, 0.23, [0, 2, 1, 4, 13, 18, 6], 10);
  const supply = series(43, 48, 0.11, [4, -2, 0, 3, -2, -6, 0], 10);

  function features(day) {
    return [1, day / cutoff, ...Array.from({length: 6}, (_, i) => Number(day % 7 === i + 1))];
  }

  function fit(history, penalty) {
    const rows = history.map((_, day) => features(day));
    const size = rows[0].length;
    // Solve the regularized normal equations with an unpenalized intercept.
    const matrix = Array.from({length: size}, (_, col) => Array.from({length: size + 1}, (_, i) =>
      rows.reduce((sum, row, day) => sum + row[col] * (i === size ? history[day] : row[i]), 0)
        + (col === i && i !== 0 ? penalty : 0)));

    for (let i = 0; i < size; i++) {
      let pivot = i;
      for (let j = i + 1; j < size; j++) {
        if (Math.abs(matrix[j][i]) > Math.abs(matrix[pivot][i])) pivot = j;
      }
      [matrix[i], matrix[pivot]] = [matrix[pivot], matrix[i]];
      const divisor = matrix[i][i];
      matrix[i] = matrix[i].map(value => value / divisor);
      for (let j = 0; j < size; j++) {
        if (i === j) continue;
        const factor = matrix[j][i];
        matrix[j] = matrix[j].map((value, col) => value - factor * matrix[i][col]);
      }
    }

    return day => Math.max(0, features(day).reduce((sum, value, i) => sum + value * matrix[i][size], 0));
  }

  function evaluate(history) {
    if (history.length < 21) return [];
    const start = Math.max(14, history.length - 28);
    const models = [
      ["Last week", previous => previous.at(-7)],
      ["7-day mean", previous => previous.slice(-7).reduce((sum, value) => sum + value, 0) / 7],
      ["Ordinary least squares", previous => fit(previous, 0)(previous.length)],
      ["Ridge regression", previous => fit(previous, alpha)(previous.length)],
    ];
    const actual = history.slice(start);
    const total = actual.reduce((sum, value) => sum + value, 0);
    return models.map(([name, model]) => {
      const errors = actual.map((value, i) => model(history.slice(0, start + i)) - value);
      const absolute = errors.reduce((sum, error) => sum + Math.abs(error), 0);
      return {
        name,
        samples: errors.length,
        mae: absolute / errors.length,
        rmse: Math.sqrt(errors.reduce((sum, error) => sum + error ** 2, 0) / errors.length),
        wape: total ? 100 * absolute / total : null,
        bias: errors.reduce((sum, error) => sum + error, 0) / errors.length,
      };
    });
  }

  function plan(opening, lead, surge) {
    const predictDemand = fit(demand, alpha);
    const predictSupply = fit(supply, alpha);
    let balance = opening;
    const days = Array.from({length: horizon}, (_, i) => {
      const index = cutoff + i;
      const base = predictDemand(index);
      const requested = base * (surge && i >= 3 && i <= 5 ? 1.6 : 1);
      const inbound = predictSupply(index);
      balance += inbound - requested;
      return {day: index + 1, weekday: weekday[index % 7], base, requested, inbound, balance};
    });
    const shortage = days.find(row => row.balance < -1e-9);
    return {
      days,
      neededBy: shortage?.day ?? null,
      orderBy: shortage ? shortage.day - lead : null,
      quantity: Math.max(0, Math.ceil(-Math.min(...days.map(row => row.balance)) - 1e-9)),
    };
  }

  function shift(day, offset) {
    const date = new Date(day+"T00:00:00Z");
    date.setUTCDate(date.getUTCDate()+offset);
    return date.toISOString().slice(0,10);
  }

  function operations(observations, receipts, today, opening, lead, multiplier=1) {
    const byDate = new Map(observations.map(row=>[row.day,row.quantity]));
    const history = [];
    for (let offset=-1;offset>=-84;offset--) {
      const value=byDate.get(shift(today,offset));
      if (value===undefined) break;
      history.unshift(value);
    }
    if (history.length<14) return {sample:history.length,days:[]};
    const predict=fit(history,alpha);
    let balance=opening;
    const days=Array.from({length:Math.max(7,lead+7)},(_,index)=>{
      const day=shift(today,index);
      const base=predict(history.length+index);
      const demand=base*multiplier;
      const inbound=receipts.filter(receipt=>receipt.day===day).reduce((sum,receipt)=>sum+receipt.quantity,0);
      balance+=inbound-demand;
      return {day,demand,base,inbound,balance};
    });
    const shortage=days.find(row=>row.balance < -1e-9);
    return {sample:history.length,history:history.map((actual,index)=>({day:shift(today,index-history.length),actual,fitted:predict(index)})),metrics:evaluate(history),days,due:shortage?.day,
      release:shortage?shift(shortage.day,-lead):null,
      quantity:Math.max(0,Math.ceil(-Math.min(...days.map(row=>row.balance))-1e-9))};
  }

  return {cutoff, alpha, demand, supply, evaluate, plan, operations, fit};
})();

if (typeof module !== "undefined") module.exports = SupplyForecast;
