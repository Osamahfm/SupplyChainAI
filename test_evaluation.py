import unittest
from unittest.mock import patch
from supplychain.evaluation import evaluate_knowledge, model_info
from supplychain.participants import supplier_bid, service_bid
from supplychain.routing import FACTORIES, WAREHOUSES


class EvaluationTests(unittest.TestCase):
    def test_local_baseline_never_calls_provider_even_with_configured_key(self):
        with patch.dict('os.environ', {'GROQ_API_KEY':'test', 'GROQ_MODEL':'test-model'}), patch('supplychain.knowledge.urlopen') as call:
            report = evaluate_knowledge()
            self.assertEqual(report['cases'], 5)
            self.assertEqual(report['passed'], 5)
            self.assertEqual(report['provider_answers'], 0)
            self.assertTrue(model_info()['configured'])
            self.assertEqual(model_info()['model'], 'test-model')
            self.assertNotIn('test', model_info().keys())
            call.assert_not_called()

    def test_bid_objectives_are_auditable(self):
        bid = supplier_bid({'cents':100, 'available':20},10)
        self.assertEqual(bid['objective_value'],bid['cents']*10*bid['award_probability'])
        factory = service_bid('Factory', FACTORIES[0], 20)
        self.assertEqual(factory['objective_value'],factory['profit']*factory['award_probability'])
        warehouse = service_bid('Warehouse', WAREHOUSES[0],20)
        self.assertEqual(warehouse['objective_value'],-warehouse['cost'])
