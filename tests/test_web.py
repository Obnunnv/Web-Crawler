import json
import tempfile
import unittest
from pathlib import Path
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.web import Application


class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "db.sqlite"))
        self.service = CrawlService(self.store)
        self.app = Application(self.service)

    def tearDown(self):
        self.service.close()
        self.store.close()
        self.tmp.cleanup()

    def test_create_and_list_crawl(self):
        status, _, body = self.app.dispatch("POST", "/api/crawls", {"seeds": ["https://example.com/"]})
        self.assertEqual(status, 201)
        job = json.loads(body)["id"]
        status, _, body = self.app.dispatch("GET", "/api/crawls")
        self.assertEqual(json.loads(body)[0]["id"], job)

    def test_invalid_config_returns_bad_request(self):
        status, _, _ = self.app.dispatch("POST", "/api/crawls", {"seeds": ["file:///etc/passwd"]})
        self.assertEqual(status, 400)

    def test_missing_job_returns_not_found(self):
        status, _, _ = self.app.dispatch("GET", "/api/crawls/missing/stats")
        self.assertEqual(status, 404)

    def test_search_and_export(self):
        job = self.service.create({"seeds": ["https://example.com/"]})
        self.store.save_page(job, "https://example.com/", {"title": "Trees", "text": "cedar"})
        status, _, body = self.app.dispatch("GET", f"/api/crawls/{job}/search?q=cedar")
        self.assertEqual(len(json.loads(body)), 1)
        status, _, body = self.app.dispatch("GET", f"/api/crawls/{job}/export?format=jsonl")
        self.assertEqual(json.loads("".join(body))["title"], "Trees")

