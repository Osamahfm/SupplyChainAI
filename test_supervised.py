import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from supplychain import agents, recovery
from supplychain.operations import Conflict, command, initialize, snapshot
from supplychain.planning import history


class SupervisedWorkflowTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.db = Path(home.name) / "workspace.sqlite3"
        initialize(self.db)
        self.number = 0
        self.send("product",sku="KIT",name="Assembly kit",quantity=4)

    def send(self, action, **payload):
        self.number += 1
        return command(self.db,dict(action=action,request_id=str(self.number),**payload))

    def offers(self, backups=True):
        self.send("offer",sku="KIT",supplier="Primary",available=8,cents=800,days=2,reliability=99)
        if backups:
            self.send("offer",sku="KIT",supplier="Backup East",available=5,cents=1000,days=3,reliability=96)
            self.send("offer",sku="KIT",supplier="Backup West",available=3,cents=1100,days=4,reliability=94)

    def order(self, oid):
        return next(row for row in snapshot(self.db)["orders"] if row["id"]==oid)

    def award(self):
        oid = self.send("order",sku="KIT",customer="Shop One",quantity=12,autonomous=True,supervised=True)["order"]
        stamp = time.time()+3
        agents.tick(self.db,stamp)
        agents.tick(self.db,stamp+3)
        self.assertEqual(self.order(oid)["stage"],"Awaiting materials")
        return oid

    def withdraw(self, oid):
        state=snapshot(self.db)
        accepted=next(row for row in state["purchases"] if row["order_id"]==oid and row["supplier"]=="Primary")
        request=dict(order=oid,offer_id=accepted["offer_id"],expected_award=self.order(oid)["awardVersion"])
        self.send("withdraw_supplier",**request)
        with self.assertRaises(Conflict):
            self.send("withdraw_supplier",**request)
        return self.order(oid)["recoveryRounds"][-1]["withdrawnAt"]/1000

    def test_award_recovery_and_confirmed_delivery_survive_restart(self):
        self.offers()
        oid=self.award()
        original=self.order(oid)["first_due"]
        self.assertFalse(agents.tick(self.db,time.time()+60))
        start=self.withdraw(oid)
        self.assertEqual(self.order(oid)["reserved"],4)
        self.assertIsNone(self.order(oid)["current_due"])
        self.assertEqual(snapshot(self.db)["purchases"],[])
        initialize(self.db)
        agents.tick(self.db,start+3)
        agents.tick(self.db,start+6)
        recovered=self.order(oid)
        self.assertEqual(recovered["stage"],"Awaiting materials")
        self.assertEqual(recovered["first_due"],original)
        self.assertGreater(recovered["current_due"],original)
        self.assertEqual(recovered["recoveryRounds"][0]["committedAt"]-recovered["recoveryRounds"][0]["withdrawnAt"],6000)
        self.assertEqual(sum(row["qty"] for row in snapshot(self.db)["purchases"]),8)
        self.assertEqual(len(snapshot(self.db)["bid_history"][oid]),9)
        self.assertFalse(agents.tick(self.db,start+20))
        for stage in ("Awaiting materials","In production","Awaiting warehouse receipt"):
            self.send("confirm_handoff",order=oid,expected=stage)
        self.assertEqual(self.order(oid)["reserved"],12)
        with self.assertRaises(Conflict):
            self.send("confirm_handoff",order=oid,expected="Awaiting warehouse receipt")
        with self.assertRaises(ValueError):
            self.send("confirm_handoff",order=oid,expected="Ready to dispatch",carrier="Actual carrier")
        self.assertEqual(self.order(oid)["reserved"],12)
        self.send("confirm_handoff",order=oid,expected="Ready to dispatch",carrier="Actual carrier",tracking="SHIP-42")
        self.send("confirm_handoff",order=oid,expected="In transit")
        initialize(self.db)
        delivered=self.order(oid)
        self.assertEqual((delivered["stage"],delivered["reserved"],delivered["tracking"]),("Delivered",0,"SHIP-42"))
        self.assertIsNotNone(delivered["delivered_at"])

    def test_timeout_returns_finished_inventory_and_prevents_dispatch(self):
        self.offers(backups=False)
        oid=self.award()
        start=self.withdraw(oid)
        agents.tick(self.db,start+3)
        agents.tick(self.db,start+6)
        self.assertEqual(self.order(oid)["agent_phase"],"recovery_wait")
        agents.tick(self.db,start+recovery.WINDOW_SECONDS+1)
        state=snapshot(self.db)
        self.assertEqual((self.order(oid)["stage"],self.order(oid)["reserved"]),("Unfulfilled",0))
        self.assertEqual(self.order(oid)["recoveryRounds"][0]["unmet"],12)
        self.assertEqual(state["products"][0]["stock"],4)
        self.assertEqual(state["offers"][0]["available"],8)
        self.assertEqual(state["purchases"],[])
        self.assertFalse(agents.tick(self.db,start+1000))

    def test_pending_recovery_uses_capacity_recorded_before_timeout(self):
        self.offers(backups=False)
        oid=self.award()
        start=self.withdraw(oid)
        agents.tick(self.db,start+3)
        agents.tick(self.db,start+6)
        self.assertEqual(self.order(oid)["recoveryRounds"][0]["pending"]["shortage"],8)
        self.send("offer",sku="KIT",supplier="New capacity",available=8,cents=1150,days=3,reliability=95)
        agents.tick(self.db,start+12)
        self.assertEqual(self.order(oid)["stage"],"Awaiting materials")
        self.assertEqual(self.order(oid)["reserved"],4)
        self.assertEqual([(p["supplier"],p["qty"]) for p in snapshot(self.db)["purchases"]],[("New capacity",8)])

    def test_market_demand_spike_records_unmet_units_and_one_reorder(self):
        self.send("market_start")
        self.send("market_stop")
        shelf=snapshot(self.db)["market"]["shelves"][0]
        result=self.send("market_demand",sku=shelf["sku"],quantity=shelf["shelf"]+7)
        self.assertEqual(result["unmet"],7)
        self.assertEqual(self.order(result["order"])["qty"],shelf["target"])
        self.assertNotIn("order",self.send("market_demand",sku=shelf["sku"],quantity=2))
        self.assertEqual(len(snapshot(self.db)["market"]["orders"]),1)

    def test_observed_demand_and_scheduled_release(self):
        today=datetime.now(timezone.utc).date()
        days=[dict(day=(today-timedelta(days=offset)).isoformat(),quantity=offset) for offset in range(14,0,-1)]
        self.assertEqual(self.send("demand_history",sku="KIT",customer="Shop One",rows=days),{"saved":14})
        self.assertEqual(history(self.db,"KIT","shop one")["rows"],days)
        with self.assertRaises(ValueError):
            self.send("demand_history",sku="KIT",customer="Shop One",rows=[{**days[0],"quantity":-1}])
        release=(today+timedelta(days=5)).isoformat()
        oid=self.send("order",sku="KIT",customer="Shop One",quantity=4,autonomous=True,supervised=True,release_on=release)["order"]
        self.assertTrue(self.order(oid)["release_at"].startswith(release))
        self.assertFalse(agents.tick(self.db,time.time()+30))
        self.assertEqual(self.order(oid)["reserved"],0)
