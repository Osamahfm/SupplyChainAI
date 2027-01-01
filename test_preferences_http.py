import io
import json
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from server import Handler, BACKEND_REVISION, replace_stale_server
from supplychain.operations import initialize


class LocalRequest:
    """Exercise the real HTTP handler without requiring a listening test port."""
    def __init__(self, request):
        self.incoming = io.BytesIO(request)
        self.response = bytearray()

    def makefile(self, *args, **kwargs):
        return self.incoming

    def sendall(self, data):
        self.response.extend(data)


class PreferencesHTTPTests(unittest.TestCase):
    def test_save_all_five_agents_over_http(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "test.sqlite3"
            initialize(database)
            server = SimpleNamespace(server_port=8768, database=database, workspace="test")
            def http(path, data=None):
                body = json.dumps(data).encode() if data is not None else b""
                method = "POST" if data is not None else "GET"
                request = LocalRequest(
                    (f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:8768\r\n"
                     f"Content-Length: {len(body)}\r\nContent-Type: application/json\r\n"
                     "Connection: close\r\n\r\n").encode() + body
                )
                with patch.object(Handler, "log_message"):
                    Handler(request, ("127.0.0.1", 1234), server)
                headers, payload = bytes(request.response).split(b"\r\n\r\n", 1)
                return int(headers.split()[1]), json.loads(payload)

            weights = {"cost": 50, "speed": 30, "reliability": 20}
            values = {"Supplier": 10, "Factory": 10, "Warehouse": 0, "Coordinator": 55}
            for role, fields in [("Retailer", {"customer": "Demo", "preferences": weights}),
                                 *((role, {"value": value}) for role, value in values.items())]:
                status, result = http("/api/commands", dict(
                    action="agent_preferences", request_id=uuid.uuid4().hex, role=role, **fields))
                self.assertEqual((status, result), (200, {"saved": True}), role)
            status, state = http("/api/state")
            self.assertEqual(status, 200)
            self.assertEqual(state["agent_preferences"], values)
            self.assertEqual(state["profiles"]["Demo"], weights)
            self.assertEqual(state["orders"], [])
            self.assertEqual(http("/api/health")[1]["revision"], BACKEND_REVISION)

    @patch("server.os.kill")
    @patch("server.windows_listener", return_value=123456)
    def test_never_restart_other_workspace_or_current_version(self, listener, kill):
        service = {"service": "SupplyChainAI Operations", "workspace": "other"}
        self.assertFalse(replace_stale_server(8768, "mine", service))
        self.assertFalse(replace_stale_server(8768, "other", {**service, "revision": BACKEND_REVISION}))
        kill.assert_not_called()
        listener.assert_not_called()

    @patch("server.os.kill")
    @patch("server.windows_listener", return_value=123456)
    @patch("server.active_health")
    def test_restart_only_after_confirming_same_old_server(self, health, listener, kill):
        active = {"service": "SupplyChainAI Operations", "workspace": "mine"}
        health.return_value = {"workspace": "different"}
        self.assertFalse(replace_stale_server(8768, "mine", active))
        kill.assert_not_called()
        health.return_value = active
        self.assertTrue(replace_stale_server(8768, "mine", active))
        kill.assert_called_once()


if __name__ == "__main__":
    unittest.main()
