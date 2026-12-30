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


class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "db.sqlite"))
        identity = Identity(self.store)
        identity.bootstrap("admin", "correct horse battery staple")
        self.service = CrawlService(self.store)
        self.app = Application(self.service, identity, Deployment.local(8080))
        _, _, body, headers = self.app.dispatch("POST", "/api/login",
            {"username": "admin", "password": "correct horse battery staple"})
        cookie = SimpleCookie()
        cookie.load(headers["Set-Cookie"])
        self.token = cookie[self.app.cookie_name].value
        self.csrf = json.loads(body)["csrf"]

    def tearDown(self):
        self.service.close()
        self.store.close()
        self.tmp.cleanup()

    def call(self, method, path, body=None):
        return self.app.dispatch(method, path, body, session_token=self.token, csrf=self.csrf)

    def test_create_and_list_crawl(self):
        status, _, body, _ = self.call("POST", "/api/crawls", {"seeds": ["https://example.com/"]})
        self.assertEqual(status, 201)
        job = json.loads(body)["id"]
        _, _, body, _ = self.call("GET", "/api/crawls")
        self.assertEqual(json.loads(body)[0]["id"], job)

    def test_invalid_config_and_missing_job(self):
        self.assertEqual(self.call("POST", "/api/crawls", {"seeds": ["file:///etc/passwd"]})[0], 400)
        self.assertEqual(self.call("GET", "/api/crawls/missing/stats")[0], 404)

    def test_search_and_export(self):
        _, _, body, _ = self.call("POST", "/api/crawls", {"seeds": ["https://example.com/"]})
        job = json.loads(body)["id"]
        self.store.save_page(job, "https://example.com/", {"title": "Trees", "text": "cedar"})
        _, _, body, _ = self.call("GET", f"/api/crawls/{job}/search?q=cedar")
        self.assertEqual(len(json.loads(body)), 1)
        _, _, body, _ = self.call("GET", f"/api/crawls/{job}/export?format=jsonl")
        self.assertEqual(json.loads("".join(body))["title"], "Trees")

    def test_admin_settings_are_validated_and_audited(self):
        limits = {"max_active_jobs": 3, "max_jobs_per_user": 1, "max_requests": 8,
                  "max_pages_per_job": 200}
        self.assertEqual(self.call("POST", "/api/admin/settings", limits)[0], 200)
        _, _, body, _ = self.call("GET", "/api/admin/audit")
        self.assertIn("settings.update", [a["action"] for a in json.loads(body)])
        limits["max_requests"] = 0
        self.assertEqual(self.call("POST", "/api/admin/settings", limits)[0], 400)

