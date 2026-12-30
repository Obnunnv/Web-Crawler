import asyncio
import tempfile
import unittest
from pathlib import Path
from bassoon.engine import Crawler, CrawlConfig
from bassoon.network import Response
from bassoon.storage import Store


class DepthTests(unittest.TestCase):
    def test_slow_shallow_page_prevents_deep_claim_before_discovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            base = "https://example.com"
            routes = {
                "/": '<a href="/slow">S</a><a href="/fast">F</a>',
                "/slow": '<a href="/target">T</a>',
                "/fast": '<a href="/middle">M</a>',
                "/middle": '<a href="/target">T</a>',
                "/target": '<a href="/child">C</a>',
                "/child": "done",
            }
            class Fetcher:
                async def fetch(self, url):
                    path = url.removeprefix(base)
                    if path == "/robots.txt":
                        return Response(url, 404, {}, b"")
                    if path == "/slow":
                        await asyncio.sleep(.03)
                    return Response(url, 200, {"content-type": "text/html"},
                                    routes[path].encode())
            config = CrawlConfig(seeds=[base + "/"], max_depth=3, delay=0, concurrency=3)
            job = store.create_crawl(config.to_dict())
            asyncio.run(Crawler(store, Fetcher()).run(job, config))
            self.assertIn(base + "/child", [p["url"] for p in store.pages(job)])
            store.close()

