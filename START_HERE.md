# SupplyChainAI | Start here

Open **Launch.cmd**. The opening screen is **Coordinator**. Use **Inventory** to register products and **Supplier** to enter offers before creating orders.

## Reproduce the operating workflow

For an isolated practice ledger, run `python -B server.py --port 8770 --database data/practice.sqlite3 --open` from the project directory.

1. Register product `KIT` with four finished units. Add supplier **Primary** with 8 units at $8.00, 2 days and 99% reliability. Add **Backup East** with 5 at $10.00, 3 days and 96%, and **Backup West** with 3 at $11.00, 4 days and 94%.
2. Create a 12-unit retailer order using Balanced priorities and open its detail. Confirm that Primary was awarded eight units and four finished units are reserved. Trace the request, bids and awards in **Order history**.
3. Select **Withdraw accepted supplier** and choose Primary. The server preserves the four finished units and combines the two backup offers. Inspect the new dispatch and delivery estimates, elapsed server recovery time, and stock release and recommitment.
4. Confirm the materials, production, warehouse receipt, dispatch and delivery in order. Enter the recorded carrier and shipment reference at dispatch. Verify that the warehouse reserve changes from four to twelve after receipt and from twelve to zero at dispatch.
5. For a timeout run, start an isolated instance without the two backup offers. Withdraw Primary. After 120 seconds the warehouse releases the finished units and the order is marked **Unfulfilled**.
6. In **Coordinator**, start the simulation to initialize the shelves, then pause shopper activity. Open **Market simulation** and apply a demand spike greater than the available shelf stock. Check unmet units, the inventory position and the resulting replenishment order.

## Evidence for the discussion

**Replenishment planning** uses recorded demand and saves recommendations as orders. **Forecast benchmark** and **Withdrawal benchmark** provide controlled comparisons. In the withdrawal benchmark, compare all paired trials first, then select **Incumbent reinstated**, **All bids withheld**, or **Delayed duplicate bid** to examine individual cases. Click **Measure throughput** for the load checks.

See [FINAL_DISCUSSION.md](FINAL_DISCUSSION.md) for the rubric mapping, assumptions, equations, example order trace and measured comparisons.
