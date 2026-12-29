import tempfile
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from supplychain.agents import tick
from supplychain.operations import command, initialize, snapshot

class AgentTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"ledger.sqlite3"
        initialize(self.path)
        self.clock=2000000000

    def issue(self,action,**values):
        return command(self.path,dict(action=action,request_id=uuid.uuid4().hex,**values))

    def drive(self):
        for _ in range(100):
            self.clock+=10
            if not tick(self.path,self.clock):
                break

    def test_unattended_orders_recover_and_resume(self):
        with ThreadPoolExecutor(2) as pool:
            ids=list(pool.map(lambda _:self.issue("agent_run")["order"],range(2)))
        for i in range(9):
            tick(self.path,self.clock+i*10)
        self.clock+=100
        initialize(self.path)
        self.drive()
        state=snapshot(self.path)
        self.assertEqual({o["id"] for o in state["orders"]},set(ids))
        for o in state["orders"]:
            self.assertEqual((o["stage"],o["agent_phase"],o["reserved"]),("Delivered","done",0))
            self.assertEqual(o["tracking"],"VIRTUAL-"+o["id"][3:])
            self.assertEqual(sum(p["qty"] for p in state["purchases"] if p["order_id"]==o["id"]),o["build"])
        self.assertEqual(sum(p["qty"] for p in state["purchases"]),20)
        self.issue("agent_run")
        self.drive()
        state=snapshot(self.path)
        self.assertEqual(state["orders"][0]["stage"],"Delivered")
        actors = {e[key] for e in state["events"] for key in ("sender", "recipient")}
        self.assertEqual(actors, {"Coordinator", "Factory", "Warehouse", "Retailer", "Supplier", "Carrier"})

    def test_custom_shortage_waits_without_inventing_stock(self):
        self.issue("product",sku="KIT",name="Kit",quantity=0)
        oid=self.issue("order",sku="KIT",quantity=5,customer="Shop",autonomous=True)["order"]
        self.drive()
        self.assertEqual(snapshot(self.path)["orders"][0]["agent_phase"],"waiting")
        self.issue("hold",order=oid,expected="Awaiting stock",note="Inspection")
        self.issue("receive",sku="KIT",quantity=5)
        self.drive()
        self.assertEqual(snapshot(self.path)["products"][0]["stock"],5)
        self.issue("release",order=oid,expected="Awaiting stock",note="Released")
        self.drive()
        self.assertEqual(snapshot(self.path)["orders"][0]["stage"],"Delivered")
        self.assertEqual(snapshot(self.path)["products"][0]["stock"],0)


    def test_retailer_priorities_change_executed_route(self):
        winners={}
        for metric in ("cost","speed","reliability"):
            # Compare identical starting inventories and bids for all three retailers.
            self.path=Path(self.tmp.name)/(metric+".sqlite3")
            initialize(self.path)
            weights={k:int(k==metric)*100 for k in ("cost","speed","reliability")}
            oid=self.issue("agent_run", customer="My shop", quantity=12, preferences=weights)["order"]
            self.drive()
            state=snapshot(self.path)
            ranked=state["decisions"][oid]["ranked"]
            first=ranked[0]
            target=(max if metric=="reliability" else min)(plan[metric] for plan in ranked)
            self.assertEqual(first[metric],target)
            self.assertEqual(state["orders"][0]["carrier"],first["carrier"])
            self.assertEqual(state["orders"][0]["customer"],"My shop")
            self.assertEqual(state["orders"][0]["stage"],"Delivered")
            self.assertEqual({p["supplier"]:p["qty"] for p in state["purchases"]},
                             {p["supplier"]:p["qty"] for p in first["parts"]})
            second=self.issue("agent_run",customer="My shop")["order"]
            self.assertEqual(snapshot(self.path)["decisions"][second]["weights"],weights)
            winners[metric]=(first["factory"],first["carrier"],first["warehouse"])
        self.assertEqual(len(set(winners.values())),3)

    def test_invalid_preferences_rollback_and_stock_only_routing(self):
        self.issue("product",sku="X",name="Kit",quantity=10)
        with self.assertRaises(ValueError):
            self.issue("order",autonomous=True,sku="X",customer="shop",quantity=2,preferences={"speed":150})
        self.assertFalse(snapshot(self.path)["orders"])
        oid=self.issue("order",autonomous=True,sku="X",customer="shop",quantity=2)["order"]
        self.drive()
        ranked=snapshot(self.path)["decisions"][oid]["ranked"]
        self.assertEqual(len(ranked),6)
        self.assertTrue(all(p["factory"]=="From stock" and not p["parts"] for p in ranked))
