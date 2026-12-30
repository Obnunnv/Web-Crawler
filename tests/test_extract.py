import unittest
from bassoon.extract import extract, extract_sitemap


class ExtractionTests(unittest.TestCase):
    def test_html_extracts_metadata_links_and_canonical(self):
        page = extract(b'<title> A title </title><meta name="description" content="Summary">'
                       b'<link rel="canonical" href="/canonical"><h1>Heading</h1>'
                       b'<p>Hello <a href="/next">world</a></p><script>secret()</script>',
                       "text/html", "https://example.com/start")
        self.assertEqual(page["title"], "A title")
        self.assertEqual(page["description"], "Summary")
        self.assertEqual(page["headings"], ["Heading"])
        self.assertEqual(page["links"], ["https://example.com/next"])
        self.assertEqual(page["canonical"], "https://example.com/canonical")
        self.assertNotIn("secret", page["text"])

    def test_feed_and_sitemap_discovery(self):
        rss = b'<rss><channel><title>News</title><item><link>https://example.com/a</link></item></channel></rss>'
        page = extract(rss, "application/rss+xml", "https://example.com/feed")
        self.assertIn("https://example.com/a", page["links"])
        xml = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://example.com/a</loc></url></urlset>'
        self.assertEqual(extract_sitemap(xml), (False, ["https://example.com/a"]))

    def test_xml_entities_are_rejected(self):
        with self.assertRaises(ValueError):
            extract_sitemap(b'<!DOCTYPE x [<!ENTITY y "unsafe">]><urlset><url><loc>&y;</loc></url></urlset>')

    def test_malformed_html_is_tolerated(self):
        page = extract(b"<h1>Broken<p>still readable<a href='/x'>link", "text/html", "https://example.com/")
        self.assertIn("still readable", page["text"])
        self.assertIn("https://example.com/x", page["links"])

