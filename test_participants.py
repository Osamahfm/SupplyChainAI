import unittest
from supplychain.participants import service_bid, supplier_bid
from supplychain.routing import rank_routes, DEFAULT, FACTORIES, WAREHOUSES

class ParticipantTests(unittest.TestCase):
    def test_local_economics(self):
        for role, options in [('Factory',FACTORIES),('Warehouse',WAREHOUSES)]:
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
            self.assertEqual(len(p['fees']),3)
            self.assertEqual({b['role'] for b in p['bids']},{'Factory','Warehouse'})
            self.assertEqual(p['speed'],2+sum(b['days'] for b in p['bids']))
            self.assertNotIn('carrier',p)


    def test_balanced_policy_and_active_agents(self):
        from supplychain.routing import balanced_score, score_factors, score_with_preferences
        offers=[dict(id=1,supplier="A",available=20,cents=100,days=2,reliability=98),
                dict(id=2,supplier="B",available=20,cents=180,days=1,reliability=99)]
        plans=rank_routes(offers,12,10,DEFAULT)
        for p,factors in zip(plans,score_factors(plans,DEFAULT)):
            self.assertEqual(p["score"],balanced_score(p["agent_utilities"]))
            self.assertEqual(p["score"],score_with_preferences(p,factors,DEFAULT))
            self.assertTrue(all(0<=u<=1 for u in p["agent_utilities"].values()))
            self.assertEqual(p["stakeholder_values"]["supplier"],p["fees"][0])
            self.assertEqual(p["stakeholder_values"]["factory"],p["bids"][0]["profit"])
            self.assertEqual(p["stakeholder_values"]["warehouse"],p["bids"][1]["cost"])
        self.assertEqual(plans[0]["score"],max(p["score"] for p in plans))
        self.assertGreater(balanced_score(dict(a=.6,b=.6,c=.6,d=.6)),balanced_score(dict(a=1,b=1,c=.4,d=0)))
        self.assertTrue(all(set(p["agent_utilities"])=={"retailer","warehouse"} for p in rank_routes([],12,0,DEFAULT)))
