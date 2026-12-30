import asyncio
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import tempfile
import threading
import unittest
from pathlib import Path
from bassoon.engine import Crawler, CrawlConfig
from bassoon.storage import Store


class Site(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/robots.txt":
            body, mime = b"User-agent: *\nDisallow: /private", "text/plain"
        elif self.path == "/":
            body, mime = b'<title>Home</title><a href="/next">Next</a><a href="/private">Private</a>', "text/html"
        elif self.path == "/next":
            body, mime = b"<title>Next</title><p>cedar</p>", "text/html"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class LiveTests(unittest.TestCase):
    def test_real_http_crawl_and_search(self):
        try:
            server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        except PermissionError:
            self.skipTest("Sandbox does not permit local listening sockets")
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                store = Store(str(Path(tmp) / "db.sqlite"))
                config = CrawlConfig(seeds=[f"http://127.0.0.1:{server.server_port}/"],
                                     allow_private=True, delay=0)
                job = store.create_crawl(config.to_dict())
                asyncio.run(Crawler(store).run(job, config))
                self.assertEqual(len(store.pages(job)), 2)
                self.assertEqual(len(store.search(job, "cedar")), 1)
                store.close()
        finally:
            server.shutdown()
            server.server_close()
            thread.join()


