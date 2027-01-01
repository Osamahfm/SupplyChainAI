"""Local SupplyChainAI web server. Requires Python 3.10+ only."""
import argparse
import json
import os
import re
import sqlite3
import socket
import csv
import signal
import subprocess
import time
import threading
import webbrowser
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from urllib.request import urlopen
from contextlib import closing
from supplychain.agents import run as run_agents
from supplychain.operations import connect

from supplychain.comparison import answer_order
from supplychain.knowledge import answer_question
from supplychain.operations import Conflict, command, initialize, snapshot, CURRENT_EVENT

ROOT = Path(__file__).resolve().parent
# Loaded once, not computed on API calls: detects a process serving old Python code.
BACKEND_REVISION = sha256(b"".join(
    p.read_bytes() for p in [Path(__file__), *sorted((ROOT/"supplychain").glob("*.py"))]
)).hexdigest()
ASSETS = {"/lab": ("RecoveryLab.html","text/html"), "/RecoveryLab.html": ("RecoveryLab.html", "text/html"),
          "/Forecast.html": ("Forecast.html", "text/html"), "/forecasting.js": ("forecasting.js", "text/javascript"),
          "/Planning.html": ("Planning.html", "text/html"),
          "/insights.js": ("insights.js", "text/javascript"),
          "/simulation-monitor.js": ("simulation-monitor.js", "text/javascript"),
          "/simulation-monitor.css": ("simulation-monitor.css", "text/css"),
          "/Evaluation.html": ("Evaluation.html", "text/html"),
          "/WithdrawalBenchmark.html": ("WithdrawalBenchmark.html", "text/html"),
          "/withdrawal-benchmark.js": ("withdrawal-benchmark.js", "text/javascript"),
          "/route-ranking.js": ("route-ranking.js", "text/javascript"),
          "/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/preferences.js": ("preferences.js", "text/javascript"),
          "/live.js": ("live.js", "text/javascript"),
          "/styles.css": ("styles.css", "text/css"), "/network.js": ("network.js", "text/javascript")}

class Handler(BaseHTTPRequestHandler):
    def send_bytes(self, status, content, kind):
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def json(self, status, data):
        self.send_bytes(status, json.dumps(data).encode(), "application/json")

    def local_host(self):
        port = self.server.server_port
        return self.headers.get("Host") in (f"localhost:{port}", f"127.0.0.1:{port}")

    def do_GET(self):
        if not self.local_host():
            return self.json(403, {"error":"Open the local workspace address."})
        path = urlsplit(self.path).path
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path == "/api/feed":
            try:
                after = int(parse_qs(urlsplit(self.path).query).get("after", ["0"])[0])
                if after < 0:
                    raise ValueError()
            except ValueError:
                return self.json(400, {"error":"Invalid feed cursor."})
            with closing(connect(self.server.database)) as db:
                rows = db.execute("SELECT * FROM events WHERE seq>? AND " + CURRENT_EVENT + " ORDER BY seq LIMIT 100",(after,)).fetchall()
            return self.json(200, {"events":[dict(row) for row in rows]})
        if path == "/api/state":
            return self.json(200, snapshot(self.server.database))
        if path == "/api/demand":
            from supplychain.planning import history
            query = parse_qs(urlsplit(self.path).query)
            try:
                return self.json(200,history(self.server.database,query.get("sku",[None])[0],query.get("customer",[None])[0]))
            except ValueError as exc:
                return self.json(400,{"error":str(exc)})
        if path == "/api/health":
            return self.json(200, {"service":"SupplyChainAI Operations", "status":"ok",
                                   "workspace":getattr(self.server,"workspace",None),
                                   "revision":BACKEND_REVISION})
        if path == "/api/model-info":
            from supplychain.evaluation import model_info
            return self.json(200, model_info())
        if path == "/api/evaluation":
            from supplychain.evaluation import evaluate_knowledge
            return self.json(200, evaluate_knowledge())
        if re.fullmatch(r"/reports/withdrawal-baseline-\d{4}-\d{2}-\d{2}\.html",path):
            report = ROOT/"web"/path.lstrip("/")
            if report.is_file():
                return self.send_bytes(200,report.read_bytes(),"text/html")
        if path in ASSETS:
            filename, kind = ASSETS[path]
            return self.send_bytes(200, (ROOT/"web"/filename).read_bytes(), kind)
        self.json(404, {"error":"Page not found."})

    def do_POST(self):
        if not self.local_host() or self.headers.get("Origin") not in (None, "http://" + self.headers["Host"]):
            return self.json(403, {"error":"Use the local workspace to submit this request."})
        if self.headers.get_content_type() != "application/json":
            return self.json(415, {"error":"Expected JSON."})
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 16384:
                raise ValueError("Invalid request size.")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("Expected a JSON object.")
            if self.path == "/api/commands":
                return self.json(200, command(self.server.database, data))
            if self.path == "/api/evaluation":
                from supplychain.evaluation import evaluate_knowledge, model_info
                if data.get("use_provider") is not True or not model_info()["configured"]:
                    raise ValueError("Configure GROQ_API_KEY and explicitly request a provider evaluation.")
                return self.json(200, evaluate_knowledge(use_provider=True))
            if self.path == "/api/knowledge":
                question = data.get("question")
                if not isinstance(question, str) or not 3 <= len(question.strip()) <= 1000:
                    raise ValueError("Enter a question between 3 and 1,000 characters.")
                if "order" in data:
                    oid=data["order"]
                    if not isinstance(oid,str) or not 1<=len(oid)<=100:
                        raise ValueError("Provide a valid order reference.")
                    return self.json(200, answer_order(self.server.database,oid,question.strip()))
                return self.json(200, answer_question(question.strip()))
            self.json(404, {"error":"Endpoint not found."})
        except Conflict as exc:
            self.json(409, {"error":str(exc)})
        except (ValueError, UnicodeError) as exc:
            self.json(400, {"error":str(exc)})
        except sqlite3.Error:
            self.json(503, {"error":"Database unavailable. Retry this request."})

class LocalHTTPServer(ThreadingHTTPServer):
    # Windows SO_REUSEADDR allows two listeners on the same port.
    allow_reuse_address = os.name != "nt"
    def server_bind(self):
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

def active_health(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=2) as response:
            return json.load(response)
    except (OSError, ValueError):
        return {}


def windows_listener(port):
    """Return the unique IPv4 loopback listener's verified Python process ID."""
    if os.name != "nt":
        return None
    try:
        lines = subprocess.check_output(["netstat.exe", "-ano", "-p", "tcp"], text=True, errors="replace", timeout=5)
        matches = {int(parts[-1]) for line in lines.splitlines()
                   if len(parts := line.split()) == 5 and parts[0] == "TCP"
                   and parts[1] == f"127.0.0.1:{port}" and parts[2] == "0.0.0.0:0"
                   and parts[-1].isdigit()}
        if len(matches) != 1:
            return None
        pid = matches.pop()
        rows = csv.reader(subprocess.check_output(
            ["tasklist.exe", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
            text=True, errors="replace", timeout=5).splitlines())
        if any(len(row) >= 2 and row[1] == str(pid) and row[0].lower() in
               ("python.exe", "python3.exe", "pythonw.exe", "py.exe") for row in rows):
            return pid
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return None


def replace_stale_server(port, workspace, active):
    """Restart only a confirmed old instance of this exact workspace."""
    if (active.get("workspace") != workspace or
            active.get("service") != "SupplyChainAI Operations" or
            active.get("revision") == BACKEND_REVISION):
        return False
    pid = windows_listener(port)
    if not pid or pid == os.getpid():
        return False
    if active_health(port) != active or windows_listener(port) != pid:
        return False
    try:
        print("Updating the existing SupplyChainAI server. Saved data is preserved.", flush=True)
        os.kill(pid, signal.SIGTERM)
        return True
    except OSError:
        return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--database", type=Path, default=ROOT/"data"/"operations.sqlite3")
    args = parser.parse_args()
    workspace = sha256(os.path.normcase(str(args.database.resolve())).encode()).hexdigest()
    args.database.parent.mkdir(parents=True, exist_ok=True)
    try:
        server = LocalHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError:
        server = None
        if args.open and args.port:
            url = f"http://127.0.0.1:{args.port}"
            active = active_health(args.port)
            if active.get("workspace") == workspace:
                if active.get("revision") == BACKEND_REVISION:
                    webbrowser.open(url)
                    return
                if replace_stale_server(args.port, workspace, active):
                    for _ in range(30):
                        try:
                            server = LocalHTTPServer(("127.0.0.1", args.port), Handler)
                            break
                        except OSError:
                            time.sleep(.15)
        if server is None:
            parser.exit(1,f"Port {args.port} is already in use. Close the older SupplyChainAI server before launching this workspace.\n")
    with server:
        initialize(args.database)
        serve(server, args, workspace)


def serve(server, args, workspace):
    server.database = args.database
    server.workspace = workspace
    stop = threading.Event()
    worker = threading.Thread(target=run_agents, args=(args.database, stop), daemon=True)
    worker.start()
    url = f"http://127.0.0.1:{server.server_port}"
    print(f"SupplyChainAI is running at {url}\nKeep this window open while using the workspace.", flush=True)
    if args.open:
        threading.Timer(0.3, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        worker.join(timeout=5)

if __name__ == "__main__":
    main()
