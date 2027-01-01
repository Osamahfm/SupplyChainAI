import tempfile
import unittest
from pathlib import Path
from supplychain.operations import initialize, command, snapshot
from supplychain.agents import tick
from supplychain.routing import balanced_score
from supplychain.participants import supplier_bid, service_bid


class PreferencesTests(unittest.TestCase):
    def test_preferences_are_persisted_without_placing_orders(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "ledger.sqlite3"
            initialize(path)
            def issue(action, **data):
                import uuid
                return command(path, dict(action=action, request_id=uuid.uuid4().hex, **data))

            weights = dict(cost=20, speed=60, reliability=20)
            policy = dict(Coordinator=60, Supplier=0, Factory=0, Warehouse=0)
            issue("agent_preferences", role="Retailer", customer="Demo", preferences=weights)
            for role, value in policy.items():
                issue("agent_preferences", role=role, value=value)
            initialize(path)
            state = snapshot(path)
            self.assertEqual(state["agent_preferences"], policy)
            self.assertEqual(state["profiles"]["Demo"], weights)
            self.assertFalse(state["orders"])
            with self.assertRaises(ValueError):
                issue("agent_preferences", role="Coordinator", value=101)
            with self.assertRaises(ValueError):
                issue("agent_preferences", role="Retailer", customer="Demo", preferences=dict(cost=100))
            oid = issue("agent_run", customer="Demo", quantity=12)["order"]
            for i in range(100):
                if not tick(path, 2000000000 + i*10):
                    break
            decision = snapshot(path)["decisions"][oid]
            self.assertEqual(decision["weights"], weights)
            self.assertTrue(decision["ranked"])
            for plan in decision["ranked"]:
                self.assertEqual(plan["agent_policy"], policy)
                self.assertEqual(plan["fairness_weight"], 60)
                self.assertEqual(plan["score"], balanced_score(plan["agent_utilities"], 60))
                self.assertTrue(all(bid.get("markup", 0) == 0 for bid in plan["bids"]))
            issue("agent_preferences", role="Coordinator", value=10)
            issue("agent_preferences", role="Retailer", customer="Demo", preferences=dict(cost=100, speed=0, reliability=0))
            state = snapshot(path)
            self.assertEqual(len(state["orders"]), 1)
            self.assertEqual(state["decisions"][oid], decision)

    def test_bid_preferences_constrain_economic_choices(self):
        offer = dict(available=10, cents=100)
        self.assertEqual(supplier_bid(offer, 10, 0)["markup"], 0)
        self.assertEqual(supplier_bid(offer, 10, 25)["markup"], 10)
        for role in ("Factory", "Warehouse"):
            bid = ("Demo", 100, 3, 10, .95)
            self.assertEqual(service_bid(role, bid, 10, 0)["markup"], 0)
            self.assertGreater(service_bid(role, bid, 10, 25)["markup"], 0)


if __name__ == "__main__":
    unittest.main()
