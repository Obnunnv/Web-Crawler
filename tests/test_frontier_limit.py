import asyncio
import tempfile
import unittest
from pathlib import Path
from bassoon.engine import Crawler, CrawlConfig
from bassoon.network import Response
from bassoon.storage import Store


class FrontierLimitTests(unittest.TestCase):
    def test_discovery_respects_frontier_limit(self):
        class Fetcher:
            async def fetch(self, url):
                if url.endswith("/robots.txt"):
                    return Response(url, 404, {}, b"")
                html = b'<a href="/a">A</a><a href="/b">B</a><a href="/c">C</a>'
                return Response(url, 200, {"content-type": "text/html"}, html)
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            config = CrawlConfig(seeds=["https://example.com/"], max_discovered=2, delay=0)
            job = store.create_crawl(config.to_dict())
            asyncio.run(Crawler(store, Fetcher()).run(job, config))
            self.assertEqual(len(store.pages(job)), 2)
            self.assertEqual(store.stats(job)["states"], {"completed": 2})
            store.close()

