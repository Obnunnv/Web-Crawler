import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from bassoon.engine import Crawler, CrawlConfig
from bassoon.network import Response
from bassoon.service import CrawlService
from bassoon.storage import Store
from bassoon.robots import Robots


class Fetcher:
    async def fetch(self, url):
        if url.endswith("/robots.txt"):
            return Response(url, 404, {}, b"")
        return Response(url, 200, {"content-type": "text/html"}, b"<p>hello</p>")


class RecoveryTests(unittest.TestCase):
    def test_restart_recovers_leases_and_fences_old_worker(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            cfg = CrawlConfig(seeds=["https://example.com/"], delay=0)
            job = store.create_crawl(cfg.to_dict())
            store.enqueue(job, cfg.seeds[0], 0)
            old = store.claim(job)
            store.set_status(job, "running")
            service = CrawlService(store)
            self.assertEqual(store.get_crawl(job)["status"], "paused")
            with self.assertRaises(RuntimeError):
                store.save_page(job, old["url"], {"text": "stale"}, token=old["token"])
            asyncio.run(Crawler(store, Fetcher()).run(job, cfg))
            self.assertEqual(store.get_crawl(job)["status"], "completed")
            self.assertEqual(len(store.pages(job)), 1)
            store.close()

    def test_prepaused_job_can_resume(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            cfg = CrawlConfig(seeds=["https://example.com/"], delay=0)
            job = store.create_crawl(cfg.to_dict())
            stop = threading.Event()
            stop.set()
            asyncio.run(Crawler(store, Fetcher()).run(job, cfg, stop))
            self.assertEqual(store.get_crawl(job)["status"], "paused")
            asyncio.run(Crawler(store, Fetcher()).run(job, cfg))
            self.assertEqual(store.get_crawl(job)["status"], "completed")
            store.close()

    def test_anchored_wildcard_matches_last_occurrence(self):
        self.assertFalse(Robots("User-agent: *\nDisallow: /*a$").allowed("/aba", "Bassoon"))

