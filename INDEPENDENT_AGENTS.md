# Independent economic participants

Launch as before using Launch.cmd. New autonomous orders (including automatic supermarket orders) use a single-round contract-net-inspired bidding process. The Coordinator requests bids, ranks feasible combinations using the retailer's saved cost/speed/reliability preferences, and records awards and rejections. Existing historical decisions are unchanged. The manual operator-only legacy workflow and standalone Recovery Lab retain their original policies.

- Retailer: reorder threshold and outstanding inventory prevent duplicate replenishment; cost, speed and reliability weights represent purchase cost and stockout-risk proxies.
- Supplier: chooses the unit price maximizing expected revenue from base, +10%, +25% price alternatives with assumed award probabilities 95%, 90%, 60%. Capacity is the actual remaining offer quantity.
- Factory: chooses a profitable production quote maximizing expected profit over three markups (0%, 10%, 25%) with assumed award probabilities 95%, 80%, 45%. Modeled operating cost is 65% of base fee.
- Warehouse: minimizes modeled handling/holding expense per job; premium options can expedite clearance by one day, with a minimum of one day. Cost is 55% of base fee plus two cents per unit-day. Quotes must cover cost.
- Coordinator: neutral contract award broker applying retailer preferences, not a profit-seeking participant.

Transport is a contracted service. Its quotes use the factory's markup alternatives and probabilities, with 70% of base fee as modeled operating cost.

All amounts are integer cents. Provider economics appear in order details. The live network shows the five agents and the transport service. These are local economic policies in one Python process, not independently deployed agents or a formal FIPA implementation. Bids are evaluated synchronously within the award transaction; message events record the negotiation. Award probabilities and cost ratios are illustrative assumptions, not learned or calibrated data. Supplier revenue is shown without profit because supplier cost is not modeled. The retailer's stockout risk is represented indirectly by lead time and reliability; no explicit stockout penalty or purchasing budget is implemented. Warehouse stock remains pooled; service capacity is modeled by batch duration rather than shared time-slot reservations. There is no multi-round bargaining or global equilibrium guarantee.
