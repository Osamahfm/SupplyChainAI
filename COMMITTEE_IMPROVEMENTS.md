# Committee improvements — demo guide

## What changed

- Each agent dashboard now exposes the objective, modeled inputs, constraints, KPI and forecast link. New offers record the selected markup, assumed award probability and mathematical objective value; older awards show “Not recorded” rather than guessed values.
- Coordinator order views show active role utilities, mean/minimum fairness contributions and candidate scores (older retailer-only orders retain their historical score).
- Replenishment planning has all five role perspectives. One Ridge demand model forecasts recorded daily observations; expected receipts come from the ledger. Other agent views derive order quantity, material requirement, production and stock balance from these shared predictions and current capacity, rather than pretending they are independently trained models.
- Forecast graphs distinguish recorded observation, fitted history, baseline forecast and the supplied demand-surge scenario. They mark the release and shortage dates. Role charts display the relevant quantity / capacity / inventory.
- Model & KPI evaluation compares forecasting errors, matched withdrawal policies, observed delivery KPIs, and a five-question grounded knowledge assistant test. The latter is a small, automatic citation/concept rubric, not a human-validated accuracy benchmark. Optional Groq evaluation is user-initiated and requires a configured key; fallback counts are displayed separately.
- System overview shows the HTTP server, forecasting, decision engine, retrieval and SQLite architecture; Groq provider configuration and model identifier are visible, without showing credentials.
- Agent trace shows recorded events in order for one order, message counts by sender, and objective calculations for the current award.

## Presentation demonstration

1. Start the local server, open Coordinator, then System overview. Explain that Ridge is the predictive model, route ranking is the decision mechanism, and Groq is an optional evidence-grounded explanation service.
2. Open Forecast benchmark. Set opening stock to 30 packs and lead time to 3 days. Baseline requires 14 packs by day 87; the supplied 60% demand increase requires 138 packs by day 85 (first shortage moves from day 90 to 88). The earlier release is a calculated recommendation, not evidence that Ridge predicts unexpected shocks.
3. Switch each agent perspective. Explain the shared demand forecast and derived requirements. In live Replenishment planning register a SKU and enter 21 or more **actual** dated demand observations ending yesterday for rolling validation (14 is sufficient for a forecast).
4. Open Model & KPI evaluation. The demand and inbound metrics use a controlled synthetic dataset, and actual delivery KPIs only use ledger confirmations. Run local assistant evaluation; use Groq evaluation only when an API key is configured and you want to make real API calls.
5. Use the existing START_HERE.md workflow to create a supervised 12-unit order with 4 finished units, inspect the 8-unit material and factory requirement, withdraw the accepted supplier, and follow the complete Agent trace. Show scoring, awards, inventory reconciliation and timeout handling.

## Limits and assumptions

The retailer has no explicit dollar-valued stockout penalty. Supplier award probabilities, reliability and cost ratios are modeled, not learned. Capacity and warehouse stock are current snapshots, not promises of future capacity; a new route needs a separate feasible award. The prototype has one historical demand series per retailer/SKU in operations, not independently collected training targets per agent. Independent provider prediction models would require additional historical records and held-out evaluation. The seven-day synthetic benchmark is intentionally separate from real data.

Run all checks: `python -B -m unittest discover -v` and `node --test test_*.js` (or list test files explicitly on Windows).

### Live presentation monitor

Click **Start simulation** from Coordinator or Market simulation to dock the live communication panel on the right automatically. The latest ledger message appears in large text with color-coded sender and receiver, while the timeline displays the most recent events first. Use Previous / Next to walk through a negotiation, Follow live to return to the latest message, or filter by an agent. The panel remains docked while the simulation is running, including when switching agent workspaces or reloading the main dashboard. After pausing, you can hide the panel and use Live communication to reopen it. Pausing prevents new customer demand, but already accepted orders may continue to progress. The monitor displays all workspace messages recorded since the start (up to 400 recent entries in the timeline), not invented messages.

The customer is an external demand source, not a sixth agent. The five agents are Retailer, Coordinator, Supplier, Factory, and Warehouse. The Warehouse sends finished orders directly to the Retailer. Customer purchase records remain visible in the communication feed as external events.

The current five-agent routing model has three estimated cost components (materials, production, warehouse handling), two sequential service stages after sourcing (production and handling), and reliability based on the weakest allocated supplier, factory and warehouse. Direct handoff adds no separately modeled cost, duration or reliability. The dated baseline and trial CSV were regenerated for this configuration. Historical records from the prior configuration remain intact in the underlying ledger; prior comparisons are labeled historical rather than treated as current.

**Centralized communication:** the four operational agents connect only to the Coordinator. Logical peer messages are recorded as two broker hops (source to Coordinator, then Coordinator to final recipient), not duplicated business actions. The network animates only these links. Customer demand and operator input are external events, not agent links. Earlier peer-to-peer records remain in the original ledger; they are excluded from the current star-topology feed.
