# SupplyChainAI Operations

On Windows, open **Launch.cmd** with Python 3.10 or newer. The **Coordinator** workspace opens at http://127.0.0.1:8768. Keep the server running for background order processing. Open Launch.cmd again to return to the same workspace. If an old version is using port 8768, close its server window first.

## Work an order

1. In **Inventory**, register a SKU with its available finished stock. Use **Receive stock** for later receipts.
2. In **Supplier**, add one or more capacity offers for the SKU. Enter supplier names, free quantity, unit cost, lead time and reliability.
3. In **Coordinator** or **Retailer**, create an order with the registered SKU and buyer name. Set a buyer delivery deadline if one has been agreed, then choose cost, speed and reliability weights. The selected date ends at 23:59 UTC. The order worker reserves stock, requests bids and records its delivery estimate separately.
4. Open the order or its role workspaces. Confirm material receipt, production completion, warehouse receipt, direct warehouse dispatch and retailer delivery when each event occurs. Enter the dispatch reference. The warehouse hands the order directly to the retailer. An order covered by finished stock starts with dispatch confirmation.
5. Before material receipt, use **Withdraw accepted supplier** on the order to release the superseded material commitments and request alternatives. Finished stock stays reserved during recovery. When a replacement is accepted, the order shows the updated delivery estimate, elapsed server time, cost change and inventory reconciliation. If no alternative can fulfill the order before the 120-second recovery window ends, the system releases the finished stock and marks the units unfulfilled.

The five agent workspaces share the SQLite ledger and order ID. All internal agent communication is routed through the Coordinator (star topology); physical stock transfers are separate. Customer demand is an external input, not an agent. The warehouse records direct dispatch, the retailer confirms delivery, and **Order history** retains the tracking reference. The background worker continues when the browser closes and resumes pending turns after restart. The browser stores the selected retailer as a view preference. Prior browser-simulation records, when present on the same browser origin, can be downloaded from **System overview**.

**Actual delivery performance** in Coordinator shows on-time and late confirmations against buyer deadlines. The on-time rate uses confirmed deliveries with a deadline. Open overdue orders are shown separately.

## Replenishment planning

Open **Replenishment planning**, select an existing SKU and retailer, and save dated daily demand observations. Use at least 14 consecutive complete dates ending yesterday. Enter opening shelf stock and supplier lead time. The Ridge forecast uses those observations and outstanding orders with current delivery estimates. A 60% demand scenario shows how the release date or quantity changes. Set the buyer deadline or accept the first shortage date. **Create replenishment order** saves the selected recommendation to the ledger. A second replenishment for the same retailer and SKU is blocked while the first is open, and the planner links to the blocking order. Orders scheduled for future UTC dates enter sourcing when their release time arrives.

## Evaluation

- **Withdrawal benchmark** compares fixed sourcing with negotiation on 60 matched holdout scenarios. The [dated baseline report](web/reports/withdrawal-baseline-2027-01-01.html) freezes the settings, KPI graphs, and downloadable trial CSV. Run `node scripts/freeze-withdrawal-baseline.js` to capture a new date. Existing reports are preserved.
- Use **Start simulation** or **Pause simulation** in **Coordinator**. Open **Market simulation** to apply a demand spike and inspect sales, unmet demand and the reorder decision.
- **Forecast benchmark** and the standalone allocation lab use synthetic data. The [discussion notes](FINAL_DISCUSSION.md) map the results and the end-to-end workflow to the grading criteria.

## Installation and scope

The ledger lives at `data/operations.sqlite3`. This file is local and ignored by Git. A fresh checkout creates its own ledger on startup. Stop the server before copying it for backup. Use `python -B server.py --database <path> --port <port>` for an isolated workspace. The server binds to loopback for a trusted local workstation. Service bids and reliability are modeled, and operators enter physical confirmations. A shared deployment would need user accounts, access controls and connected ERP, supplier and warehouse and retailer feeds.

The server answers order questions from recorded bids and procedures. To enable the optional Groq integration, configure `GROQ_API_KEY` in the server environment. The default model is `llama-3.3-70b-versatile`, with `GROQ_MODEL` available as an override.

Run `python -B -m unittest discover -v` and `node --test test_withdrawal_benchmark.js test_planning.js test_baseline_report.js` from the project directory to verify the worker, SQLite persistence, deadline KPIs, replenishment, and the frozen baseline.
