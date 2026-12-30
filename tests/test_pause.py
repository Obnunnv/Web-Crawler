import asyncio
import tempfile
import threading
import unittest
from pathlib import Path
from bassoon.engine import Crawler, CrawlConfig
from bassoon.network import Response
from bassoon.storage import Store


class PauseTests(unittest.TestCase):
    def test_pause_interrupts_origin_delay_and_leaves_work_resumable(self):
        stop = threading.Event()
        class Fetcher:
            async def fetch(self, url):
                if url.endswith("/robots.txt"):
                    stop.set()
                    return Response(url, 404, {}, b"")
                raise AssertionError("Page should not be fetched after pause")
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            config = CrawlConfig(seeds=["https://example.com/"], delay=3600)
            job = store.create_crawl(config.to_dict())
            asyncio.run(Crawler(store, Fetcher()).run(job, config, stop))
            self.assertEqual(store.get_crawl(job)["status"], "paused")
            self.assertEqual(store.stats(job)["states"], {"pending": 1})
            store.close()

