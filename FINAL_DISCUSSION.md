# SupplyChainAI final discussion

SWE412 · Team 9 · Evaluation against the supplied final-discussion criteria

## Operating sequence

1. Start [Launch.cmd](Launch.cmd). The Coordinator workspace shows contracts across retailers and the agent and transport event feed.
2. Use the registered KIT and three named offers in [START_HERE.md](START_HERE.md) to create a 12-unit order with four finished units. Open **Follow this order** to inspect the retailer, Coordinator, Supplier, Factory and Warehouse views.
3. Withdraw the accepted Primary supplier before material receipt. The server keeps the four finished units, releases the obsolete commitment and requests fresh bids. Compare the dated dispatch and delivery promises, recovery time and cost. Complete the order using operator confirmations and a dispatch reference.
4. Open **Replenishment planning** to calculate and save an order from dated observations and expected receipts. Start the simulation in **Coordinator**, then open **Market simulation** to apply a shelf demand spike and inspect unmet demand and the reorder quantity.
5. Open **Withdrawal benchmark** to compare fixed sourcing and negotiation, then show the no-bid timeout and the delayed duplicate-bid case. The **Forecast benchmark** and allocation lab provide the controlled 60% surge scenario described below.

## System and decision logic

The standard dashboard uses the local Python server and SQLite for inventory, orders, bids, withdrawals, receipts, and the event ledger. The worker performs sourcing and recovery independently of the browser. Operators confirm physical events. The role views share the same order record and timestamps. The benchmark and market evaluation use controlled inputs and simulated clocks. The operating workstation binds to loopback, and uses modeled service offers with operator-entered physical confirmations.

The provider is **Groq**, and the configured default model is **`llama-3.3-70b-versatile`**. The Python knowledge endpoint retrieves procedure passages or recorded order evidence, then can send those excerpts to Groq when `GROQ_API_KEY` is configured. `GROQ_MODEL` can override the model ID. The order interface uses local evidence when the provider is unconfigured. Route awards, replenishment calculations and Ridge predictions are deterministic. The configured model ID was verified in [knowledge.py](supplychain/knowledge.py). A live Groq call was outside this evaluation.

| Role | Authority and objective | Forecast perspective |
| --- | --- | --- |
| Retailer | Sets quantity and cost, speed and reliability weights. The market simulation reorders to target when shelf stock plus outstanding orders reaches the reorder point. | Lead-time release day, lot size and projected shortage. |
| Coordinator | Requests bids and chooses the feasible route with the highest weighted score. | Bid quantity and deadline to put to the market. |
| Supplier | Chooses a quote that maximizes modeled expected revenue. Bid quantity is capped by available material and required units. | Material requirement up to the proposed order quantity, assuming one material equivalent per pack. |
| Factory | Chooses a quote that maximizes modeled expected profit and produces the material-backed shortfall. | Additional finished production if no other finished goods cover the new lot. |
| Warehouse | Reserves finished units, receives production and dispatches. Chooses a cost-covering quote with the lowest modeled handling and holding cost. | Expected baseline receipts and projected stock balance. |

**Given inputs.** Order quantity, free finished stock, supplier availability, base unit price, lead time, quoted reliability, service batch sizes, service rates and retailer preference weights. Supplier award probabilities and service cost ratios are modeled assumptions. Factories and carriers compare expected profit as `(quote − modeled cost) × P(award)`. Suppliers maximize `unit quote × allocated bid quantity × P(award)`. The warehouse minimizes `handling cost + 2 cents × units × days` among quotes that cover cost.

**Coordinator objective.** Maximize `w_cost × cost_benefit + w_speed × speed_benefit + w_reliability × reliability_benefit`. Default weights are 40, 35 and 25, respectively. Benefits are min-max normalized among feasible alternatives. Cost and speed use `(max − value) / (max − min)` and reliability uses `(value − min) / (max − min)`. A constant criterion contributes its full weight to every route. Ties favor lower cost, faster speed, higher reliability and then facility names.

Feasible supplier allocations cover the production need after warehouse reservation. Offers with zero capacity do not contribute. Supplier batches arrive in parallel, so the material lead is the maximum awarded supplier duration. The end-to-end estimate adds production, handling and transit. Modeled reliability multiplies the weakest awarded supplier's reliability by the factory, warehouse and carrier probabilities. Risk therefore enters the score through reliability and lead time. The rule-based design makes each award reproducible from explicit terms and supports an auditable handoff.

### Traced reference order

A controlled Python ledger run used 12 units, 4 finished units in stock and the standard three supplier quotes. Ten bids were logged across providers. The winning plan was Factory B → Warehouse B → Carrier C, with a 63.13/100 score, a modeled ETA of six days and 93.39% modeled reliability.

| Order event | Inventory and commitment |
| --- | --- |
| Retailer requests 12 units. Warehouse reserves finished stock. | Free stock 4 → 0. Order reserve 0 → 4. Production need 8. |
| Coordinator requests bids and compares feasible routes. | Delta offers up to 5 at $8.80 in 2 days, Nile up to 8 at $9.90 in 2 days, and Atlas up to 8 at $13.20 in 1 day. Individual quote caps are limited by the remaining need. |
| Coordinator awards material contracts and a service route. | Delta commits 5 and Nile commits 3. Supplier availability 5 → 0 and 15 → 12. Material cost $73.70. |
| Factory receives material and builds 8. Warehouse receives the batch. | Reserve 4 → 12. The 8 newly produced units are assigned to this order. |
| Warehouse dispatches 12 via Carrier C. Retailer confirms delivery. | Reserve 12 → 0. Delivered quantity 12. Total modeled route cost $134.62, including $23.04 for transport. |

The supply map shows directional messages from all five agents and the transport service. The warehouse records dispatch, and the retailer confirms delivery. The order history and bid views provide timestamps, awards and stock movements. This reference run used a controlled worker clock. The six-day ETA is a modeled input to the ranking. In the operational workspace, the factory, warehouse and carrier handoffs are operator confirmations.

### Historical browser benchmark and current recovery evidence

The earlier browser recovery fixture starts with four finished units. Suppliers A and B each have five material units. Supplier C has eight, requires four days and quotes 94% reliability. Withdraw Supplier A after it accepts five units. The agent cancels all eight units of obsolete material commitments, retains the four finished units, excludes Supplier A for this order, and requests replacement bids. Supplier B and C commit eight units altogether. The Factory can then complete the build and the Carrier can deliver all 12 units.

| KPI | Original award | Replacement award |
| --- | --- | --- |
| Material allocation | A × 5, B × 3 | B × 5, C × 3 |
| Procurement | $73.70 | $89.10 |
| Carrier charge | $23.04 | $23.04 |
| Estimated total | $134.62 | $150.02 |
| Dispatch / delivery | Day 4 / Day 6 | Day 6 / Day 8 |
| Modeled reliability | 93.39% | 92.41% |
| Projected units on time / late against the original promise | 12 / 0 | 0 / 12 |
| Units without a delivery commitment after award | 0 | 0 |

The earlier fixture recorded 4.30 seconds in a browser-clock run. In the current workflow the server timestamps withdrawal, the replacement call and the new commitment. A supervised browser run measured 2.54 seconds to a replacement award. The operator entered the dispatch reference and completed delivery, then reloaded and verified it in the same order. A replacement can use newly recorded supply or finished stock during the 120-second window. At timeout the warehouse stock is released and the order is marked unfulfilled. The controlled tests check recovery across a database reopen, stale withdrawal, timeout, stock reconciliation and single dispatch and receipt. Reproduce them with `python -B -m unittest -v test_supervised`.

## Ridge regression and replenishment

The benchmark model fits two independent 84-day synthetic series in [forecasting.js](web/forecasting.js). Demand starts at 38 packs/day, trends up by 0.23 packs per elapsed day, uses weekday offsets `[0, 2, 1, 4, 13, 18, 6]`, and adds bounded seeded noise (seed 28). Inbound supply starts at 48 packs/day, trends up by 0.11, uses offsets `[4, −2, 0, 3, −2, −6, 0]` and a separate seed (43). Both start on a Monday. Each daily observation is rounded to packs.

- **Prediction.** `ŷ = β₀ + β₁ × (day − 1)/84 + Σ(γᵢ × weekdayᵢ)`. Monday is the reference. The fit minimizes `Σ(y − ŷ)² + 0.25 × (β₁² + Σγᵢ²)`, leaving the intercept unpenalized. Forecasts are bounded below at zero.
- **Replenishment.** `projected balance[d] = balance[d−1] + baseline inbound[d] − expected demand[d]`. The first negative balance sets the delivery due day. Latest release day equals delivery due day less total lead time. The lot is the ceiling of the deepest negative balance over the seven-day horizon, floored at zero. The policy assumes the whole new lot arrives by the first shortage. The allocation lab makes late and unfilled quantities visible when the required capacity is unavailable by then.
- **Scenario.** The 60% increase is applied to the Ridge demand forecast on days 88–90. On day 88 demand rises from 61.7 to 98.7 packs, with 60.6 expected inbound and an end-of-day balance of −8.1 packs. The known surge shifts the recommended release two days earlier.

The operational planner fits recorded SKU and retailer demand over up to 84 contiguous completed days. It requires at least 14 days through yesterday. The projected supply comes from the ledger's outstanding delivery estimates and the planning input for opening shelf stock. The first negative balance establishes the need-by date, and lead time determines the release date. A saved recommendation is a supervised SQLite order, with future releases queued for the UTC date.

### Forecast KPIs

Each series has 28 next-day predictions on days 57–84, using an expanding window. MAE is mean absolute error, RMSE is root mean squared error, WAPE is total absolute error divided by total actual volume, and bias is mean prediction minus actual. Errors are reported in packs except WAPE.

| Series | Model | MAE | RMSE | WAPE | Bias |
| --- | --- | ---: | ---: | ---: | ---: |
| Demand | Last week | 3.36 | 3.96 | 5.61% | −1.50 |
| Demand | 7-day mean | 4.89 | 6.32 | 8.17% | −0.80 |
| Demand | Ordinary least squares | 2.53 | 3.04 | 4.23% | +0.07 |
| Demand | Ridge | 2.45 | 2.92 | 4.10% | −0.42 |
| Inbound supply | Last week | 2.50 | 3.09 | 4.48% | −0.57 |
| Inbound supply | 7-day mean | 2.88 | 3.46 | 5.16% | −0.53 |
| Inbound supply | Ordinary least squares | 2.17 | 2.61 | 3.88% | −0.67 |
| Inbound supply | Ridge | 2.26 | 2.73 | 4.06% | −0.93 |

Ridge has the lowest demand MAE in this run. OLS has the lowest inbound-supply MAE. The shared Ridge specification uses a fixed 0.25 penalty for demonstration and has no tuned holdout selection. The seeded data generator favors trend and weekday features. The evaluation covers synthetic forecast fit, and real-store effectiveness would require separate observed data.

## Standalone allocation baseline

The source is [experiments.csv](experiments.csv), also reproducible from **Policy experiments → Export 1,020 results**. Each policy sees the same 340 cases and 23,460 requested packs. The lab varies disruption scenario, base lot and due date under shared capacity assumptions. It tests the fixed, lowest-price and deadline-first policies without carrying inventory between cases.

| Metric | Fixed supplier | Lowest price | Deadline first |
| --- | ---: | ---: | ---: |
| Received / requested packs | 13,900 / 23,460 (59.25%) | 23,250 / 23,460 (99.10%) | 23,250 / 23,460 (99.10%) |
| On-time packs / requested | 5,560 (23.70%) | 13,045 (55.61%) | 19,941 (85.00%) |
| Full on-time orders / 340 | 50 (14.71%) | 140 (41.18%) | 228 (67.06%) |
| Orders with any late delivery | 153 | 184 | 96 |
| Orders with any unfilled quantity | 215 | 25 | 25 |
| Late packs | 8,340 | 10,205 | 3,309 |
| Unfilled packs | 9,560 | 210 | 210 |
| Median modeled lead, fully received orders | 96 h (125) | 96 h (315) | 96 h (315) |
| Cost, delivery included | $111,200 | $213,175 | $240,263 |
| Cost / received pack | $8.00 | $9.17 | $10.33 |
| Time to a new commitment after withdrawal | Unmeasured | Unmeasured | Unmeasured |

Lead uses the latest assigned batch's arrival day × 24 among fully received orders. Incomplete orders can also have late units, so the two order counts overlap. Deadline first gained 52.35 percentage points in full on-time orders versus fixed sourcing and cost $2.33 more per received pack. Its objective prioritizes on-time quantity, then filled quantity, then cost. The lowest-price policy spent $27,088 less than Deadline first while receiving the same total volume. The 100-pack Delta outage shows a failed coverage case. In the 138-pack forecast scenario, day-three capacity is 85, leaving 53 packs late with a total cost of $1,409.

## Matched post-award withdrawal benchmark

Open **Withdrawal benchmark** in the dashboard. The [frozen baseline report for 2026-12-29](web/reports/withdrawal-baseline-2026-12-29.html) includes the settings, KPI graphs and the 324-row trial export. It records 60 held-out cases under each of three policies and 36 development cases under each of four settings. The benchmark uses the same modeled supplier economics and route objectives as the operations worker, implemented in JavaScript for reproducible evaluation.

Both policies start with the same accepted incumbent bid, requested quantity, warehouse reservation, shelf inventory, demand path and original promise. The supplier withdraws one modeled hour after acceptance. Fixed sourcing can only accept a fresh bid from the reinstated incumbent. Negotiation considers all suppliers eligible by the bid deadline. Both repeat two-hour bid windows through a common twelve-hour timeout. A replacement covers the entire material shortfall. At timeout, the warehouse releases its finished-stock reservation and the order is recorded as unfilled. The benchmark counts late, duplicate and superseded-round quotes.

### Fixed sourcing vs. negotiation on identical held-out cases

| KPI | Fixed sourcing | Negotiation |
| --- | ---: | ---: |
| Units received / units requested | 142 / 973 (14.59%) | 618 / 973 (63.51%) |
| Full on-time orders / orders due | 0 / 60 | 10 / 60 |
| Late orders / orders with unfilled units | 10 / 50 | 27 / 23 |
| Late units / unfilled units | 142 / 831 | 476 / 355 |
| Recovered orders / timeouts | 10 / 50 | 37 / 23 |
| Median recovery time | 360 min (10) | 120 min (37) |
| Median order lead for delivered orders | 175 h (10) | 171 h (37) |
| Procurement / shipping spend | $880.00 / $272.64 | $4,522.98 / $1,186.56 |
| Total route spend | $1,613.70 | $7,798.76 |
| Procurement per received unit | $6.20 | $7.32 |
| Procurement + shipping per fulfilled order | $115.26 | $154.31 |
| Average stockout hours per case | 212.35 h | 197.85 h |
| Average shelf inventory | 0.96 units | 1.59 units |
| Lost shelf demand | 6,982 units | 6,506 units |

Negotiation delivered 476 additional units at $1.12 more procurement cost per received unit. The ten pairs that both policies recovered also had medians of 360 and 120 minutes. The recovery clock ends at replacement acceptance. Median lead starts at the original award and ends at modeled retailer receipt. Recovery medians use successful awards, and the table reports timeout counts separately. Shelf metrics use 240 hours of identical demand per pair. All sourcing prices, bid times and delivery times are modeled.

| Held-out scenario (10 orders each) | Units received, fixed / negotiation | Orders recovered, fixed / negotiation | Median recovery, fixed / negotiation |
| --- | ---: | ---: | ---: |
| Permanent withdrawal | 0 / 146 | 0 / 10 | — / 120 min |
| Incumbent reinstated | 142 / 142 | 10 / 10 | 360 / 120 min |
| Withdrawal + demand surge | 0 / 184 | 0 / 7 | — / 120 min |
| Slow backup quote | 0 / 0 | 0 / 0 | — / — |
| All bids withheld | 0 / 0 | 0 / 0 | — / — |
| Delayed duplicate bid | 0 / 146 | 0 / 10 | — / 120 min |

Use **Inspect a matched order** to show `holdout-permanent-01`. The original order was 12 units with 3 finished units reserved and 9 material units committed. Fixed sourcing times out and returns the 3 finished units. Negotiation awards 9 material units to Supplier C after 120 minutes and delivers all 12 three modeled hours after the original promise. In `holdout-empty-01`, both policies time out with 12 units unfilled and release the held 3 units.

### Policy tuning and robustness

Four settings combine 120- or 240-minute bid windows with existing weights (40 cost / 35 time / 25 reliability) or speed priority (20 / 60 / 20). Development selection maximizes full deliveries, then full on-time orders, then minimizes stockout hours and route spend. The 240-minute window with speed priority won on 26 deliveries and 26 on-time orders across 36 development cases. Development seed 211 and holdout seed 487 generate separate demand sequences. The table compares the locked setting against the dated baseline on the same 60 held-out cases.

| Negotiation holdout KPI | Baseline | Tuned | Change |
| --- | ---: | ---: | ---: |
| Filled orders | 37 | 47 | +10 |
| Full on-time orders | 10 | 47 | +37 |
| Mean stockout hours per case | 197.85 h | 195.02 h | −2.83 h |
| Mean shelf inventory | 1.59 units | 1.64 units | +0.05 units |
| Procurement + shipping per fulfilled order | $154.31 | $179.68 | +$25.37 |
| Median recovery | 120 min | 240 min | +120 min |

The longer window accepts slower quotes, and the time-weighted ranking favors earlier delivery. The trade-off is a longer wait to make the award and greater spend per completed order. In the duplicate-bid scenario baseline negotiation rejected 10 stale round bids and 10 duplicates with zero duplicate commitments. With all bids withheld, all 10 baseline negotiation orders timed out and left 136 requested units unfilled. The tests check nonnegative capacity and identical first awards and deadlines for each policy pair.

### Processing load

**Measure throughput** reruns the same order for 10 and 250 independent trials. A second configuration changes the product to beans and adds Supplier D using the same negotiation interface. The dashboard measures median CPU milliseconds per trial and per bid round, orders per CPU second, and valid bids per order. These samples measure local CPU processing and exclude modeled waiting, browser polling, simultaneous inventory contention and database I/O.

| Local Node.js configuration | Orders | Median CPU / round | Orders / CPU second | Bids / order |
| --- | ---: | ---: | ---: | ---: |
| Rice, 3 suppliers | 10 | 0.095 ms | 4,370 | 2 |
| Rice, 3 suppliers | 250 | 0.085 ms | 5,196 | 2 |
| Beans, 4 suppliers | 10 | 0.125 ms | 4,616 | 3 |
| Beans, 4 suppliers | 250 | 0.108 ms | 4,541 | 3 |

Reproduce the export and checks from the project directory:

```powershell
node -e "const b=require('./web/withdrawal-benchmark'); require('node:fs').writeFileSync('withdrawal_trials.csv',b.csv(b.evaluate()));"
node --test test_withdrawal_benchmark.js
```

## Rubric assessment

| Criterion | Status | Evidence and gaps |
| --- | --- | --- |
| Core accuracy | Demonstrable | The post-award benchmark compares fixed sourcing with negotiation on 60 paired orders. It reports fill, punctuality, lateness, unfilled quantity, lead, recovery and procurement KPIs with denominators. |
| Decision strategy | Demonstrable | Show the 12-unit order. Reserve four, filter capacity for eight, then explain the winning route and price, lead, reliability and risk. The Coordinator issues the calls for proposals as the broker. The Factory produces the shortfall. |
| Dynamic adjustments | Demonstrable | Withdraw an accepted supplier in a supervised order. Follow the new bids, inventory reconciliation, revised dispatch and delivery, and measured server recovery time. The timeout records unmet quantity. The market spike records the retailer reorder; the operational forecast can schedule an earlier release. |
| Continuous improvement | Demonstrable | The dated baseline, four development settings and distinct holdout show the effect of bid-window and weight tuning on stockout hours, inventory and spend. Forecast-model errors remain available in the forecast screen. |
| User interaction | Demonstrable | The operator withdraws a selected supplier from a retailer order in the browser dashboard. Follow the same order to inspect stock reconciliation, bids, replacement awards, delivery delay and the reason for any missing capacity. |
| Integration and communication | Demonstrable | One dashboard order has links to all five agent workspaces and a chronological ledger, including transport handoffs. The test suite checks duplicate requests, concurrent reservations, stage persistence and reconciliation. |
| Scalability | Demonstrable | The benchmark measures two browser loads and repeats them with a newly configured SKU and supplier. The earlier Python benchmark below measures active worker ticks. |
| Robustness | Demonstrable | The benchmark injects late and duplicate bids and a no-bid timeout, with unfilled quantity and released stock. The operations tests cover stale withdrawal rejection, timeout, release of obsolete material and finished-stock reservations, and guarded physical confirmations. |
| Presentation | Preparation ready | Show the live 12-unit trace, matched benchmark, selected setting and failed no-bid case. Each student supplies their own verified contribution. |
| Documentation | Preparation ready | The guide, equations, assumptions, paired order audit and per-trial CSV cover setup, outcomes and failures. Team members supply their own individual contributions. |

The local Python queue check used independent 12-unit orders, one configured SKU per order, four initial units per SKU and the same three offers at both loads. The measured section processed active ticks against a temporary SQLite database, excluding setup and modeled waits. On 2026-12-29 the one-order run took seven active ticks with a median of 10.14 ms/tick and 10.70 orders per active second. The 32-order run took 224 active ticks with a median of 9.92 ms/tick and 12.99 orders per active second. Both logged 10 bids per order and delivered all orders. These are single-run local timings on the same workstation.

**Reproduce the forecast KPIs** from the project directory with Node.js:

```powershell
node -e "const f=require('./web/forecasting'); console.table(f.evaluate(f.demand)); console.table(f.evaluate(f.supply));"
```

**Verify the Python operations** with `python -B -m unittest discover -v`. Tests use temporary databases.
