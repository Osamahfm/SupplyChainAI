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
            self.assertTrue(any(e['sender']=='Customer' and e['recipient']=='Retailer' for e in state['events']))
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

    def test_two_retailers_have_independent_demand_and_preferences(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "two-retailers.db"
            initialize(path)
            command(path, dict(action="market_start", request_id="start"))
            command(path, dict(action="market_stop", request_id="stop"))
            prefs = {"Retailer A": dict(cost=100,speed=0,reliability=0),
                     "Retailer B": dict(cost=0,speed=100,reliability=0)}
            initial = snapshot(path)["market"]["shelves_by_retailer"]
            sku=initial["Retailer A"][0]["sku"]
            for role, weights in prefs.items():
                command(path, dict(action="agent_preferences", role="Retailer", customer=role,
                                   preferences=weights, request_id=role))
            a = command(path, dict(action="market_demand", retailer="Retailer A",sku=sku,
                                   quantity=100,request_id="a"))["order"]
            state = snapshot(path)
            self.assertEqual(state["market"]["shelves_by_retailer"]["Retailer B"],initial["Retailer B"])
            b = command(path, dict(action="market_demand", retailer="Retailer B",sku=sku,
                                   quantity=100,request_id="b"))["order"]
            state = snapshot(path)
            self.assertEqual(state["decisions"][a]["weights"],prefs["Retailer A"])
            self.assertEqual(state["decisions"][b]["weights"],prefs["Retailer B"])
            self.assertEqual({o["customer"] for o in state["orders"]},set(prefs))
            for role in prefs:
                shelf=state["market"]["shelves_by_retailer"][role][0]
                self.assertEqual(shelf["pending"],shelf["target"])
            initialize(path)
            self.assertEqual(snapshot(path)["market"]["shelves_by_retailer"],state["market"]["shelves_by_retailer"])

    def test_legacy_freshway_stock_and_preferences_are_retained(self):
        from contextlib import closing
        from supplychain.operations import connect
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"legacy.db"
            initialize(path)
            with closing(connect(path)) as db, db:
                db.execute("INSERT INTO products VALUES('LEGACY','Legacy product',0)")
                db.execute("INSERT INTO market_shelves VALUES('LEGACY','Pantry',2,4,16,9)")
                db.execute("INSERT INTO retailer_profiles VALUES('Freshway Market',?)",
                           ('{"cost": 20, "speed": 40, "reliability": 40}',))
            initialize(path)
            state=snapshot(path)
            a=state["market"]["shelves_by_retailer"]["Retailer A"][0]
            b=state["market"]["shelves_by_retailer"]["Retailer B"][0]
            self.assertEqual((a["shelf"],a["sold"]), (2,9))
            self.assertEqual((b["shelf"],b["sold"]), (5,0))
            self.assertEqual(state["profiles"]["Retailer A"],state["profiles"]["Freshway Market"])
