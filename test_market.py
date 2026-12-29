import tempfile
import unittest
from pathlib import Path

from supplychain.agents import tick
from supplychain.operations import command, initialize, snapshot


class MarketTest(unittest.TestCase):
    def test_sale_reorder_and_receipt_survive_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "market.db"
            initialize(path)
            command(path, dict(action="market_start", request_id="start"))
            clock = 2100000000
            tick(path, clock)
            state = snapshot(path)
            item = next(s for s in state["market"]["shelves"] if s["sold"])
            self.assertEqual(item["pending"] + item["shelf"], item["target"])
            self.assertEqual(len(state["orders"]), 1)
            command(path, dict(action="market_stop", request_id="stop"))
            initialize(path)
            for step in range(1, 20):
                tick(path, clock + 10 * step)
            state = snapshot(path)
            shelf = next(s for s in state["market"]["shelves"] if s["sku"] == item["sku"])
            self.assertEqual(state["orders"][0]["stage"], "Delivered")
            self.assertEqual((shelf["pending"], shelf["shelf"], shelf["sold"]),
                             (0, item["target"], item["sold"]))
