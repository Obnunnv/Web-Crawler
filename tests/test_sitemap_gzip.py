import gzip
import unittest
from bassoon.extract import extract_sitemap


class SitemapTests(unittest.TestCase):
    def test_gzipped_sitemap_is_supported(self):
        xml = b"<urlset><url><loc>https://example.com/a</loc></url></urlset>"
        self.assertEqual(extract_sitemap(gzip.compress(xml)), (False, ["https://example.com/a"]))

    def test_compressed_sitemap_is_bounded(self):
        with self.assertRaises(ValueError):
            extract_sitemap(gzip.compress(b"x" * 10000), max_bytes=100)

