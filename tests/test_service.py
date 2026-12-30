import tempfile
import unittest
from pathlib import Path
from bassoon.service import CrawlService
from bassoon.storage import Store


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "db.sqlite"))
        self.service = CrawlService(self.store)

    def tearDown(self):
        self.service.close()
        self.store.close()
        self.tmp.cleanup()

    def test_create_validates_configuration_before_persisting(self):
        with self.assertRaises(ValueError):
            self.service.create({"seeds": ["file:///etc/passwd"]})
        self.assertEqual(self.store.list_crawls(), [])

    def test_revisit_creates_a_separate_paused_job(self):
        job = self.service.create({"seeds": ["https://example.com/"]})
        self.store.enqueue(job, "https://example.com/a", 1)
        new = self.service.revisit(job)
        self.assertNotEqual(new, job)
        self.assertEqual(self.store.get_crawl(new)["status"], "paused")
        first = self.store.claim(new)
        self.assertEqual(first["url"], "https://example.com/")
        self.assertIsNone(self.store.claim(new))
        self.store.save_page(new, first["url"], {"text": "home"}, token=first["token"])
        self.assertEqual(self.store.claim(new)["url"], "https://example.com/a")

    def test_csv_export_neutralizes_spreadsheet_formulas(self):
        job = self.service.create({"seeds": ["https://example.com/"]})
        self.store.enqueue(job, "https://example.com/", 0)
        self.store.save_page(job, "https://example.com/", {"title": "=1+1", "text": "hello"})
        data = "".join(self.service.export(job, "csv"))
        self.assertIn("'=1+1", data)
        self.assertIn("hello", data)



