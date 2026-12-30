import tempfile
import unittest
from pathlib import Path
from bassoon.storage import Store


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "crawl.sqlite"))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_expired_lease_is_recovered(self):
        job = self.store.create_crawl({"max_pages": 10})
        self.store.enqueue(job, "https://example.com/", 0)
        self.assertIsNotNone(self.store.claim(job, now=100, lease_seconds=5))
        self.assertIsNone(self.store.claim(job, now=104))
        self.assertEqual(self.store.claim(job, now=105)["url"], "https://example.com/")

    def test_search_and_change_detection_across_crawls(self):
        first = self.store.create_crawl({})
        self.store.enqueue(first, "https://example.com/", 0)
        self.store.claim(first)
        self.store.save_page(first, "https://example.com/", {"title": "Bassoon", "text": "reed music"})
        self.assertEqual(len(self.store.search(first, "reed")), 1)
        second = self.store.create_crawl({})
        self.store.enqueue(second, "https://example.com/", 0)
        self.store.claim(second)
        self.store.save_page(second, "https://example.com/", {"title": "Bassoon", "text": "new music"})
        self.assertEqual(self.store.pages(second)[0]["change"], "changed")

    def test_duplicate_frontier_is_not_inserted_twice(self):
        job = self.store.create_crawl({})
        self.store.enqueue(job, "https://example.com/", 0)
        self.store.enqueue(job, "https://example.com/", 2)
        self.assertIsNotNone(self.store.claim(job))
        self.assertIsNone(self.store.claim(job))

