import json
import tempfile
import unittest
from pathlib import Path
from http.cookies import SimpleCookie
from bassoon.config import Deployment
from bassoon.identity import Identity
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.web import Application

PASSWORD = "correct horse battery staple"


class HTTPAuthTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "db.sqlite"))
        self.identity = Identity(self.store)
        self.admin = self.identity.bootstrap("admin", PASSWORD)
        self.alice = self.identity.create_user(self.admin["id"], "alice", PASSWORD)
        self.service = CrawlService(self.store)
        self.app = Application(self.service, self.identity, Deployment.local(8080))

    def tearDown(self):
        self.service.close()
        self.store.close()
        self.tmp.cleanup()

    def login(self, username):
        status, _, body, headers = self.app.dispatch("POST", "/api/login",
            {"username": username, "password": PASSWORD}, address="127.0.0.1")
        self.assertEqual(status, 200)
        cookie = SimpleCookie()
        cookie.load(headers["Set-Cookie"])
        return cookie[self.app.cookie_name].value, json.loads(body)["csrf"]

    def test_all_crawl_routes_require_authentication(self):
        for path in ("/api/crawls", "/api/crawls/unknown/export", "/api/admin/users"):
            self.assertEqual(self.app.dispatch("GET", path)[0], 401)

    def test_mutations_require_csrf_and_data_is_isolated(self):
        admin, csrf = self.login("admin")
        alice, acsrf = self.login("alice")
        status, _, body, _ = self.app.dispatch("POST", "/api/crawls", {"seeds": ["https://example.com/"]},
                                               session_token=alice, csrf=acsrf)
        self.assertEqual(status, 201)
        job = json.loads(body)["id"]
        self.assertEqual(self.app.dispatch("GET", "/api/crawls/" + job, session_token=admin)[0], 404)
        self.assertEqual(self.app.dispatch("POST", "/api/crawls/" + job + "/start", {},
                                           session_token=alice)[0], 403)
        self.assertEqual(self.app.dispatch("POST", "/api/logout", {}, session_token=alice, csrf=acsrf)[0], 200)
        self.assertEqual(self.app.dispatch("GET", "/api/crawls", session_token=alice)[0], 401)

    def test_remote_http_origin_is_rejected(self):
        with self.assertRaises(ValueError):
            Deployment.from_env({"BASSOON_HOST": "0.0.0.0", "BASSOON_PUBLIC_ORIGIN": "http://example.com"})

    def test_remote_cookie_is_secure(self):
        config = Deployment.from_env({"BASSOON_HOST": "0.0.0.0",
                                      "BASSOON_PUBLIC_ORIGIN": "https://crawler.example.com"})
        app = Application(self.service, self.identity, config)
        _, _, _, headers = app.dispatch("POST", "/api/login", {"username": "alice", "password": PASSWORD})
        self.assertIn("Secure", headers["Set-Cookie"])
        self.assertIn("HttpOnly", headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", headers["Set-Cookie"])

