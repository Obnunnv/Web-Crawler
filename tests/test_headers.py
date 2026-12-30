import unittest
from bassoon.network import HTTPFetcher


class HeaderTests(unittest.TestCase):
    def test_hop_by_hop_and_invalid_headers_are_rejected(self):
        for key, value in [("Upgrade", "websocket"), ("TE", "trailers"),
                           ("Proxy-Connection", "keep-alive"), ("Bad Header", "x"),
                           ("X-Test", "a\nb")]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                HTTPFetcher(headers={key: value})


