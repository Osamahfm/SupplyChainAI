# Independent economic participants

Launch as before using Launch.cmd. New autonomous orders (including automatic supermarket orders) use a single-round contract-net-inspired bidding process. The Coordinator requests bids, ranks feasible combinations using the balanced stakeholder objective (retailer priorities are one role's input), and records awards and rejections. Existing historical decisions are unchanged. The manual operator-only legacy workflow and standalone Recovery Lab retain their original policies.

- Retailer: reorder threshold and outstanding inventory prevent duplicate replenishment; cost, speed and reliability weights represent purchase cost and stockout-risk proxies.
- Supplier: chooses the unit price maximizing expected revenue from base, +10%, +25% price alternatives with assumed award probabilities 95%, 90%, 60%. Capacity is the actual remaining offer quantity.
- Factory: chooses a profitable production quote maximizing expected profit over three markups (0%, 10%, 25%) with assumed award probabilities 95%, 80%, 45%. Modeled operating cost is 65% of base fee.
- Warehouse: minimizes modeled handling/holding expense per job; premium options can expedite clearance by one day, with a minimum of one day. Cost is 55% of base fee plus two cents per unit-day. Quotes must cover cost.
- Coordinator: neutral contract award broker balancing all active role utilities, not a profit-seeking participant.

The warehouse hands finished orders directly to the retailer. The customer is an external demand source, not an agent.

All amounts are integer cents. Provider economics appear in order details. The live network shows exactly the five agents in a star topology, with each peer notice explicitly relayed in two Coordinator hops. These are local economic policies in one Python process, not independently deployed agents or a formal FIPA implementation. Bids are evaluated synchronously within the award transaction; message events record the negotiation. Award probabilities and cost ratios are illustrative assumptions, not learned or calibrated data. Supplier revenue is shown without profit because supplier cost is not modeled. The retailer's stockout risk is represented indirectly by lead time and reliability; no explicit stockout penalty or purchasing budget is implemented. Warehouse stock remains pooled; service capacity is modeled by batch duration rather than shared time-slot reservations. There is no multi-round bargaining or global equilibrium guarantee.


## Balanced coordinator objective (balanced-v1)
For each feasible route, normalize the retailer's cost (lower), lead time (lower), and reliability (higher) across the candidate set, then combine using the retailer's saved weights. Normalize supplier contracted revenue and factory contracted profit from low to high, and warehouse modeled handling cost from high to low. Equal values receive utility 1 for all candidates. Finished-stock orders exclude supplier and factory utilities.

Score = 70 * mean(active role utilities) + 30 * min(active role utilities), where each utility is in [0,1]. The 70/30 policy is an explicit modeling choice, not a learned parameter. Ties retain the cost, time, reliability, facility ordering. Each role has equal standing in the mean; the minimum term rewards the least-served role. Suppliers are represented by aggregate contracted revenue, not individual supplier fairness or profit. Actual contract economics are used after award, not probability-adjusted bid values. Candidate generation includes low and high cost supplier mixes and supplier-first mixes within lead/reliability constraints, not exhaustive allocation optimization.

New awards and the live withdrawal benchmark use balanced-v1; historical ledger awards and frozen benchmark reports are not recalculated. New comparisons and what-if previews use the saved policy; retailer-only historical scores are labeled. No guarantee of equal outcomes or Nash equilibrium.
