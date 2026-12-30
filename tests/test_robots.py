import unittest
from bassoon.robots import Robots


class RobotsTests(unittest.TestCase):
    def test_specific_agent_and_longest_rule_win(self):
        robots = Robots("User-agent: *\nDisallow: /\nUser-agent: Bassoon\nDisallow: /private\nAllow: /private/public")
        self.assertTrue(robots.allowed("/home", "Bassoon"))
        self.assertFalse(robots.allowed("/private/a", "Bassoon"))
        self.assertTrue(robots.allowed("/private/public/a", "Bassoon"))
        self.assertFalse(robots.allowed("/home", "Other"))

    def test_wildcard_and_end_anchor(self):
        robots = Robots("User-agent: *\nDisallow: /*.pdf$")
        self.assertFalse(robots.allowed("/x.pdf", "Bassoon"))
        self.assertTrue(robots.allowed("/x.pdf?download=1", "Bassoon"))

    def test_sitemaps_are_collected(self):
        robots = Robots("User-agent: *\nAllow: /\nSitemap: https://example.com/map.xml")
        self.assertEqual(robots.sitemaps, ["https://example.com/map.xml"])

