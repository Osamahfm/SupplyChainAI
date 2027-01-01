import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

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
        self.assertEqual(len(snapshot(self.db)["bid_history"][oid]),6)
        self.assertFalse(agents.tick(self.db,start+20))
        for stage in ("Awaiting materials","In production","Awaiting warehouse receipt"):
            self.send("confirm_handoff",order=oid,expected=stage)
        self.assertEqual(self.order(oid)["reserved"],12)
        with self.assertRaises(Conflict):
            self.send("confirm_handoff",order=oid,expected="Awaiting warehouse receipt")
        with self.assertRaises(ValueError):
            self.send("confirm_handoff",order=oid,expected="Ready to dispatch")
        self.assertEqual(self.order(oid)["reserved"],12)
        self.send("confirm_handoff",order=oid,expected="Ready to dispatch",tracking="SHIP-42")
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

    def test_concurrent_replenishment_and_case_insensitive_planning_guard(self):
        release=(datetime.now(timezone.utc).date()+timedelta(days=2)).isoformat()
        payload=dict(action="replenish",sku="KIT",quantity=90,release_on=release,buyer_deadline=release)

        def submit(customer):
            data={**payload,"customer":customer,"request_id":uuid4().hex}
            try:
                return command(self.db,data)
            except Conflict:
                return None

        with ThreadPoolExecutor(max_workers=2) as workers:
            results=list(workers.map(submit,["Buyer One","  buyer ONE  "]))
        [winner]=[result for result in results if result]
        oid=winner["order"]
        self.assertEqual(history(self.db,"KIT","BUYER one")["blocked_by"]["order"],oid)
        self.assertEqual(len(snapshot(self.db)["orders"]),1)
        self.assertIsNotNone(submit("Different Buyer"))

    def test_replenishment_can_resume_after_delivery(self):
        buyer=dict(sku="KIT",customer="Buyer One",quantity=1)
        first=self.send("replenish",**buyer)["order"]
        self.assertEqual(history(self.db,"KIT","Buyer One")["blocked_by"]["order"],first)
        with self.assertRaises(Conflict):
            self.send("replenish",**buyer)
        agents.tick(self.db,time.time()+3)
        self.send("confirm_handoff",order=first,expected="Ready to dispatch",tracking="TRACK")
        self.send("confirm_handoff",order=first,expected="In transit")
        self.assertIsNone(history(self.db,"KIT","Buyer One")["blocked_by"])
        self.assertNotEqual(self.send("replenish",**buyer)["order"],first)

    def test_unknown_receipt_blocks_replenishment_but_promised_order_is_visible(self):
        buyer=dict(sku="KIT",customer="Buyer One",quantity=1)
        order=self.send("order",autonomous=True,supervised=True,**buyer)["order"]
        self.assertEqual(history(self.db,"KIT","Buyer One")["blocked_by"]["order"],order)
        with self.assertRaises(Conflict):
            self.send("replenish",**buyer)
        agents.tick(self.db,time.time()+3)
        view=history(self.db,"KIT","buyer ONE")
        self.assertIsNone(view["blocked_by"])
        self.assertEqual(view["receipts"],[dict(day=self.order(order)["current_due"][:10],quantity=1)])

    def test_actual_delivery_kpis_use_the_buyer_deadline(self):
        today=datetime.now(timezone.utc).date()
        past=(today-timedelta(days=1)).isoformat()
        future=(today+timedelta(days=1)).isoformat()
        buyer=dict(sku="KIT",customer="Buyer One",quantity=1,autonomous=True,supervised=True)
        on_time=self.send("order",buyer_deadline=future,**buyer)["order"]
        late=self.send("order",buyer_deadline=past,**buyer)["order"]
        pending=self.send("order",buyer_deadline=past,**buyer)["order"]
        self.send("order",**buyer)
        for _ in range(4):
            agents.tick(self.db,time.time()+3)
        for oid in (on_time,late):
            self.send("confirm_handoff",order=oid,expected="Ready to dispatch",tracking="TRACK")
            self.send("confirm_handoff",order=oid,expected="In transit")
        result=snapshot(self.db)
        self.assertEqual(self.order(on_time)["buyer_due_at"],future+"T23:59:59.999+00:00")
        self.assertEqual(self.order(on_time)["buyer_delivery_status"],"on_time")
        self.assertEqual(self.order(late)["buyer_delivery_status"],"late")
        self.assertGreater(self.order(late)["current_due"],self.order(late)["delivered_at"])
        self.assertEqual(self.order(pending)["buyer_delivery_status"],"overdue")
        metrics=result["delivery_kpis"]
        self.assertEqual((metrics["on_time"],metrics["late"],metrics["overdue"],metrics["without_deadline"]),(1,1,1,1))
        self.assertEqual((metrics["confirmed_with_deadline"],metrics["on_time_rate"]),(2,50))

    def test_invalid_deadline_rolls_back_order_and_release_after_deadline_is_rejected(self):
        today=datetime.now(timezone.utc).date()
        buyer=dict(sku="KIT",customer="Buyer One",quantity=1)
        with self.assertRaisesRegex(ValueError,"YYYY-MM-DD"):
            self.send("order",buyer_deadline="2026-02-30",**buyer)
        with self.assertRaisesRegex(ValueError,"scheduled release"):
            self.send("replenish",buyer_deadline=today.isoformat(),
                      release_on=(today+timedelta(days=1)).isoformat(),**buyer)
        self.assertEqual(snapshot(self.db)["orders"],[])
