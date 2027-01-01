"""Regression tests for inventory accounting, concurrent orders and restart recovery."""
import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from supplychain.operations import command, Conflict, initialize, snapshot

class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "workspace.sqlite3"
        initialize(self.path)
        self.send("product", sku="KIT", name="Assembly kit", quantity=4)

    def send(self, action, **values):
        return command(self.path, dict(request_id=uuid.uuid4().hex, action=action, **values))

    def test_shortage_to_delivery(self):
        oid = self.send("order", sku="KIT", customer="Retailer", quantity=12)["order"]
        def current():
            return snapshot(self.path)["orders"][0]
        self.assertEqual((current()["stage"], current()["reserved"]), ("Awaiting stock", 4))
        self.send("receive", sku="KIT", quantity=1)
        for supplier, price, units in [("East", 500, 4), ("West", 600, 5)]:
            self.send("offer", supplier=supplier, sku="KIT", cents=price, days=2, reliability=98, available=units)
        self.send("advance", order=oid, expected="Awaiting stock")
        state = snapshot(self.path)
        self.assertEqual([(p["supplier"],p["qty"]) for p in state["purchases"]], [("East",4),("West",3)])
        self.send("hold", order=oid, expected="Awaiting materials", note="Inspection pending")
        with self.assertRaises(Conflict):
            self.send("advance", order=oid, expected="Awaiting materials")
        self.send("release", order=oid, expected="Awaiting materials", note="Inspection passed")
        for stage in ["Awaiting materials","In production","Awaiting warehouse receipt"]:
            self.send("advance", order=oid, expected=stage)
        self.assertEqual(current()["reserved"], 12)
        with self.assertRaises(ValueError):
            self.send("advance", order=oid, expected="Ready to dispatch")
        self.assertEqual(current()["stage"], "Ready to dispatch")
        self.send("advance", order=oid, expected="Ready to dispatch", tracking="SHIP-1")
        self.send("advance", order=oid, expected="In transit")
        initialize(self.path)
        self.assertEqual((current()["stage"], current()["reserved"], current()["tracking"]), ("Delivered",0,"SHIP-1"))
        self.assertEqual(sum(o["available"] for o in snapshot(self.path)["offers"]),2)
        self.assertTrue(any(e["sender"]=="Factory" and "East" in e["message"] for e in state["events"]))

    def test_duplicate_retry_and_concurrent_reservations(self):
        data = dict(request_id="retry", action="order", sku="KIT", customer="One", quantity=3)
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(lambda _: command(self.path, data), range(2)))
        self.assertEqual(responses[0], responses[1])
        with self.assertRaises(Conflict):
            command(self.path, dict(data, quantity=4))
        with ThreadPoolExecutor(2) as pool:
            list(pool.map(lambda n: self.send("order", sku="KIT", customer=str(n), quantity=1), range(2)))
        s = snapshot(self.path)
        self.assertEqual(len(s["orders"]),3)
        self.assertEqual(sum(o["reserved"] for o in s["orders"]),4)
        self.assertEqual(s["products"][0]["stock"],0)
        self.assertEqual(sorted(o["stage"] for o in s["orders"]),["Awaiting stock","Ready to dispatch","Ready to dispatch"])

if __name__ == "__main__":
    unittest.main()
