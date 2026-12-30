import asyncio
import tempfile
import unittest
from pathlib import Path
from bassoon.engine import Crawler, CrawlConfig
from bassoon.network import Response
from bassoon.storage import Store


class FeatureTests(unittest.TestCase):
    def test_sitemap_discovery_and_page_budget(self):
        base = "https://example.com"
        routes = {
            "/robots.txt": ("text/plain", b"User-agent: *\nSitemap: https://example.com/map.xml"),
            "/map.xml": ("application/xml", b"<urlset><url><loc>https://example.com/a</loc></url><url><loc>https://example.com/b</loc></url></urlset>"),
            "/": ("text/html", b"<title>Home</title>"),
            "/a": ("text/html", b"<title>A</title>"),
            "/b": ("text/html", b"<title>B</title>"),
        }
        class Fetcher:
            async def fetch(self, url):
                mime, body = routes[url.removeprefix(base)]
                return Response(url, 200, {"content-type": mime}, body)
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            config = CrawlConfig(seeds=[base + "/"], max_pages=2, delay=0)
            job = store.create_crawl(config.to_dict())
            asyncio.run(Crawler(store, Fetcher()).run(job, config))
            self.assertEqual(len(store.pages(job)), 2)
            self.assertEqual(store.get_crawl(job)["status"], "completed")
            store.close()

    def test_transient_failure_retries_then_persists(self):
        class Fetcher:
            attempts = 0
            async def fetch(self, url):
                if url.endswith("/robots.txt"):
                    return Response(url, 404, {}, b"")
                self.attempts += 1
                if self.attempts == 1:
                    return Response(url, 503, {}, b"")
                return Response(url, 200, {"content-type": "text/html"}, b"<p>Recovered</p>")
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "db.sqlite"))
            config = CrawlConfig(seeds=["https://example.com/"], delay=0, retries=1)
            job = store.create_crawl(config.to_dict())
            fetcher = Fetcher()
            asyncio.run(Crawler(store, fetcher).run(job, config))
            self.assertEqual(fetcher.attempts, 2)
            self.assertEqual(store.pages(job)[0]["text"], "Recovered")
            self.assertEqual(len(store.stats(job)["errors"]), 1)
            store.close()

