import asyncio
import os
import unittest
from unittest.mock import patch
from bassoon.browser import BrowserFetcher
from bassoon.engine import CrawlConfig


class BrowserTests(unittest.TestCase):
    def test_render_fails_closed_without_isolated_egress(self):
        config = CrawlConfig(seeds=["https://example.com/"])
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "egress"):
                asyncio.run(BrowserFetcher(config).render("https://example.com/", b"<p>x</p>"))

