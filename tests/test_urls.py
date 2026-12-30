import unittest
from bassoon.urls import normalize_url, in_scope


class URLTests(unittest.TestCase):
    def test_normalization_preserves_query_and_removes_fragment(self):
        self.assertEqual(normalize_url("HTTPS://Example.COM:443/a?q=1#part"),
                         "https://example.com/a?q=1")

    def test_relative_urls_resolve_against_page(self):
        self.assertEqual(normalize_url("../b", "https://example.com/a/c"),
                         "https://example.com/b")

    def test_non_http_urls_are_rejected(self):
        with self.assertRaises(ValueError):
            normalize_url("file:///etc/passwd")

    def test_scope_respects_label_boundaries(self):
        self.assertTrue(in_scope("https://docs.example.com/", ["example.com"], True))
        self.assertFalse(in_scope("https://notexample.com/", ["example.com"], True))
        self.assertFalse(in_scope("https://docs.example.com/", ["example.com"], False))
