import unittest
from supplychain.participants import service_bid, supplier_bid
from supplychain.routing import rank_routes, DEFAULT, FACTORIES, WAREHOUSES, CARRIERS

class ParticipantTests(unittest.TestCase):
    def test_local_economics(self):
        for role, options in [('Factory',FACTORIES),('Warehouse',WAREHOUSES),('Carrier',CARRIERS)]:
            for option in options:
                bid=service_bid(role,option,20)
                self.assertTrue(bid['accepted'])
                self.assertEqual(bid['profit'],bid['price']-bid['cost'])
                self.assertGreaterEqual(bid['profit'],0)
        self.assertEqual(service_bid('Warehouse',WAREHOUSES[0],20)['days'],1)
    def test_supplier_revenue_policy_and_route_accounting(self):
        offer=dict(id=1,supplier='S',available=20,cents=100,days=2,reliability=98)
        self.assertEqual(supplier_bid(offer,10)['cents'],110)
        self.assertEqual(offer['cents'],100)
        for p in rank_routes([offer],12,10,DEFAULT):
            self.assertEqual(p['cost'],sum(p['fees']))
            self.assertEqual(p['fees'][0],1100)
            self.assertEqual(p['fees'][1:],[b['price'] for b in p['bids']])
