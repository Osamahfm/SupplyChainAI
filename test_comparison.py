import json
import os
import re
import tempfile
import threading
import unittest
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen

from server import Handler
from supplychain.agents import tick
from supplychain.comparison import review
from supplychain.knowledge import generate
from supplychain.operations import connect, initialize
from supplychain.routing import rank_routes


class QuietHandler(Handler):
    def log_message(self, *_):
        pass


class ComparisonTests(unittest.TestCase):
    def check_sources(self, response):
        ids = {entry["id"] for entry in response["citations"]}
        cited = set(re.findall(r"\[([^\]]+)\]", response["answer"]))
        self.assertTrue(cited)
        self.assertLessEqual(cited, ids)

    def test_equal_scores_and_single_option(self):
        weights = {"cost":100, "speed":0, "reliability":0}
        plans = rank_routes([], 10, 0, weights)
        first = plans[0]
        tied = dict(first, plan_number=2, warehouse="Tie alternative")
        assessment = review(weights, [first, tied])
        self.assertEqual(assessment["label"], "Equal scores")
        self.assertIn("[TIE-01]", assessment["answer"])
        self.check_sources(assessment)
        single = review(weights, [first])
        self.assertIn("Only one",single["answer"])
        self.check_sources(single)

    def test_five_point_transfer_can_reverse_the_award(self):
        weights = {"cost":51,"speed":49,"reliability":0}
        first = rank_routes([],10,0,weights)[0]
        first={k:v for k,v in first.items() if k not in ("score_policy","agent_utilities","stakeholder_values")}
        affordable = dict(first,plan_number=2,cost=100,speed=5,score=51)
        fast = dict(first,plan_number=1,cost=200,speed=1,score=49)
        report = review(weights,[affordable,fast])
        self.assertEqual(report["label"],"Close and preference-sensitive")
        self.assertIn({"from":"cost","to":"speed","plan":1},report["scenarios"])
        self.check_sources(report)

    def test_live_review_and_retrieval_over_http(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, GROQ_API_KEY=""):
            path = Path(directory)/"ledger.sqlite3"
            initialize(path)
            with ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler) as server:
                server.database = path
                thread = threading.Thread(target=server.serve_forever,daemon=True)
                thread.start()
                try:
                    base = f"http://127.0.0.1:{server.server_port}"

                    def api(endpoint, payload=None):
                        request = Request(base+endpoint)
                        if payload is not None:
                            request.add_header("Content-Type","application/json")
                            request.data=json.dumps(payload).encode()
                        with urlopen(request,timeout=5) as response:
                            return json.load(response)

                    oid = api("/api/commands",{"action":"agent_run","request_id":"comparison-http-test","quantity":12})["order"]

                    def ask(q):
                        return api("/api/knowledge",{"order":oid,"question":q})

                    self.assertIn("[STATUS]",ask("Which plan is winning?")["answer"])
                    for i in range(60):
                        if not tick(path,2000000000+i*10):
                            break
                    state = api("/api/state")
                    ranked = state["decisions"][oid]["ranked"]
                    report = state["reviews"][oid]
                    self.check_sources(report)
                    messages=[e["message"] for e in api("/api/feed?after=0")["events"] if e["sender"]=="Coordinator"]
                    self.assertIn(report["answer"], messages)
                    response = ask("Would higher speed priority change the winner?")
                    self.check_sources(response)
                    self.assertIn("[WHATIF]",response["answer"])
                    cheapest = min(range(len(ranked)),key=lambda i:ranked[i]["cost"])
                    self.assertIn(f"[PLAN-{ranked[cheapest]['plan_number']}]",ask("Which route is cheapest?")["answer"])
                    self.assertEqual([],ask("Volcanic ash forecasts?")["citations"])
                    self.assertEqual([],ask("Compare plan 99999")["citations"])
                    with closing(connect(path)) as db:
                        db.execute("DELETE FROM comparison_reviews WHERE order_id=?",(oid,))
                        db.commit()
                    self.check_sources(ask("Why did plan 1 beat plan 2?"))
                finally:
                    server.shutdown()
                    thread.join()

    def test_unsupported_model_citation_uses_grounded_fallback(self):
        from io import BytesIO
        body={"choices":[{"message":{"content":"Unsupported [OTHER]"}}]}
        with patch.dict(os.environ,GROQ_API_KEY="test"), patch("supplychain.knowledge.urlopen",return_value=BytesIO(json.dumps(body).encode())):
            result = generate("Why?",[{"id":"PLAN-1","title":"Winner","text":"Recorded bid"}],"Recorded bid [PLAN-1]")
            self.assertEqual(result["mode"],"local-retrieval-fallback")
            self.check_sources(result)
