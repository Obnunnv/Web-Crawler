import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from bassoon.identity import Identity
from bassoon.storage import Store


class ServerTests(unittest.TestCase):
    def test_http_login_csrf_and_host_validation(self):
        try:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
        except PermissionError:
            self.skipTest("Sandbox does not permit listening sockets")
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp) / "db.sqlite")
            store = Store(db)
            Identity(store).bootstrap("admin", "correct horse battery staple")
            store.close()
            env = {k: v for k, v in os.environ.items() if not k.startswith("BASSOON_")}
            proc = subprocess.Popen([sys.executable, "-m", "bassoon", "--db", db,
                                     "serve", "--port", str(port)], env=env,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            def call(method, path, body=None, headers=None):
                conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                try:
                    conn.request(method, path, json.dumps(body) if body is not None else None, headers or {})
                    r = conn.getresponse()
                    return r.status, dict(r.getheaders()), r.read()
                finally:
                    conn.close()
            try:
                for _ in range(100):
                    try:
                        if call("GET", "/healthz")[0] == 200:
                            break
                    except OSError:
                        time.sleep(.05)
                else:
                    self.fail("Server did not start")
                self.assertEqual(call("GET", "/api/crawls")[0], 401)
                self.assertEqual(call("GET", "/", headers={"Host": "evil.example"})[0], 403)
                origin = f"http://127.0.0.1:{port}"
                common = {"Origin": origin, "X-Bassoon-Request": "1", "Content-Type": "application/json"}
                self.assertEqual(call("POST", "/api/login", {"username": "admin"}, {})[0], 403)
                status, headers, body = call("POST", "/api/login",
                    {"username": "admin", "password": "correct horse battery staple"}, common)
                self.assertEqual(status, 200)
                cookie = headers["Set-Cookie"].split(";", 1)[0]
                common["Cookie"] = cookie
                self.assertEqual(call("POST", "/api/crawls", {"seeds": ["https://example.com"]}, common)[0], 403)
                common["X-Bassoon-CSRF"] = json.loads(body)["csrf"]
                self.assertEqual(call("POST", "/api/crawls", {"seeds": ["https://example.com"]}, common)[0], 201)
                self.assertEqual(call("POST", "/api/logout", {}, common)[0], 200)
            finally:
                proc.terminate()
                proc.wait(timeout=5)

