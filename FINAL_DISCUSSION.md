# SupplyChainAI — current five-agent discussion guide

SWE412 · Team 9 · Revised configuration, 2027-01-01

## System overview

SupplyChainAI is a local decision-support and simulation system for replenishment, economic negotiation, stock allocation, production, warehouse handling and recovery from supplier withdrawal. It contains exactly five intelligent agent roles: Retailer, Coordinator, Supplier, Factory and Warehouse. The customer is an external demand source in the market simulation. The warehouse hands finished orders directly to the retailer; direct handoff has no separately modeled travel time, fee or probability.

The browser uses HTML, CSS, JavaScript, native Canvas charts and HTTP JSON requests. The Python 3.10+ standard-library server uses SQLite, an order-scoped background worker, transactional inventory updates and persisted event records. Node.js runs the deterministic JavaScript benchmarks and tests. The server runs on loopback; this is a trusted local prototype, not a separately deployed agent network or a production ERP. The current Windows launcher uses port 8768. The live communication panel is pinned on the right while the simulation is running. Communication is a centralized star topology: each of Retailer, Supplier, Factory and Warehouse connects only to the Coordinator. A notice intended for a peer is recorded as two broker hops, with the destination and source of the relay explicitly identified. Physical goods still move directly between the appropriate facilities; the broker does not move inventory.

### Objectives, inputs and decisions

| Agent | Authority and objective | Forecast perspective |
| --- | --- | --- |
| Retailer | Replenish stock when expected inventory falls below demand; choose cost, speed and reliability preferences. | Release day, lot size and projected shortage. |
| Coordinator | Select the highest weighted score among feasible combinations of supplier allocations, factory and warehouse. | Quantity and need-by date to request from bidders. |
| Supplier | Maximize modeled expected sales revenue: unit quote × bid quantity × P(award). | Material requirement after free finished stock is accounted for. |
| Factory | Maximize modeled expected profit: (quote − modeled production cost) × P(award). | New finished production needed. |
| Warehouse | Minimize modeled handling and holding expense among cost-covering options; reserve and release stock, directly dispatch to the retailer. | Expected receipts and projected stock balance. |

Inputs: order quantity, SKU, buyer deadline, free finished stock, remaining material capacity, supplier price/lead/reliability, service rates, batch size and cost/speed/reliability weights. Supplier bid markups are 0%, 10%, 25% with respective assumed award probabilities 95%, 90%, 60%. Factory uses the same markups with 95%, 80%, 45% probabilities; its unit cost is 65% of the base rate. Warehouse cost is 55% of the base rate (integer cents) plus two cents per unit-day. Premium warehouse options may shorten handling by one day, floored at one day. These probabilities and costs are assumptions, not learned estimates. Supplier costs are not modeled.

The Coordinator computes a capacity-constrained weighted score of 40 × cost benefit + 35 × speed benefit + 25 × reliability benefit under balanced preferences. Cost and duration use (max − value)/(max − min); reliability uses (value − min)/(max − min). If a criterion is constant, all routes receive the full weight of that criterion. Ties favor lower cost, shorter lead, higher reliability, and stable facility ordering. Route cost = materials + production + warehouse handling. Lead = maximum awarded supplier duration + production duration + warehouse handling. Modeled reliability = weakest awarded supplier reliability × factory reliability × warehouse reliability (one if the stage is skipped). No reliability is a measured probability. A feasible allocation must cover the material shortfall. Batches scale the service duration; independent historical provider datasets are not available.

### Reference order, rerun with current configuration

A controlled 12-unit order had 4 finished units, leaving 8 units of new production. The seven recorded bids comprise 3 suppliers, 2 factories and 2 warehouses. Delta supplied 5 units at $8.80, Nile supplied 3 at $9.90. The selected Factory B / Warehouse B plan scores 63.84/100 with a four-day modeled ETA and 93.58% modeled reliability. Estimated material cost $73.70, production cost $27.68, handling $10.20, total $111.58. The warehouse reserves four finished units, receives eight produced units, directly dispatches all twelve to the retailer, and the retailer confirms receipt. The trace records the five roles, with every inter-agent message passing through the Coordinator. In supervised operation, physical handoffs are confirmed by an operator. In the virtual simulation the worker progresses stages automatically, using virtual timing rather than physical elapsed days.

### Recovery

Withdraw an accepted supplier before material receipt to release the obsolete material commitments while retaining reserved finished stock. The Coordinator excludes the unavailable supplier, collects alternatives, and recalculates the award. The live recovery window is 120 seconds; if no replacement is feasible, finished stock is released and the order is marked Unfulfilled. Duplicate commands and stale confirmations are guarded by request IDs and stage/version checks. Dispatch requires fully reserved stock. In the synthetic benchmark the common timeout is twelve modeled hours, distinct from the live 120-second window.

### Groq and evidence-grounded explanations

Groq (not Grok) is the optional LLM provider. The configured default model is `llama-3.3-70b-versatile`; `GROQ_MODEL` allows an override and `GROQ_API_KEY` enables the provider. The deterministic local retrieval ranks procedure and recorded route evidence, supplies cited passages, and checks returned source identifiers. No API key is exposed to the frontend. If unconfigured or unavailable the system returns the local evidence answer. The LLM explains rather than executes awards or predicts demand. Five local rubric cases cover expected citations, required concepts, abstention on an unrelated question and latency; live provider performance has not been verified.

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
| Modeled allocation cost | $111,200 | $213,175 | $240,263 |
| Cost / received pack | $8.00 | $9.17 | $10.33 |
| Time to a new commitment after withdrawal | Unmeasured | Unmeasured | Unmeasured |

Lead uses the latest assigned batch's arrival day × 24 among fully received orders. Incomplete orders can also have late units, so the two order counts overlap. Deadline first gained 52.35 percentage points in full on-time orders versus fixed sourcing and cost $2.33 more per received pack. Its objective prioritizes on-time quantity, then filled quantity, then cost. The lowest-price policy spent $27,088 less than Deadline first while receiving the same total volume. The 100-pack Delta outage shows a failed coverage case. In the 138-pack forecast scenario, day-three capacity is 85, leaving 53 packs late with a total cost of $1,409.

## Matched withdrawal benchmark — five-agent configuration

The frozen report is [2027-01-01](web/reports/withdrawal-baseline-2027-01-01.html); `withdrawal_trials.csv` contains 324 trial records (180 holdout and 144 development). Both policies see identical demand, original commitments, deadlines and opening inventories. The six scenarios include permanent withdrawal, incumbent reinstatement, demand surge, slow backup, all bids withheld and duplicate messages. Fixed sourcing waits for the incumbent; negotiation accepts eligible alternatives. The four development settings compare 120- vs 240-minute bid windows and balanced (40/35/25) vs speed (20/60/20) weights. The selected Longer window + speed setting recovered 26/36 development cases, with 24 full on-time orders; the selection is frozen for the separate 60-case holdout. All times and commercial values are modeled.

| Holdout metric | Fixed | Negotiation | Tuned negotiation |
| --- | ---: | ---: | ---: |
| Units received / 973 | 142 | 618 | 773 |
| Recovered / 60 | 10 | 37 | 47 |
| Full on-time orders / 60 | 0 | 10 | 40 |
| Unfilled units | 831 | 355 | 200 |
| Timed-out orders | 50 | 23 | 13 |
| Median successful recovery (min) | 360 | 120 | 240 |
| Median delivered-order lead (h) | 127 | 123 | 77 |
| Mean stockout hours per case | 212.50 | 197.65 | 194.02 |
| Total route spend | $1,313.33 | $6,601.39 | $9,237.70 |
| Total route spend per fulfilled order | $131.33 | $178.42 | $196.55 |

Negotiation improves coverage with higher total spend and the tuned strategy trades a longer bid window for improved delivery performance. The benchmark tests duplicate and obsolete quotes, negative capacity, timeout and matched scenario fairness. The actual delivery KPI screen counts physical confirmations against explicit buyer deadlines. Do not treat modeled reliability or controlled benchmark delivery as measured real-world accuracy.

## Demonstration and verification

1. Start `Launch.cmd`, open Coordinator, and start the simulation. Follow live five-agent requests, offers and awards in the docked right-hand panel; customer demand appears as an external event.
2. Open **System overview** and each role's objective panel. Use **Agent trace** to show one order.
3. Run a supervised 12-unit order with 4 finished units and withdraw the accepted supplier. Inspect inventory and revised commitment, including a timed-out example.
4. Show **Replenishment planning**, **Forecast benchmark**, and **Model & KPI evaluation**, clearly distinguishing synthetic from recorded demand and expected receipts.
5. Show the new withdrawal report and compare selected settings from development versus holdout.

Reproduce the forecast and benchmark metrics with Node.js and the Python operation tests with `python -B -m unittest discover -v`. Use `node --test test_baseline_report.js test_insights.js test_planning.js test_simulation_monitor.js test_withdrawal_benchmark.js` for frontend and benchmark checks. Historical records from the previous configuration remain in SQLite for audit; the live views do not present those comparisons as current decisions.
