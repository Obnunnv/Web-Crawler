import asyncio
import tempfile
import unittest
from pathlib import Path
from bassoon.engine import Crawler, CrawlConfig
from bassoon.network import Response
from bassoon.storage import Store


class FixtureFetcher:
    def __init__(self, routes):
        self.routes = routes
        self.requested = []

    async def fetch(self, url):
        self.requested.append(url)
        status, body, headers = self.routes.get(url, (404, b"", {}))
        return Response(url, status, headers, body)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(str(Path(self.tmp.name) / "crawl.sqlite"))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_crawl_obeys_robots_scope_depth_and_page_limit(self):
        base = "https://example.com"
        fetch = FixtureFetcher({
            base + "/robots.txt": (200, b"User-agent: *\nDisallow: /private", {}),
            base + "/": (200, b'<title>Home</title><a href="/a">A</a><a href="/private">P</a><a href="https://other.com/">O</a>', {"content-type": "text/html"}),
            base + "/a": (200, b'<title>A</title><a href="/deep">Deep</a>', {"content-type": "text/html"}),
        })
        cfg = CrawlConfig(seeds=[base + "/"], max_depth=1, max_pages=10, delay=0)
        job = self.store.create_crawl(cfg.to_dict())
        asyncio.run(Crawler(self.store, fetch).run(job, cfg))
        self.assertEqual(len(self.store.pages(job)), 2)
        self.assertNotIn(base + "/private", fetch.requested)
        self.assertNotIn(base + "/deep", fetch.requested)
        self.assertNotIn("https://other.com/", fetch.requested)

    def test_redirect_to_out_of_scope_is_never_fetched(self):
        fetch = FixtureFetcher({
            "https://example.com/robots.txt": (404, b"", {}),
            "https://example.com/": (302, b"", {"location": "http://127.0.0.1/"}),
        })
        cfg = CrawlConfig(seeds=["https://example.com/"], delay=0)
        job = self.store.create_crawl(cfg.to_dict())
        asyncio.run(Crawler(self.store, fetch).run(job, cfg))
        self.assertNotIn("http://127.0.0.1/", fetch.requested)
        self.assertEqual(self.store.stats(job)["states"].get("failed"), 1)

    def test_revisit_detects_changed_and_unchanged_content(self):
        url = "https://example.com/"
        fetch = FixtureFetcher({url: (200, b"<p>First</p>", {"content-type": "text/html"})})
        cfg = CrawlConfig(seeds=[url], delay=0)
        job = self.store.create_crawl(cfg.to_dict())
        asyncio.run(Crawler(self.store, fetch).run(job, cfg))
        second = self.store.revisit(job, cfg.to_dict())
        fetch.routes[url] = (200, b"<p>Second</p>", {"content-type": "text/html"})
        asyncio.run(Crawler(self.store, fetch).run(second, cfg))
        self.assertEqual(self.store.pages(second)[0]["change"], "changed")
        third = self.store.revisit(second, cfg.to_dict())
        asyncio.run(Crawler(self.store, fetch).run(third, cfg))
        self.assertEqual(self.store.pages(third)[0]["change"], "unchanged")

